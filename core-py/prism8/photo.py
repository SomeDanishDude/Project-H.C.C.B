"""SPEC 8 stages 1-11 — the full camera-photo decode chain (M4, the swamp).

Every stage records its intermediates in PhotoTrace so the debug suite (SPEC's
section 8) can show exactly where and why a frame fails. Every failure is a
structured reason.

Spec-path numerics (project description 9.1): float64, only + - * / sqrt
(math.sqrt — `** 0.5` compiles to pow(), which is not correctly rounded),
explicit reduction order, half-up pixel snapping (floor(x+0.5), matching
Kotlin's Math.round; np.rint would be banker's rounding). All coordinates are
integer-center: pixel i's center is coordinate i.
"""

import math
from dataclasses import dataclass, field

import numpy as np

from . import layout
from .binarize import downscale, luminance_sum, adaptive_threshold
from .decode import (
    DecodeResult, decode_matrix, _calibration_thresholds, _fallback_thresholds,
    _saturation_clipped, _bw_template,
)
from .finder import scan_finders, cluster_candidates, select_triads, refine_center, Triad, Cluster
from .homography import (
    solve_dlt, apply_h, apply_h_point, fit_line_tls, intersect_lines,
    bilinear_sample, gauss_solve,
)

# Lab-tunables (mirrored in spec/constants.json decoder_tunables).
TIMING_SCORE_MIN = 0.80
RING_SCORE_MIN = 0.85
GAIN_MIN_RANGE = 20.0
GRAY_SPREAD_MAX = 20.0   # max mean channel spread for a patch to count as grayscale
GRAY_MIN_GAP = 10.0      # min adjacent separation between the 8 luma references

# A B/W-printed symbol collapses the palette to 8 luma levels whose ORDER is
# fixed by Rec.601-style luma weights: idx 0(black) < 1(blue) < 4(red) <
# 5(magenta) < 2(green) < 3(cyan) < 6(yellow) < 7(white). The order is the
# grayscale analog of SPEC 4.4's integrity check.
GRAY_LUMA_ORDER = (0, 1, 4, 5, 2, 3, 6, 7)

# Corner-search corridor bands, as fractions of the TL->parallelogram-point
# distance. The true ring corner sits at 1.08-1.16x affinely; perspective and
# keystone can push it well past that, and dark clutter can sit anywhere — so
# each band is tried in order and validated by the stage-5 timing evidence.
CORNER_BANDS = ((0.95, 1.22), (1.22, 1.48), (1.48, 1.75))

# Stage depth for failure bookkeeping: report the failure of the attempt that
# progressed FURTHEST, not whichever candidate happened to be tried last.
_STAGE_RANK = {"finder": 0, "provisional homography": 1, "ring corner": 2,
               "version": 3, "final homography": 4}


@dataclass
class PhotoTrace:
    img: np.ndarray | None = None            # downscaled RGB
    binary: np.ndarray | None = None         # adaptive-threshold output (True = dark)
    clusters: list[Cluster] = field(default_factory=list)
    triad: Triad | None = None
    h_unit: np.ndarray | None = None         # provisional unit-frame homography
    timing_scores: dict = field(default_factory=dict)  # per candidate side: (h, v)
    s: int | None = None
    br_corner: tuple[float, float] | None = None
    br_from_fit: bool = False
    h: np.ndarray | None = None              # final module-coords homography
    grid_raw: np.ndarray | None = None       # SxSx3 sampled module colors
    grid_norm: np.ndarray | None = None      # after local gain normalization
    thresholds: np.ndarray | None = None
    gray_refs: np.ndarray | None = None      # 8 luma references in grayscale mode
    calibration_fallback: bool = False
    matrix: np.ndarray | None = None
    confidence: np.ndarray | None = None     # SxSx3 |value - threshold|
    fail_stage: str | None = None


class _Fail(Exception):
    def __init__(self, reason: str, stage: str):
        super().__init__(reason)
        self.reason = reason
        self.stage = stage


def _unit(vx: float, vy: float) -> tuple[float, float]:
    n = math.sqrt(vx * vx + vy * vy)
    return (vx / n, vy / n) if n > 1e-9 else (0.0, 0.0)


