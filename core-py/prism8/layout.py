"""SPEC 3–5 — symbol geometry: versions, function region, placement path, masks, format word.

All coordinates are (x, y): x = column, y = row, 0-indexed from top-left (SPEC 1).
Matrices are numpy arrays indexed [y, x] holding palette indices 0..7.
The coordinate formulas here are the source of truth; the region bitmaps in
spec/constants.json are a generated cross-check only.
"""

import numpy as np

from .palette import BLACK, WHITE

VERSIONS = (1, 2, 3, 4)
ECC_LEVELS = ("L", "M", "H")
ECC_BITS = {"L": 0b00, "M": 0b01, "H": 0b10}
ECC_FROM_BITS = {v: k for k, v in ECC_BITS.items()}

# SPEC 5.3 mask table: XOR value applied to the 3-bit module value when the condition holds.
MASK_XOR = (0b000, 0b111, 0b111, 0b101)


def mask_condition(mask: int, x: int, y: int) -> bool:
    if mask == 0:
        return False
    if mask == 1:
        return (x + y) % 2 == 0
    if mask == 2:
        return y % 2 == 0
    if mask == 3:
        return x % 2 == 0
    raise ValueError(f"invalid mask {mask}")


def side(version: int) -> int:
    """S(v) = 21 + 8v."""
    if version not in VERSIONS:
        raise ValueError(f"invalid version {version}")
    return 21 + 8 * version


def version_from_side(s: int) -> int | None:
    v, rem = divmod(s - 21, 8)
    return v if rem == 0 and v in VERSIONS else None


# ---------------------------------------------------------------------------
# Function-region membership (SPEC 4)
# ---------------------------------------------------------------------------

def in_finder(x: int, y: int, s: int) -> bool:
    return (x <= 6 and y <= 6) or (x >= s - 7 and y <= 6) or (x <= 6 and y >= s - 7)


def in_separator(x: int, y: int, s: int) -> bool:
    # TL: row y=7 x=0..7 + column x=7 y=0..6
    if (y == 7 and x <= 7) or (x == 7 and y <= 6):
        return True
    # TR: row y=7 x=S-8..S-1 + column x=S-8 y=0..6
    if (y == 7 and x >= s - 8) or (x == s - 8 and y <= 6):
        return True
    # BL: row y=S-8 x=0..7 + column x=7 y=S-7..S-1
    if (y == s - 8 and x <= 7) or (x == 7 and y >= s - 7):
        return True
    return False


def in_timing(x: int, y: int, s: int) -> bool:
    return (y == 6 and 8 <= x <= s - 9) or (x == 6 and 8 <= y <= s - 9)


def format_copy_coords(s: int) -> list[list[tuple[int, int]]]:
    """Three format-word copies, each 8 cells in b7..b0 order (SPEC 4.3)."""
    copy1 = [(0, 8), (1, 8), (2, 8), (3, 8), (4, 8), (5, 8), (7, 8), (8, 8)]
    copy2 = [(s - 8 + i, 8) for i in range(8)]
    copy3 = [(8, s - 8 + i) for i in range(8)]
    return [copy1, copy2, copy3]


def in_format_strip(x: int, y: int, s: int) -> bool:
    for copy in format_copy_coords(s):
        if (x, y) in copy:
            return True
    return False


def in_calibration(x: int, y: int, s: int) -> bool:
    """Full 8x6 calibration patch footprint (SPEC 4.4)."""
    return s - 8 <= x <= s - 1 and s - 6 <= y <= s - 1


def in_function_region(x: int, y: int, s: int) -> bool:
    return (
        in_finder(x, y, s)
        or in_separator(x, y, s)
        or in_timing(x, y, s)
        or in_format_strip(x, y, s)
        or in_calibration(x, y, s)
    )


_REGION_CACHE: dict[int, np.ndarray] = {}


def function_region(version: int) -> np.ndarray:
    """Boolean SxS array [y, x]: True = function region, False = data module."""
    if version in _REGION_CACHE:
        return _REGION_CACHE[version]
    s = side(version)
    region = np.zeros((s, s), dtype=bool)
    for y in range(s):
        for x in range(s):
            region[y, x] = in_function_region(x, y, s)
    _REGION_CACHE[version] = region
    return region


