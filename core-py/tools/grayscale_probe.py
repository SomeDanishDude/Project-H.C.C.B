"""Feasibility probe: can a B/W-printed PRISM-8 symbol be decoded from the
8 luma levels the palette collapses to?

Simulates: driver luma conversion (Rec.601) -> printer halftone (ordered Bayer
or Floyd-Steinberg error diffusion) -> ink spread -> camera integration
(area downsample) -> perspective photograph. Then measures, per palette index,
the distribution of sampled module values and the worst-case separation.
"""

import sys

import numpy as np
from PIL import Image

sys.path.insert(0, ".")
from prism8 import encode, layout
from prism8.render import matrix_to_rgb
from prism8.photo import _sample_grid, decode_photo
from prism8.photo_battery import Cell, _place
from prism8.homography import solve_dlt, invert_h

BAYER8 = np.array([
    [0, 32, 8, 40, 2, 34, 10, 42],
    [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38],
    [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41],
    [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37],
    [63, 31, 55, 23, 61, 29, 53, 21],
], dtype=np.float64) / 64.0 + 1.0 / 128.0


def luma601(rgb: np.ndarray) -> np.ndarray:
    f = rgb.astype(np.float64)
    return 0.299 * f[:, :, 0] + 0.587 * f[:, :, 1] + 0.114 * f[:, :, 2]


def halftone_bayer(gray01: np.ndarray) -> np.ndarray:
    h, w = gray01.shape
    thresh = np.tile(BAYER8, (h // 8 + 1, w // 8 + 1))[:h, :w]
    return (gray01 > thresh).astype(np.float64)


def halftone_fs(gray01: np.ndarray) -> np.ndarray:
    img = gray01.copy()
    h, w = img.shape
    out = np.zeros_like(img)
    for y in range(h):
        for x in range(w):
            old = img[y, x]
            new = 1.0 if old > 0.5 else 0.0
            out[y, x] = new
            err = old - new
            if x + 1 < w:
                img[y, x + 1] += err * 7 / 16
            if y + 1 < h:
                if x > 0:
                    img[y + 1, x - 1] += err * 3 / 16
                img[y + 1, x] += err * 5 / 16
                if x + 1 < w:
                    img[y + 1, x + 1] += err * 1 / 16
    return out


def simulate_bw_print(matrix: np.ndarray, dither: str, print_scale: int = 16,
                      target_scale: int = 10) -> np.ndarray:
    """Symbol matrix -> B/W-printed-and-photographed grayscale RGB image."""
    rgb = matrix_to_rgb(matrix, scale=print_scale, quiet_zone=4)
    gray = luma601(rgb) / 255.0
    ink = {"bayer": halftone_bayer, "fs": halftone_fs, "none": lambda g: g}[dither](gray)
    paper = np.clip(ink * 255.0, 0, 255)
    im = Image.fromarray(paper.astype(np.uint8), mode="L")
    # Ink spread + camera integration: slight blur, then AREA downsample.
    from PIL import ImageFilter
    im = im.filter(ImageFilter.GaussianBlur(radius=0.6))
    target = paper.shape[0] * target_scale // print_scale
    im = im.resize((target, target), Image.BOX)
    g = np.asarray(im)
    return np.stack([g] * 3, axis=-1)


def probe():
    body = b"grayscale feasibility probe"
    r = encode(body, 0, version=2, ecc="H")
    s = layout.side(2)
    region = layout.function_region(2)

    for dither in ("bayer", "fs"):
        img = simulate_bw_print(r.matrix, dither)
        # Photograph it: mild geometry via the battery placer.
        cell = Cell(2, "H", "gray", dither, angle=10, jit=0.02, noise=3)
        rng = np.random.default_rng(42)
        scene, quad = _place_gray(img, cell, rng)

        # Sample the grid with the TRUE homography (probe geometry, not detection).
        sw = img.shape[0]
        h = solve_dlt([(0, 0), (sw, 0), (0, sw), (sw, sw)],
                      [tuple(p) for p in quad])
        # Module (x,y) center -> symbol-image px (quiet 4, scale 10).
        hm = solve_dlt([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)],
                       [(0, 0), (1, 0), (0, 1), (1, 1)])  # identity placeholder
        import prism8.homography as H
        mod2img = solve_dlt([(0, 0), (s, 0), (0, s), (s, s)],
                            [tuple(H.apply_h_point(h, (4 + mx) * 10, (4 + my) * 10))
                             for (mx, my) in [(0, 0), (s, 0), (0, s), (s, s)]])
        grid = _sample_grid(scene.astype(np.uint8), mod2img, s)
        lum = (grid[:, :, 0] + grid[:, :, 1] + grid[:, :, 2]) / 3.0

        stats = {}
        for idx in range(8):
            vals = [lum[y, x] for y in range(s) for x in range(s)
                    if not region[y, x] and r.matrix[y, x] == idx]
            if vals:
                v = np.array(vals)
                stats[idx] = (float(v.mean()), float(v.std()), len(vals))
        print(f"--- dither={dither}")
        order = sorted(stats, key=lambda i: stats[i][0])
        prev = None
        min_margin = 1e9
        for idx in order:
            mean, std, n = stats[idx]
            gap = mean - prev if prev is not None else 0
            if prev is not None:
                # separation quality: gap vs combined noise
                margin = gap / max(1e-6, 2 * std)
                min_margin = min(min_margin, margin)
            print(f"  idx {idx}: mean {mean:6.1f}  std {std:4.1f}  n={n}  gap {gap:5.1f}")
            prev = mean
        print(f"  order by luma: {order}   worst gap/2std: {min_margin:.2f}")


def _place_gray(img, cell, rng):
    """Place a pre-rendered grayscale symbol image into a scene (mirrors _place)."""
    sw = img.shape[0]
    a = np.deg2rad(cell.angle)
    ca, sa = np.cos(a), np.sin(a)
    half = cell.size_px / 2.0
    base = np.array([[-half, -half], [half, -half], [-half, half], [half, half]])
    rot = np.stack([base[:, 0] * ca - base[:, 1] * sa,
                    base[:, 0] * sa + base[:, 1] * ca], axis=1)
    jit = rng.uniform(-cell.jit, cell.jit, size=(4, 2)) * cell.size_px
    center = 450 + rng.uniform(-40, 40, size=2)
    quad = rot + jit + center
    h = solve_dlt([(0, 0), (sw, 0), (0, sw), (sw, sw)], [tuple(p) for p in quad])
    hinv = invert_h(h)
    coeffs = [hinv[0, 0], hinv[0, 1], hinv[0, 2],
              hinv[1, 0], hinv[1, 1], hinv[1, 2], hinv[2, 0], hinv[2, 1]]
    scene = Image.fromarray(img.astype(np.uint8)).transform(
        (900, 900), Image.PERSPECTIVE, coeffs,
        resample=Image.BILINEAR, fillcolor=(235, 233, 228))
    out = np.asarray(scene).astype(np.float64)
    out = out + rng.normal(0, cell.noise if cell.noise else 2.0, out.shape)
    return np.clip(out, 0, 255), quad


if __name__ == "__main__":
    probe()