def _snap(coords: np.ndarray, limit: int) -> np.ndarray:
    """Half-up pixel snap: floor(x + 0.5), clipped. One rounding rule for the
    whole spec path (Kotlin Math.round matches; np.rint would not)."""
    return np.clip(np.floor(coords + 0.5).astype(np.int64), 0, limit - 1)


def _sample_segment_dark(binary: np.ndarray, a: tuple[float, float],
                         b: tuple[float, float], n: int) -> np.ndarray:
    # Explicit i/(n-1) — np.linspace's step-based evaluation rounds differently
    # from the naive loop the Kotlin port will write.
    ts = np.arange(n, dtype=np.float64) / (n - 1.0)
    xs = _snap(a[0] + (b[0] - a[0]) * ts, binary.shape[1])
    ys = _snap(a[1] + (b[1] - a[1]) * ts, binary.shape[0])
    dark = binary[ys, xs]
    # 3-sample majority smoothing kills single-sample noise flips (portable).
    sm = dark.copy()
    sm[1:-1] = (dark[:-2].astype(np.int8) + dark[1:-1] + dark[2:]) >= 2
    return sm


# ---------------------------------------------------------------------------
# Stage 6a — the version-free fourth-corner landmark (SPEC 4.4)
# ---------------------------------------------------------------------------

def _coarse_ring_corner(binary: np.ndarray, tl: tuple[float, float],
                        tr: tuple[float, float], bl: tuple[float, float],
                        band: tuple[float, float]) -> tuple[float, float] | None:
    """The calibration ring's outer corner: the outermost dark pixel along the
    TL->BR diagonal within one corridor band. Ties (structurally common on the
    exact diagonal) resolve to the FIRST maximum in row-major window order —
    a normative tie rule the port must copy."""
    fx = tr[0] + bl[0] - tl[0]
    fy = tr[1] + bl[1] - tl[1]
    dx = fx - tl[0]
    dy = fy - tl[1]
    d_len = math.sqrt(dx * dx + dy * dy)
    if d_len < 8:
        return None
    gx, gy = dx / d_len, dy / d_len
    px_, py_ = -gy, gx
    lo_t = band[0] * d_len
    hi_t = band[1] * d_len

    xs_min = int(max(0, min(tl[0] + gx * lo_t, tl[0] + gx * hi_t) - 0.3 * d_len))
    xs_max = int(min(binary.shape[1], max(tl[0] + gx * lo_t, tl[0] + gx * hi_t) + 0.3 * d_len))
    ys_min = int(max(0, min(tl[1] + gy * lo_t, tl[1] + gy * hi_t) - 0.3 * d_len))
    ys_max = int(min(binary.shape[0], max(tl[1] + gy * lo_t, tl[1] + gy * hi_t) + 0.3 * d_len))
    if xs_max - xs_min < 3 or ys_max - ys_min < 3:
        return None
    win = binary[ys_min:ys_max, xs_min:xs_max]
    wys, wxs = np.nonzero(win)  # row-major enumeration — the tie-break order
    if wys.size == 0:
        return None
    ax = (xs_min + wxs).astype(np.float64) - tl[0]
    ay = (ys_min + wys).astype(np.float64) - tl[1]
    t = ax * gx + ay * gy
    perp = ax * px_ + ay * py_
    ok = (t > lo_t) & (t < hi_t) & (np.abs(perp) < 0.25 * d_len)
    if not ok.any():
        return None
    k = int(np.argmax(np.where(ok, t, -1e18)))  # first max in row-major order
    return float(xs_min + wxs[k]), float(ys_min + wys[k])


# ---------------------------------------------------------------------------
# Stage 5 — version detection through 4-anchor projective candidate frames
# ---------------------------------------------------------------------------

def _candidate_h(s: int, tl, tr, bl, corner) -> np.ndarray | None:
    """Module-coords homography for candidate side s: three finder centers plus
    the ring's outer corner at module point (S, S)."""
    return solve_dlt([(3.5, 3.5), (s - 3.5, 3.5), (3.5, s - 3.5), (float(s), float(s))],
                     [tl, tr, bl, corner])


