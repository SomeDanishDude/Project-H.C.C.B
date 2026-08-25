"""SPEC 8 — decoder. M2 scope: matrix-level decode plus clean-image (own PNG) decode.

Every failure is a structured reason string, never a bare false (SPEC 8).
The full camera CV chain (finder scan, homography, calibration) arrives at M3/M4;
decode_matrix() is the shared back half of that pipeline.
"""

from dataclasses import dataclass, field

import numpy as np

from . import layout, rs
from .palette import is_dark
from .payload import EnvelopeError, parse_envelope, parse_wifi_body, TYPE_TEXT, TYPE_URL, TYPE_WIFI


@dataclass
class DecodeResult:
    ok: bool
    reason: str | None = None          # structured failure reason, or warning on ok=True
    version: int | None = None
    ecc: str | None = None
    mask: int | None = None
    ptype: int | None = None
    body: bytes | None = None
    text: str | None = None            # decoded UTF-8 for text/URL types
    wifi: dict | None = None           # parsed fields for type 2
    flags: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return self.ok


class _Fail(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _read_format(matrix: np.ndarray, s: int) -> tuple[int, str, int]:
    """3-copy per-bit majority vote, then parity and field validity (SPEC 4.3)."""
    copies = layout.format_copy_coords(s)
    word = 0
    for bit_pos in range(8):
        votes = sum(1 for copy in copies if is_dark(int(matrix[copy[bit_pos][1], copy[bit_pos][0]])))
        bit = 1 if votes >= 2 else 0
        word = (word << 1) | bit
    if not layout.format_parity_ok(word):
        raise _Fail("format parity fail")
    if not layout.format_fields_valid(word):
        raise _Fail("format invalid")
    version, ecc, mask = layout.parse_format_word(word)
    return version, ecc, mask


def decode_matrix(matrix: np.ndarray,
                  format_override: tuple[int, str, int] | None = None) -> DecodeResult:
    """Decode an SxS palette-index matrix (stages 7 and 10 of SPEC 8).

    format_override: (version, ecc, mask) from a luminance-domain stage-7 read.
    SPEC 8 makes stage 7 THE format read; when the photo chain provides it, the
    color-classified matrix is never consulted for format bits (a color cast
    can flip is_dark() on all three copies at once)."""
    try:
        s = matrix.shape[0]
        if matrix.shape != (s, s):
            raise _Fail("version mismatch")
        version_from_size = layout.version_from_side(s)
        if version_from_size is None:
            raise _Fail("version mismatch")

        if format_override is not None:
            version, ecc, mask = format_override
        else:
            version, ecc, mask = _read_format(matrix, s)
        if version != version_from_size:
            raise _Fail("version mismatch")

        # Un-mask and collect the module bitstream along the placement path.
        xor = layout.MASK_XOR[mask]
        bits: list[int] = []
        for x, y in layout.placement_path(version):
            value = int(matrix[y, x])
            if layout.mask_condition(mask, x, y):
                value ^= xor
            bits.append((value >> 2) & 1)
            bits.append((value >> 1) & 1)
            bits.append(value & 1)

        # First 8C bits are codewords; the 5 pad bits are ignored (SPEC 5.2).
        c = rs.CODEWORDS[version]
        stream = bytearray()
        for k in range(c):
            byte = 0
            for b in range(8):
                byte = (byte << 1) | bits[8 * k + b]
            stream.append(byte)

        # De-interleave, RS decode, parse envelope.
        try:
            filled = rs.decode_codewords(bytes(stream), version, ecc)
        except rs.RSBlockError as e:
            raise _Fail(str(e)) from None
        try:
            ptype, body, warning = parse_envelope(filled)
        except EnvelopeError as e:
            raise _Fail(str(e)) from None

        result = DecodeResult(
            ok=True, reason=warning, version=version, ecc=ecc, mask=mask,
            ptype=ptype, body=body,
        )
        if ptype in (TYPE_TEXT, TYPE_URL):
            try:
                result.text = body.decode("utf-8")
            except UnicodeDecodeError:
                result.reason = "invalid utf-8 body"
        elif ptype == TYPE_WIFI:
            try:
                result.wifi = parse_wifi_body(body)
            except EnvelopeError as e:
                result.reason = str(e)
        return result
    except _Fail as e:
        return DecodeResult(ok=False, reason=e.reason)


# ---------------------------------------------------------------------------
# Axis-aligned image decode (M2 clean renders + M3 screenshots: scaled,
# resampled, photometric shifts, off-white backgrounds).
# ---------------------------------------------------------------------------

# Lab-tunable (mirrored in spec/constants.json decoder_tunables)
FALLBACK_SEPARATION_FACTOR = 2.0


def _normalize_img(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        img = np.stack([img] * 3, axis=-1)
    if img.shape[2] == 4:
        img = img[:, :, :3]
    return np.ascontiguousarray(img)


def _find_bbox(img: np.ndarray) -> tuple[int, int, int, int] | None:
    """Bounding box of symbol content against a roughly uniform light background.
    Every edge row/column of the symbol contains black modules, so the bbox of
    strongly-contrasting pixels is the symbol boundary."""
    h, w = img.shape[:2]
    border = np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]]).astype(np.int16)
    # Hand-rolled median so the port rule is explicit: sort per channel, average
    # the two middle values (border length is always even). Integer inputs, so
    # the average is exact in float64.
    n = border.shape[0]
    bg = np.empty(3, dtype=np.float64)
    for ch in range(3):
        srt = np.sort(border[:, ch])
        bg[ch] = (float(srt[n // 2 - 1]) + float(srt[n // 2])) / 2.0
    diff = np.abs(img.astype(np.int16) - bg).max(axis=2)
    content = diff > 80  # AA halo pixels blend toward bg and stay below this
    rows = np.flatnonzero(content.any(axis=1))
    cols = np.flatnonzero(content.any(axis=0))
    if rows.size == 0 or cols.size == 0:
        return None
    x0, x1 = int(cols[0]), int(cols[-1])
    y0, y1 = int(rows[0]), int(rows[-1])
    if x1 - x0 < 28 or y1 - y0 < 28:
        return None
    if abs((x1 - x0) - (y1 - y0)) > max(3, (x1 - x0) // 15):
        return None
    return x0, y0, x1 - x0 + 1, y1 - y0 + 1


def _sample_grid(img: np.ndarray, x0: int, y0: int, w: int, h: int, s: int) -> np.ndarray:
    """Sample every module center (3x3 neighborhood mean when pitch allows,
    SPEC 8 stage 9) -> float SxSx3."""
    ih, iw = img.shape[:2]
    cx = np.clip((x0 + (np.arange(s) + 0.5) * w / s).astype(np.int64), 0, iw - 1)
    cy = np.clip((y0 + (np.arange(s) + 0.5) * h / s).astype(np.int64), 0, ih - 1)
    pitch = min(w, h) / s
    radius = 1 if pitch >= 4.0 else 0
    acc = np.zeros((s, s, 3), dtype=np.float64)
    count = 0
    for dy in range(-radius, radius + 1):
        yy = np.clip(cy + dy, 0, ih - 1)
        for dx in range(-radius, radius + 1):
            xx = np.clip(cx + dx, 0, iw - 1)
            acc += img[np.ix_(yy, xx)].astype(np.float64)
            count += 1
    return acc / count


_BW_TEMPLATE_CACHE: dict[int, tuple[np.ndarray, np.ndarray]] = {}


def _bw_template(version: int) -> tuple[np.ndarray, np.ndarray]:
    """(expected_black_mask, expected_white_mask) over the luminance-only function
    cells: finders, separators, timing, calibration rings. Format cells and the
    8 color cells are excluded (they vary / are not B/W)."""
    if version in _BW_TEMPLATE_CACHE:
        return _BW_TEMPLATE_CACHE[version]
    s = layout.side(version)
    m = layout.paint_function_patterns(version, 0)
    known = np.zeros((s, s), dtype=bool)
    for y in range(s):
        for x in range(s):
            if (layout.in_finder(x, y, s) or layout.in_separator(x, y, s)
                    or layout.in_timing(x, y, s)):
                known[y, x] = True
            elif layout.in_calibration(x, y, s) and (x, y) not in layout.calibration_cell_coords(s):
                known[y, x] = True
    black = known & (m == 0)
    white = known & (m == 7)
    _BW_TEMPLATE_CACHE[version] = (black, white)
    return black, white


def _detect_version(img: np.ndarray, x0: int, y0: int, w: int, h: int
                    ) -> tuple[int, np.ndarray] | None:
    """Try each version's grid; score how well the known B/W function cells match.
    Returns (side, sampled SxSx3 grid) for the best version, or None."""
    best = None
    for v in layout.VERSIONS:
        s = layout.side(v)
        if w / s < 2.0:  # under 2 px/module nothing survives
            continue
        grid = _sample_grid(img, x0, y0, w, h, s)
        # Elementwise 3-term sum (fixed order); mask extraction is row-major.
        lum = (grid[:, :, 0] + grid[:, :, 1] + grid[:, :, 2]) / 3.0
        black_mask, white_mask = _bw_template(v)
        b_mean = _mean_seq(lum[black_mask])
        w_mean = _mean_seq(lum[white_mask])
        if w_mean - b_mean < 30:  # no contrast: not this grid
            continue
        thresh = (b_mean + w_mean) / 2
        matches = int((lum[black_mask] < thresh).sum() + (lum[white_mask] >= thresh).sum())
        total = int(black_mask.sum() + white_mask.sum())
        score = matches / total
        if best is None or score > best[0]:
            best = (score, s, grid)
    if best is None or best[0] < 0.90:
        return None
    return best[1], best[2]


# Calibration cell expectations, in cell order 0..7 (SPEC 4.4): channel high sets.
_CAL_HIGH = {0: {4, 5, 6, 7}, 1: {2, 3, 6, 7}, 2: {1, 3, 5, 7}}  # channel idx (R,G,B) -> cells

# Lab-tunables (mirrored in spec/constants.json decoder_tunables). The
# separation floor is decoder behavior layered on top of SPEC 4.4's integrity
# check, not symbology: an ordered-but-flat patch routes to the fallback.
CAL_MIN_SEPARATION = 30.0
SATURATION_CEILING = 250
SATURATION_LOW_MARGIN = 30


def _mean_seq(values) -> float:
    """Explicit fixed-order mean (9.1 doctrine: no np.mean over floats)."""
    total = 0.0
    n = 0
    for v in values:
        total = total + float(v)
        n += 1
    return total / n


def _calibration_thresholds(grid: np.ndarray, s: int) -> tuple[np.ndarray, bool]:
    """Per-channel midpoint thresholds from the 8 calibration cells (SPEC 8 stage 8).
    Returns (thresholds[3], integrity_ok). Explicit-order reductions throughout."""
    cells = [grid[y, x] for (x, y) in layout.calibration_cell_coords(s)]  # 8 x (3,)
    thresholds = np.empty(3)
    ok = True
    for ch in range(3):
        high = _mean_seq(float(cells[i][ch]) for i in sorted(_CAL_HIGH[ch]))
        low = _mean_seq(float(cells[i][ch]) for i in sorted(set(range(8)) - _CAL_HIGH[ch]))
        t = (high + low) / 2.0
        thresholds[ch] = t
        # Integrity check: each channel classifies high in exactly its 4 known cells.
        classified_high = {i for i in range(8) if float(cells[i][ch]) >= t}
        if classified_high != _CAL_HIGH[ch] or high - low < CAL_MIN_SEPARATION:
            ok = False
    return thresholds, ok


def _saturation_clipped(grid: np.ndarray, s: int) -> bool:
    """SPEC 8 stage 8 saturation check, RAW domain: a channel is clipped when
    its LOW references also read near the sensor ceiling. Must be evaluated on
    un-normalized samples — gain normalization moves values off the ceiling."""
    cells = [grid[y, x] for (x, y) in layout.calibration_cell_coords(s)]
    for ch in range(3):
        low = _mean_seq(float(cells[i][ch]) for i in sorted(set(range(8)) - _CAL_HIGH[ch]))
        if low > SATURATION_CEILING - SATURATION_LOW_MARGIN:
            return True
    return False


def _fallback_thresholds(grid: np.ndarray, version: int) -> np.ndarray | None:
    """SPEC 8 stage 8 fallback: per-channel 2-means over data-module samples,
    B/W function patterns as luminance anchors. Returns thresholds or None if
    any channel fails the clean-separation criterion. All reductions are
    explicit sequential loops (9.1 doctrine) — this gate must not flip between
    the Python lab and the Kotlin port."""
    import math
    region = layout.function_region(version)
    data = grid[~region]  # N x 3, row-major order of the region scan
    black_mask, white_mask = _bw_template(version)
    black_vals = grid[black_mask]  # M x 3
    white_vals = grid[white_mask]
    thresholds = np.empty(3)
    for ch in range(3):
        samples = [float(v) for v in data[:, ch]]
        lo = _mean_seq(float(v) for v in black_vals[:, ch])
        hi = _mean_seq(float(v) for v in white_vals[:, ch])
        mid = (lo + hi) / 2.0
        for _ in range(12):
            mid = (lo + hi) / 2.0
            lo_sum = 0.0
            lo_n = 0
            hi_sum = 0.0
            hi_n = 0
            for v in samples:
                if v < mid:
                    lo_sum = lo_sum + v
                    lo_n += 1
                else:
                    hi_sum = hi_sum + v
                    hi_n += 1
            if lo_n == 0 or hi_n == 0:
                return None
            lo = lo_sum / lo_n
            hi = hi_sum / hi_n
        # Pooled within-cluster variance of the final partition (ddof=0).
        sq = 0.0
        for v in samples:
            d = (v - lo) if v < mid else (v - hi)
            sq = sq + d * d
        pooled_var = sq / len(samples)
        if hi - lo <= FALLBACK_SEPARATION_FACTOR * math.sqrt(pooled_var):
            return None
        thresholds[ch] = (lo + hi) / 2.0
    return thresholds


def sample_matrix_from_image(img: np.ndarray) -> tuple[np.ndarray | None, str | None, list[str]]:
    """Locate and sample an axis-aligned symbol. Returns (matrix, fail_reason, flags)."""
    img = _normalize_img(img)
    bbox = _find_bbox(img)
    if bbox is None:
        return None, "no finder triad", []
    detected = _detect_version(img, *bbox)
    if detected is None:
        return None, "no finder triad", []
    s, grid = detected

    flags: list[str] = []
    thresholds, ok = _calibration_thresholds(grid, s)
    # SPEC 8 stage 8 defines TWO gates: integrity AND saturation. This path
    # samples raw values (no gain normalization), so the check runs directly.
    if ok and _saturation_clipped(grid, s):
        ok = False
    if not ok:
        version = layout.version_from_side(s)
        fallback = _fallback_thresholds(grid, version)
        if fallback is None:
            return None, "calibration invalid", []
        thresholds = fallback
        flags.append("calibration fallback")

    bits = (grid >= thresholds.reshape(1, 1, 3)).astype(np.int8)
    matrix = (bits[:, :, 0] << 2) | (bits[:, :, 1] << 1) | bits[:, :, 2]
    return matrix.astype(np.int8), None, flags


def decode_image(img: np.ndarray) -> DecodeResult:
    """Decode any image: the cheap axis-aligned path first (clean renders,
    screenshots), then the full photo CV chain (SPEC 8) on failure."""
    matrix, fail, flags = sample_matrix_from_image(img)
    if matrix is not None:
        result = decode_matrix(matrix)
        if result.ok:
            result.flags.extend(flags)
            return result
    from .photo import decode_photo  # lazy: photo.py imports this module
    result, _trace = decode_photo(img)
    if not result.ok and fail == "no finder triad" and result.reason == "no finder triad":
        result.reason = "no finder triad"
    return result


def decode_png(path: str) -> DecodeResult:
    from PIL import Image
    with Image.open(path) as im:
        img = np.asarray(im.convert("RGB"))
    return decode_image(img)