def data_module_count(version: int) -> int:
    return int((~function_region(version)).sum())


# ---------------------------------------------------------------------------
# Placement path (SPEC 5.1)
# ---------------------------------------------------------------------------

def placement_path(version: int) -> list[tuple[int, int]]:
    """Boustrophedon by physical row parity, skipping the function region."""
    s = side(version)
    region = function_region(version)
    path: list[tuple[int, int]] = []
    for y in range(s):
        xs = range(s) if y % 2 == 0 else range(s - 1, -1, -1)
        for x in xs:
            if not region[y, x]:
                path.append((x, y))
    return path


# ---------------------------------------------------------------------------
# Format word (SPEC 4.3)
# ---------------------------------------------------------------------------

def build_format_word(version: int, ecc: str, mask: int) -> int:
    if version not in VERSIONS:
        raise ValueError(f"invalid version {version}")
    if ecc not in ECC_BITS:
        raise ValueError(f"invalid ecc {ecc}")
    if mask not in (0, 1, 2, 3):
        raise ValueError(f"invalid mask {mask}")
    word = (version << 5) | (ECC_BITS[ecc] << 3) | (mask << 1)
    word |= bin(word).count("1") & 1  # even total weight
    return word


def parse_format_word(word: int) -> tuple[int, str, int] | None:
    """Returns (version, ecc, mask) or None if parity/fields invalid.
    Parity failure and field failure are distinguished by check_format_parity()."""
    if bin(word).count("1") % 2 != 0:
        return None
    version = (word >> 5) & 0b111
    ecc_bits = (word >> 3) & 0b11
    mask = (word >> 1) & 0b11
    if version not in VERSIONS or ecc_bits == 0b11:
        return None
    return version, ECC_FROM_BITS[ecc_bits], mask


def format_parity_ok(word: int) -> bool:
    return bin(word).count("1") % 2 == 0


def format_fields_valid(word: int) -> bool:
    version = (word >> 5) & 0b111
    ecc_bits = (word >> 3) & 0b11
    return version in VERSIONS and ecc_bits != 0b11


# ---------------------------------------------------------------------------
# Painting function patterns (SPEC 4)
# ---------------------------------------------------------------------------

def _paint_finder(m: np.ndarray, x0: int, y0: int) -> None:
    for j in range(7):
        for i in range(7):
            ring = i in (0, 6) or j in (0, 6)
            core = 2 <= i <= 4 and 2 <= j <= 4
            m[y0 + j, x0 + i] = BLACK if (ring or core) else WHITE


def paint_function_patterns(version: int, format_word: int) -> np.ndarray:
    """Return an SxS palette-index matrix with all function patterns painted.
    Data modules are initialized to WHITE (they are always overwritten by placement)."""
    s = side(version)
    m = np.full((s, s), WHITE, dtype=np.int8)

    _paint_finder(m, 0, 0)
    _paint_finder(m, s - 7, 0)
    _paint_finder(m, 0, s - 7)
    # Separators are white — already the fill value, but paint explicitly for clarity.
    for y in range(s):
        for x in range(s):
            if in_separator(x, y, s):
                m[y, x] = WHITE

    # Timing lines: module at index 8 black, strictly alternating -> black iff index even.
    for x in range(8, s - 8):
        m[6, x] = BLACK if x % 2 == 0 else WHITE
    for y in range(8, s - 8):
        m[y, 6] = BLACK if y % 2 == 0 else WHITE

    # Format strip: three copies, b7 first, black = 1.
    for copy in format_copy_coords(s):
        for bit_pos, (x, y) in enumerate(copy):
            bit = (format_word >> (7 - bit_pos)) & 1
            m[y, x] = BLACK if bit else WHITE

    # Calibration patch: black ring, white ring, 8 color cells in index order.
    for x in range(s - 8, s):
        m[s - 6, x] = BLACK
        m[s - 1, x] = BLACK
    for y in range(s - 6, s):
        m[y, s - 8] = BLACK
        m[y, s - 1] = BLACK
    for x in range(s - 7, s - 1):
        m[s - 5, x] = WHITE
        m[s - 2, x] = WHITE
    for y in range(s - 5, s - 1):
        m[y, s - 7] = WHITE
        m[y, s - 2] = WHITE
    for i in range(4):
        m[s - 4, s - 6 + i] = i          # top row: 0 1 2 3
        m[s - 3, s - 6 + i] = 4 + i      # bottom row: 4 5 6 7
    return m