def _sample_binary_modules(binary: np.ndarray, h: np.ndarray,
                           mxs: np.ndarray, mys: np.ndarray) -> np.ndarray:
    px, py = apply_h(h, mxs, mys)
    return binary[_snap(py, binary.shape[0]), _snap(px, binary.shape[1])]


def _timing_score(binary: np.ndarray, h: np.ndarray, s: int, horizontal: bool) -> float:
    """Fraction of timing modules matching the alternation (black at even index)."""
    idx = np.arange(8, s - 8, dtype=np.float64)
    centers = idx + 0.5
    const = np.full_like(centers, 6.5)
    dark = (_sample_binary_modules(binary, h, centers, const) if horizontal
            else _sample_binary_modules(binary, h, const, centers))
    expected = (idx.astype(np.int64) % 2) == 0
    return float(np.count_nonzero(dark == expected)) / expected.size


_RING_COORDS_CACHE: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}


def _ring_coords(s: int):
    """Module centers of the calibration patch's black and white rings (SPEC 4.4)."""
    if s in _RING_COORDS_CACHE:
        return _RING_COORDS_CACHE[s]
    black = []
    for x in range(s - 8, s):
        black.append((x, s - 6))
        black.append((x, s - 1))
    for y in range(s - 5, s - 1):
        black.append((s - 8, y))
        black.append((s - 1, y))
    white = []
    for x in range(s - 7, s - 1):
        white.append((x, s - 5))
        white.append((x, s - 2))
    for y in range(s - 4, s - 2):
        white.append((s - 7, y))
        white.append((s - 2, y))
    bx = np.array([c[0] + 0.5 for c in black])
    by = np.array([c[1] + 0.5 for c in black])
    wx = np.array([c[0] + 0.5 for c in white])
    wy = np.array([c[1] + 0.5 for c in white])
    _RING_COORDS_CACHE[s] = (bx, by, wx, wy)
    return bx, by, wx, wy


def _ring_score(binary: np.ndarray, h: np.ndarray, s: int) -> float:
    """Fraction of calibration-ring modules with the expected luminance — the
    patch's 'alignment-pattern surrogate' role (SPEC 4.4). Timing alternation
    alone can alias under a consistently-shifted frame; the asymmetric ring
    structure cannot."""
    bx, by, wx, wy = _ring_coords(s)
    dark_b = _sample_binary_modules(binary, h, bx, by)
    dark_w = _sample_binary_modules(binary, h, wx, wy)
    matches = int(np.count_nonzero(dark_b)) + int(np.count_nonzero(~dark_w))
    return matches / (dark_b.size + dark_w.size)


def _read_format_copy1(binary: np.ndarray, h: np.ndarray, s: int) -> int:
    coords = layout.format_copy_coords(s)[0]
    mxs = np.array([c[0] + 0.5 for c in coords], dtype=np.float64)
    mys = np.array([c[1] + 0.5 for c in coords], dtype=np.float64)
    dark = _sample_binary_modules(binary, h, mxs, mys)
    word = 0
    for bit in dark:
        word = (word << 1) | int(bit)
    return word


