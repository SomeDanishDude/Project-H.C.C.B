"""SPEC 2 — module palette: the 8 corners of the RGB cube.

Index bits are (R G B), R most significant, B least significant.
"""

PALETTE_HEX = [
    "#000000",  # 0 black
    "#0000FF",  # 1 blue
    "#00FF00",  # 2 green
    "#00FFFF",  # 3 cyan
    "#FF0000",  # 4 red
    "#FF00FF",  # 5 magenta
    "#FFFF00",  # 6 yellow
    "#FFFFFF",  # 7 white
]

PALETTE_RGB = [
    (0, 0, 0),
    (0, 0, 255),
    (0, 255, 0),
    (0, 255, 255),
    (255, 0, 0),
    (255, 0, 255),
    (255, 255, 0),
    (255, 255, 255),
]

BLACK = 0
WHITE = 7


def index_to_rgb(index: int) -> tuple[int, int, int]:
    return PALETTE_RGB[index]


def rgb_to_index(r: int, g: int, b: int, threshold: int = 128) -> int:
    """Classify a pixel as three independent binary decisions (SPEC 2)."""
    return ((r >= threshold) << 2) | ((g >= threshold) << 1) | (b >= threshold)


def is_dark(index: int) -> bool:
    """Luminance-domain read of a palette index: black and the single-channel
    primaries count as dark; two-channel secondaries and white count as light.
    Used only when reading B/W function patterns out of a sampled index matrix."""
    return (index & 1) + ((index >> 1) & 1) + ((index >> 2) & 1) <= 1