def calibration_cell_coords(s: int) -> list[tuple[int, int]]:
    """The 8 color cells in palette-index order (canonical frame)."""
    return [(s - 6 + i, s - 4) for i in range(4)] + [(s - 6 + i, s - 3) for i in range(4)]


# ---------------------------------------------------------------------------
# Mask scoring (SPEC 5.3)
# ---------------------------------------------------------------------------

# SPEC 5.3 scoring constants (mirrored in spec/constants.json).
RUN_MIN = 3            # a run this long is already a flat in an 8-colour palette
BLOCK_WEIGHT = 3       # per uniform 2x2 data block (QR's N2 weight)
SKEW_TOLERANCE_DIV = 8  # channel skew is free up to D // 8


def score_symbol(m: np.ndarray, version: int) -> int:
    """SPEC 5.3 mask score, computed over DATA MODULES ONLY.

    penalty1  1-D flats      sum(L - 2) over maximal same-colour runs L >= RUN_MIN
    penalty2  2-D flats      BLOCK_WEIGHT per uniform 2x2 block of data modules
    penalty3  channel skew   sum over R,G,B of max(0, |2*high - D| - D // 8)

    Scoring the *whole* symbol (v0.2) was the A11 defect: the function patterns are
    byte-identical across all four candidates, so they contributed a constant floor
    — 8 from the calibration ring's edge, 3 from the finder cores — that swamped the
    data-region signal. All four candidates tied at 11-12 and the tie-break handed
    every symbol to mask 0, which masks nothing. Only data modules are scored here.

    Thresholds are adapted to an 8-colour palette rather than inherited from QR's
    2-colour one: a run of 5 (QR's N1) occurs about 0.3 times per symbol at 8
    colours and would leave penalty1 almost always zero, and QR's 2x2 block rule
    was mis-transcribed as 3x3 in v0.2, which at 8 colours fires roughly once in
    25,000 symbols. RUN_MIN = 3 and a 2x2 block restore useful signal.

    Integer arithmetic only, so Python/Kotlin/any future port agree exactly
    (the 9.1 float-determinism rules do not apply — nothing here is a float).
    """
    s = side(version)
    data = ~function_region(version)

    # penalty1 — every row and every column; a function module terminates a run.
    penalty1 = 0
    for line_arr, data_arr in ((m, data), (m.T, data.T)):
        for line, dline in zip(line_arr, data_arr):
            run, prev = 0, -1
            for i in range(s):
                if not dline[i]:
                    if run >= RUN_MIN:
                        penalty1 += run - 2
                    run, prev = 0, -1
                elif line[i] == prev:
                    run += 1
                else:
                    if run >= RUN_MIN:
                        penalty1 += run - 2
                    run, prev = 1, int(line[i])
            if run >= RUN_MIN:
                penalty1 += run - 2

    # penalty2 — 2x2 blocks lying entirely in the data region and entirely one colour.
    penalty2 = 0
    for y in range(s - 1):
        for x in range(s - 1):
            if not (data[y, x] and data[y, x + 1] and data[y + 1, x] and data[y + 1, x + 1]):
                continue
            c = m[y, x]
            if m[y, x + 1] == c and m[y + 1, x] == c and m[y + 1, x + 1] == c:
                penalty2 += BLOCK_WEIGHT

    # penalty3 — per-channel balance, which is what the stage-8 2-means fallback
    # actually leans on. Silent inside the tolerance; bites only on real skew.
    values = m[data]
    d = int(values.size)
    tol = d // SKEW_TOLERANCE_DIV
    penalty3 = 0
    for bit in (2, 1, 0):  # R, G, B
        high = int(((values >> bit) & 1).sum())
        penalty3 += max(0, abs(2 * high - d) - tol)

    return penalty1 + penalty2 + penalty3