def _detect_version(binary: np.ndarray, tl, tr, bl, corner,
                    trace: PhotoTrace) -> int:
    """SPEC 8 stage 5: walk both timing lines per candidate version through a
    true 4-anchor projective frame; normative resolution rule (agree -> use;
    disagree -> format copy 1 hint, accepted only when the word read through
    frame s names version s itself)."""
    best_h: tuple[float, int] | None = None
    best_v: tuple[float, int] | None = None
    hs: dict[int, np.ndarray] = {}
    for v in layout.VERSIONS:
        s = layout.side(v)
        h = _candidate_h(s, tl, tr, bl, corner)
        if h is None:
            continue
        hs[s] = h
        sc_h = _timing_score(binary, h, s, horizontal=True)
        sc_v = _timing_score(binary, h, s, horizontal=False)
        sc_r = _ring_score(binary, h, s)
        trace.timing_scores[s] = (round(sc_h, 3), round(sc_v, 3), round(sc_r, 3))
        if sc_r < RING_SCORE_MIN:
            continue  # a shifted/false frame aliases timing but never the ring
        if sc_h >= TIMING_SCORE_MIN and (best_h is None or sc_h > best_h[0]):
            best_h = (sc_h, s)
        if sc_v >= TIMING_SCORE_MIN and (best_v is None or sc_v > best_v[0]):
            best_v = (sc_v, s)

    if best_h and best_v and best_h[1] == best_v[1]:
        return best_h[1]

    # Disagreement (or one line unreadable): format copy 1 as the hint. A word
    # read through frame s is meaningful only if it names version s — a parse
    # through the geometrically wrong frame is structured garbage that must not
    # be allowed to elect a different proposal.
    proposals = {c[1] for c in (best_h, best_v) if c}
    for s in sorted(proposals):
        word = _read_format_copy1(binary, hs[s], s)
        parsed = layout.parse_format_word(word)
        if parsed is not None and layout.side(parsed[0]) == s:
            return s
    raise _Fail("version mismatch", "version")


# ---------------------------------------------------------------------------
# Stage 6b — fine corner refinement against the ring's outer edges
# ---------------------------------------------------------------------------

def _ray_last_dark_to_light(binary: np.ndarray, center: tuple[float, float],
                            direction: tuple[float, float], reach_px: float
                            ) -> tuple[float, float] | None:
    """Sample a ray center +/- reach along `direction`; return the image point of
    the LAST dark->light transition (the ring's outer edge)."""
    a = (center[0] - direction[0] * reach_px, center[1] - direction[1] * reach_px)
    b = (center[0] + direction[0] * reach_px, center[1] + direction[1] * reach_px)
    n = max(24, int(reach_px * 4))
    dark = _sample_segment_dark(binary, a, b, n)
    trans = None
    for i in range(n - 1):
        if dark[i] and not dark[i + 1]:
            trans = i
    if trans is None:
        return None
    t = (trans + 0.5) / (n - 1)
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def _refine_br_corner(binary: np.ndarray, c0: tuple[float, float], s: int,
                      tl: tuple[float, float], tr: tuple[float, float],
                      bl: tuple[float, float]) -> tuple[tuple[float, float], bool]:
    """SPEC 8 stage 6 fine step: edge rays anchored at the coarse ring corner,
    TLS line fits along the ring's outer right and bottom edges, intersection.
    The module size is estimated LOCALLY at the corner (corner -> TR-center
    distance over its known module count) — the finder-mean size is wrong there
    under perspective."""
    dmod = math.sqrt(3.5 * 3.5 + (s - 3.5) * (s - 3.5))  # corner->TR in modules
    dpx = math.sqrt((c0[0] - tr[0]) ** 2 + (c0[1] - tr[1]) ** 2)
    m = dpx / dmod if dmod > 0 else 1.0
    if m < 1.5:
        return c0, False

    ev = _unit(bl[0] - tl[0], bl[1] - tl[1])  # right-edge direction (top->bottom)
    eh = _unit(tr[0] - tl[0], tr[1] - tl[1])  # bottom-edge direction (left->right)
    right_pts = []
    bottom_pts = []
    for i in (0.8, 1.5, 2.2, 2.9, 3.6):  # stays inside the 6-module-tall right edge
        p = (c0[0] - ev[0] * i * m, c0[1] - ev[1] * i * m)
        hit = _ray_last_dark_to_light(binary, p, eh, 1.6 * m)
        if hit is not None:
            right_pts.append(hit)
        p = (c0[0] - eh[0] * i * m, c0[1] - eh[1] * i * m)
        hit = _ray_last_dark_to_light(binary, p, ev, 1.6 * m)
        if hit is not None:
            bottom_pts.append(hit)

    if len(right_pts) >= 3 and len(bottom_pts) >= 3:
        l_right = fit_line_tls(right_pts)
        l_bottom = fit_line_tls(bottom_pts)
        if l_right and l_bottom:
            corner = intersect_lines(l_right, l_bottom)
            if corner is not None:
                dx = corner[0] - c0[0]
                dy = corner[1] - c0[1]
                if math.sqrt(dx * dx + dy * dy) <= 2.0 * m:
                    return corner, True
    return c0, False  # the coarse corner still beats the parallelogram estimate


