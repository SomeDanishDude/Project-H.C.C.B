"""SPEC 7 step 6 — PNG and SVG emission.

Determinism is defined at the module-matrix level; PNG bytes may differ across
zlib versions. Quiet zone >= 2 modules is mandatory (SPEC 4.5); default is 4.
"""

import numpy as np
from PIL import Image

from .palette import PALETTE_RGB, PALETTE_HEX

MIN_QUIET_ZONE = 2
DEFAULT_QUIET_ZONE = 4
DEFAULT_SCALE = 14  # px per module, within the 12-16 px recommendation


def matrix_to_rgb(matrix: np.ndarray, scale: int = DEFAULT_SCALE,
                  quiet_zone: int = DEFAULT_QUIET_ZONE) -> np.ndarray:
    """Render the module matrix to an RGB uint8 array, quiet zone included."""
    if quiet_zone < MIN_QUIET_ZONE:
        raise ValueError(f"quiet zone must be >= {MIN_QUIET_ZONE} modules")
    if scale < 1:
        raise ValueError("scale must be a positive integer")
    s = matrix.shape[0]
    total = (s + 2 * quiet_zone) * scale
    img = np.full((total, total, 3), 255, dtype=np.uint8)
    lut = np.array(PALETTE_RGB, dtype=np.uint8)
    colors = lut[matrix]  # SxSx3
    tile = np.repeat(np.repeat(colors, scale, axis=0), scale, axis=1)
    off = quiet_zone * scale
    img[off:off + s * scale, off:off + s * scale] = tile
    return img


def to_png(matrix: np.ndarray, path: str, scale: int = DEFAULT_SCALE,
           quiet_zone: int = DEFAULT_QUIET_ZONE) -> None:
    Image.fromarray(matrix_to_rgb(matrix, scale, quiet_zone)).save(path, format="PNG")


# B/W-printer rendering: each palette index printed as an explicit gray level,
# ranked per the decoder's GRAY_LUMA_ORDER (photo.py) so the calibration
# ladder check holds. Levels are spread to survive printer tone crush: the
# darkest non-black rung sits at 24% reflectance — above even a harsh
# gamma-1.4/toe-12% engine's crush point — and the lightest non-white at 77%,
# clear of highlight blowout. Interior gaps ~27/255 stay >> the decoder's
# GRAY_MIN_GAP after camera noise.
GRAY_PRINT_LEVELS = (0, 61, 88, 115, 142, 169, 196, 255)
_GRAY_RANK = {0: 0, 1: 1, 4: 2, 5: 3, 2: 4, 3: 5, 6: 6, 7: 7}  # palette idx -> rank


def matrix_to_gray(matrix: np.ndarray, scale: int = DEFAULT_SCALE,
                   quiet_zone: int = DEFAULT_QUIET_ZONE) -> np.ndarray:
    """Render for B/W printers: explicit tone-safe grays instead of trusting
    the printer driver's luma conversion of saturated colors."""
    if quiet_zone < MIN_QUIET_ZONE:
        raise ValueError(f"quiet zone must be >= {MIN_QUIET_ZONE} modules")
    lut = np.array([GRAY_PRINT_LEVELS[_GRAY_RANK[i]] for i in range(8)], dtype=np.uint8)
    s = matrix.shape[0]
    total = (s + 2 * quiet_zone) * scale
    img = np.full((total, total, 3), 255, dtype=np.uint8)
    gray = lut[matrix]
    tile = np.repeat(np.repeat(gray, scale, axis=0), scale, axis=1)
    off = quiet_zone * scale
    for ch in range(3):
        img[off:off + s * scale, off:off + s * scale, ch] = tile
    return img


def to_gray_png(matrix: np.ndarray, path: str, scale: int = DEFAULT_SCALE,
                quiet_zone: int = DEFAULT_QUIET_ZONE) -> None:
    Image.fromarray(matrix_to_gray(matrix, scale, quiet_zone)).save(path, format="PNG")


def to_svg(matrix: np.ndarray, path: str, module: int = 10,
           quiet_zone: int = DEFAULT_QUIET_ZONE) -> None:
    """Crisp vector output for printing: one rect per non-white module run."""
    if quiet_zone < MIN_QUIET_ZONE:
        raise ValueError(f"quiet zone must be >= {MIN_QUIET_ZONE} modules")
    s = matrix.shape[0]
    total = (s + 2 * quiet_zone) * module
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'shape-rendering="crispEdges">',
        f'<rect width="{total}" height="{total}" fill="#FFFFFF"/>',
    ]
    for y in range(s):
        x = 0
        while x < s:
            idx = int(matrix[y, x])
            if idx == 7:  # white — background already covers it
                x += 1
                continue
            x_end = x
            while x_end + 1 < s and int(matrix[y, x_end + 1]) == idx:
                x_end += 1
            run = x_end - x + 1
            parts.append(
                f'<rect x="{(quiet_zone + x) * module}" y="{(quiet_zone + y) * module}" '
                f'width="{run * module}" height="{module}" fill="{PALETTE_HEX[idx]}"/>'
            )
            x = x_end + 1
    parts.append("</svg>")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(parts) + "\n")