def _check_h_sane(h: np.ndarray, s: int, img_w: int, img_h: int) -> bool:
    """All four symbol corners must project finitely (w bounded away from the
    horizon) and near the frame — otherwise samplers would silently clamp
    garbage border pixels into module data."""
    for (mx, my) in ((0.0, 0.0), (float(s), 0.0), (0.0, float(s)), (float(s), float(s))):
        w = h[2, 0] * mx + h[2, 1] * my + h[2, 2]
        if not (abs(w) > 1e-9):
            return False
        px = (h[0, 0] * mx + h[0, 1] * my + h[0, 2]) / w
        py = (h[1, 0] * mx + h[1, 1] * my + h[1, 2]) / w
        if not (math.isfinite(px) and math.isfinite(py)):
            return False
        if px < -0.5 * img_w or px > 1.5 * img_w or py < -0.5 * img_h or py > 1.5 * img_h:
            return False
    return True


# ---------------------------------------------------------------------------
# Stage 8 helpers — local gain normalization (illumination gradients, SHOULD)
# ---------------------------------------------------------------------------

def _fit_plane(points: list[tuple[float, float, float]]) -> tuple[float, float, float] | None:
    """Least-squares z = a + b*x + c*y via hand-rolled 3x3 normal equations."""
    n = len(points)
    if n < 3:
        return None
    sx = sy = sz = sxx = sxy = syy = sxz = syz = 0.0
    for (x, y, z) in points:
        sx = sx + x
        sy = sy + y
        sz = sz + z
        sxx = sxx + x * x
        sxy = sxy + x * y
        syy = syy + y * y
        sxz = sxz + x * z
        syz = syz + y * z
    sol = gauss_solve(
        [[float(n), sx, sy], [sx, sxx, sxy], [sy, sxy, syy]],
        [sz, sxz, syz],
    )
    return (sol[0], sol[1], sol[2]) if sol else None


def _gain_normalize(grid: np.ndarray, version: int) -> np.ndarray:
    """Map each module's local dynamic range onto the global one, per channel,
    using planes fitted through the known-white and known-black function cells.
    Channels whose global white/black span collapses are left untouched — a
    negative or near-zero span would silently invert the channel."""
    s = layout.side(version)
    black_mask, white_mask = _bw_template(version)
    ys, xs = np.mgrid[0:s, 0:s]
    out = grid.copy()
    for ch in range(3):
        white_pts = [(float(x), float(y), float(grid[y, x, ch]))
                     for y, x in zip(*np.nonzero(white_mask))]
        black_pts = [(float(x), float(y), float(grid[y, x, ch]))
                     for y, x in zip(*np.nonzero(black_mask))]
        pw = _fit_plane(white_pts)
        pk = _fit_plane(black_pts)
        if pw is None or pk is None:
            continue
        w_local = pw[0] + pw[1] * xs + pw[2] * ys
        k_local = pk[0] + pk[1] * xs + pk[2] * ys
        # Global references: plane values at the symbol center (explicit, portable).
        cx = (s - 1) / 2.0
        w_global = pw[0] + pw[1] * cx + pw[2] * cx
        k_global = pk[0] + pk[1] * cx + pk[2] * cx
        if w_global - k_global < GAIN_MIN_RANGE:
            continue
        span = np.maximum(w_local - k_local, GAIN_MIN_RANGE)
        out[:, :, ch] = (grid[:, :, ch] - k_local) * ((w_global - k_global) / span) + k_global
    return out


# ---------------------------------------------------------------------------
# Stage 8b — grayscale (B/W print) mode: nearest-prototype classification.
# Decoder-internal, no symbology change (the master doc's parking lot names
# nearest-prototype classification as the sanctioned alternative).
# ---------------------------------------------------------------------------

def _white_balance_for_gray(grid: np.ndarray, version: int) -> np.ndarray:
    """Equalize the channel whites using the known-white function cells, so a
    white-balance cast (tungsten light, yellowed paper) cannot disguise an
    achromatic B/W-printed capture as chromatic. Used ONLY by the grayscale
    detection/classification path — the color path never sees this grid."""
    _black_mask, white_mask = _bw_template(version)
    vals = grid[white_mask]  # N x 3, row-major
    w = [0.0, 0.0, 0.0]
    for ch in range(3):
        total = 0.0
        for v in vals[:, ch]:
            total = total + float(v)
        w[ch] = total / len(vals)
    mean_w = (w[0] + w[1] + w[2]) / 3.0
    out = grid.copy()
    for ch in range(3):
        if w[ch] > 30.0:
            out[:, :, ch] = grid[:, :, ch] * (mean_w / w[ch])
    return out


def _grayscale_refs(grid: np.ndarray, s: int) -> tuple[np.ndarray | None, bool]:
    """(refs, patch_achromatic): refs are the 8 reference lumas when the patch
    reads as 8 achromatic, correctly-ordered, cleanly-separated levels;
    patch_achromatic reports the spread test alone (an achromatic patch whose
    ladder FAILED means a degraded B/W capture, not a color one)."""
    cells = [grid[y, x] for (x, y) in layout.calibration_cell_coords(s)]
    spread_sum = 0.0
    lumas = []
    for i in range(8):
        r = float(cells[i][0])
        g = float(cells[i][1])
        b = float(cells[i][2])
        mx = max(r, g, b)
        mn = min(r, g, b)
        spread_sum = spread_sum + (mx - mn)
        lumas.append((r + g + b) / 3.0)
    achromatic = spread_sum / 8.0 <= GRAY_SPREAD_MAX
    if not achromatic:
        return None, False  # patch is chromatic — this is a color capture
    # Order + separation check (the grayscale integrity analog).
    prev = None
    for idx in GRAY_LUMA_ORDER:
        if prev is not None and lumas[idx] - prev < GRAY_MIN_GAP:
            return None, True
        prev = lumas[idx]
    return np.array(lumas), True


def _data_achromatic(grid: np.ndarray, version: int) -> bool:
    """Mean channel spread over the data modules — decides whether the 2-means
    color fallback can possibly help (chromatic data) or would only emit
    garbage bits (achromatic data from a degraded B/W capture)."""
    region = layout.function_region(version)
    vals = grid[~region]  # N x 3, row-major
    total = 0.0
    n = 0
    for i in range(vals.shape[0]):
        r = float(vals[i, 0])
        g = float(vals[i, 1])
        b = float(vals[i, 2])
        total = total + (max(r, g, b) - min(r, g, b))
        n += 1
    return total / n <= GRAY_SPREAD_MAX


def _classify_grayscale(grid: np.ndarray, refs: np.ndarray, s: int
                        ) -> tuple[np.ndarray, np.ndarray]:
    """Nearest-reference-luma classification; ties resolve to the lower palette
    index (deterministic). Returns (matrix, per-module confidence margin)."""
    lum = (grid[:, :, 0] + grid[:, :, 1] + grid[:, :, 2]) / 3.0
    matrix = np.zeros((s, s), dtype=np.int8)
    confidence = np.zeros((s, s), dtype=np.float64)
    for y in range(s):
        for x in range(s):
            v = lum[y, x]
            best_idx = 0
            best_d = abs(v - refs[0])
            second = 1e18
            for i in range(1, 8):
                d = abs(v - refs[i])
                if d < best_d:
                    second = best_d
                    best_d = d
                    best_idx = i
                elif d < second:
                    second = d
            matrix[y, x] = best_idx
            confidence[y, x] = (second - best_d) / 2.0
    return matrix, confidence


# ---------------------------------------------------------------------------
# Stage 9 — module sampling
# ---------------------------------------------------------------------------

def _sample_grid(img: np.ndarray, h: np.ndarray, s: int) -> np.ndarray:
    """3x3 pixel-neighborhood average at every module center (SPEC 8 stage 9)."""
    ys, xs = np.mgrid[0:s, 0:s]
    mx = (xs + 0.5).astype(np.float64).ravel()
    my = (ys + 0.5).astype(np.float64).ravel()
    px, py = apply_h(h, mx, my)
    acc = np.zeros((s * s, 3), dtype=np.float64)
    for dy in (-1.0, 0.0, 1.0):
        for dx in (-1.0, 0.0, 1.0):
            acc = acc + bilinear_sample(img, px + dx, py + dy)
    return (acc / 9.0).reshape(s, s, 3)


def _read_format_stage7(binary: np.ndarray, h: np.ndarray, s: int) -> int:
    """Stage 7: luminance-only format read via the final homography — per
    module a 3x3 binary majority at the snapped center, then the 3-copy
    per-bit vote (SPEC 4.3)."""
    word = 0
    ih, iw = binary.shape
    for bit_pos in range(8):
        votes = 0
        for copy in layout.format_copy_coords(s):
            x, y = copy[bit_pos]
            px, py = apply_h_point(h, x + 0.5, y + 0.5)
            cx = int(min(max(math.floor(px + 0.5), 1), iw - 2))
            cy = int(min(max(math.floor(py + 0.5), 1), ih - 2))
            dark_count = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    dark_count += 1 if binary[cy + dy, cx + dx] else 0
            votes += 1 if dark_count >= 5 else 0
        word = (word << 1) | (1 if votes >= 2 else 0)
    return word


# ---------------------------------------------------------------------------
# The pipeline
# ---------------------------------------------------------------------------

def decode_photo(img: np.ndarray) -> tuple[DecodeResult, PhotoTrace]:
    trace = PhotoTrace()
    deepest: _Fail = _Fail("no finder triad", "finder")

    def note_fail(f: _Fail) -> None:
        nonlocal deepest
        if _STAGE_RANK.get(f.stage, 99) >= _STAGE_RANK.get(deepest.stage, -1):
            deepest = f

    try:
        # Stages 1-2
        if img.ndim == 2:
            img = np.stack([img] * 3, axis=-1)
        if img.shape[2] == 4:
            img = img[:, :, :3]
        img = downscale(np.ascontiguousarray(img))
        trace.img = img
        lum = luminance_sum(img)
        binary = adaptive_threshold(lum)
        trace.binary = binary

        # Stage 3
        clusters = cluster_candidates(scan_finders(binary))
        trace.clusters = clusters
        triads = select_triads(clusters)
        if not triads:
            raise _Fail("no finder triad", "finder")

        # Stages 4 + 6a + 5, validated per (triad, corner-band) candidate: a
        # wrong triad role assignment or a clutter-hijacked corner produces
        # garbage timing scores; the first combination whose timing lines agree
        # wins. Failures keep the DEEPEST stage reached for honest reporting.
        chosen = None
        for triad in triads:
            tl = refine_center(binary, *triad.tl, triad.module)
            tr = refine_center(binary, *triad.tr, triad.module)
            bl = refine_center(binary, *triad.bl, triad.module)
            fourth = (tr[0] + bl[0] - tl[0], tr[1] + bl[1] - tl[1])
            h_unit = solve_dlt([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)],
                               [tl, tr, bl, fourth])
            if h_unit is None:
                note_fail(_Fail("no finder triad", "provisional homography"))
                continue
            found_corner = False
            for band in CORNER_BANDS:
                c0 = _coarse_ring_corner(binary, tl, tr, bl, band)
                if c0 is None:
                    continue
                found_corner = True
                try:
                    s = _detect_version(binary, tl, tr, bl, c0, trace)
                except _Fail as e:
                    note_fail(e)
                    continue
                chosen = (triad, tl, tr, bl, h_unit, c0, s)
                break
            if chosen is not None:
                break
            if not found_corner:
                note_fail(_Fail("no finder triad", "ring corner"))
        if chosen is None:
            raise deepest
        triad, tl, tr, bl, h_unit, c0, s = chosen
        trace.triad = triad
        trace.h_unit = h_unit
        trace.s = s
        version = layout.version_from_side(s)

        # Stage 6b
        br, from_fit = _refine_br_corner(binary, c0, s, tl, tr, bl)
        trace.br_corner = br
        trace.br_from_fit = from_fit
        h = _candidate_h(s, tl, tr, bl, br)
        if h is None or not _check_h_sane(h, s, img.shape[1], img.shape[0]):
            # The refined corner broke the frame; the coarse corner already
            # passed stage-5 validation, so fall back to it.
            h = _candidate_h(s, tl, tr, bl, c0)
            trace.br_corner = c0
            trace.br_from_fit = False
            if h is None or not _check_h_sane(h, s, img.shape[1], img.shape[0]):
                raise _Fail("no finder triad", "final homography")
        trace.h = h

        # Stage 7 — the normative luminance-only format read. Its word drives
        # the back half; the color-classified matrix is never re-consulted
        # (SPEC 8 stage 7 + review finding: casts flip all 3 copies at once).
        word = _read_format_stage7(binary, h, s)
        if not layout.format_parity_ok(word):
            raise _Fail("format parity fail", "format")
        if not layout.format_fields_valid(word):
            raise _Fail("format invalid", "format")
        fmt_version, fmt_ecc, fmt_mask = layout.parse_format_word(word)
        if fmt_version != version:
            raise _Fail("version mismatch", "format")

        # Stages 8-9 — sample, saturation-check RAW, gain-normalize, calibrate.
        grid_raw = _sample_grid(img, h, s)
        trace.grid_raw = grid_raw
        clipped = _saturation_clipped(grid_raw, s)  # raw domain (SPEC stage 8)
        grid = _gain_normalize(grid_raw, version)
        trace.grid_norm = grid

        thresholds, cal_ok = _calibration_thresholds(grid, s)
        if clipped:
            cal_ok = False
        grayscale = False
        gray_grid = None
        if cal_ok:
            trace.thresholds = thresholds
        else:
            # Grayscale detection MUST precede the 2-means fallback: on 8-level
            # achromatic data the per-channel 2-means can "separate cleanly"
            # and emit garbage bits. Detection runs on a white-balanced copy so
            # a cast (tungsten, aged paper) cannot disguise a B/W print.
            gray_grid = _white_balance_for_gray(grid, version)
            gray_refs, patch_achromatic = _grayscale_refs(gray_grid, s)
            if gray_refs is not None:
                grayscale = True
                trace.gray_refs = gray_refs
            elif patch_achromatic and _data_achromatic(gray_grid, version):
                # Degraded B/W capture (clipped/dim ladder): the color 2-means
                # would only burn a garbage RS decode — refuse honestly.
                raise _Fail("calibration invalid", "calibration")
            else:
                fallback = _fallback_thresholds(grid, version)
                if fallback is None:
                    raise _Fail("calibration invalid", "calibration")
                thresholds = fallback
                trace.calibration_fallback = True
                trace.thresholds = thresholds

        if grayscale:
            matrix, conf = _classify_grayscale(gray_grid, trace.gray_refs, s)
            trace.matrix = matrix
            trace.confidence = np.stack([conf] * 3, axis=-1)
        else:
            bits = (grid >= thresholds.reshape(1, 1, 3))
            matrix = ((bits[:, :, 0].astype(np.int8) << 2)
                      | (bits[:, :, 1].astype(np.int8) << 1)
                      | bits[:, :, 2].astype(np.int8))
            trace.matrix = matrix
            trace.confidence = np.abs(grid - thresholds.reshape(1, 1, 3))

        # Stage 10 — the shared back half, driven by the stage-7 format word.
        result = decode_matrix(matrix, format_override=(fmt_version, fmt_ecc, fmt_mask))
        if result.ok and trace.calibration_fallback:
            result.flags.append("calibration fallback")
        if result.ok and grayscale:
            result.flags.append("grayscale")
        if not result.ok:
            trace.fail_stage = "matrix"
        return result, trace
    except _Fail as e:
        trace.fail_stage = e.stage
        return DecodeResult(ok=False, reason=e.reason), trace
