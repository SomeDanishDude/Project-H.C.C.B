"""M4 synthetic distortion battery (project description 10.2).

Programmatic augmentations of clean renders: perspective placement on a paper
background plus photometric abuse — blur, sensor noise, JPEG, brightness and
contrast shifts, white-balance casts, PWM banding, clipped highlights, blue
attenuation (Night Shift), and an illumination gradient. Cells are seeded
deterministically (zlib.crc32 of the cell key — never Python's randomized
hash), the grid includes combined-distortion cells, and wrong decodes are a
separate metric required to be zero.
"""

import io
import zlib
from dataclasses import dataclass, asdict

import numpy as np
from PIL import Image

from .encode import encode
from .homography import solve_dlt, invert_h
from .payload import TYPE_TEXT
from .photo import decode_photo
from .render import matrix_to_rgb

CANVAS = 900
BG = (235, 233, 228)
ECC_FOR_BASE = {1: "M", 2: "H", 3: "M", 4: "L"}

# Standard geometry for the photometric axes: a mildly angled shot.
STD_ANGLE = 15.0
STD_JIT = 0.03
STD_SIZE = 520


@dataclass
class Cell:
    version: int
    ecc: str
    axis: str          # which distortion axis this cell probes
    level: str         # human-readable level within the axis
    angle: float = STD_ANGLE
    jit: float = STD_JIT
    size_px: float = STD_SIZE
    blur: float = 0.0
    noise: float = 0.0
    jpeg_q: int = 0    # 0 = no JPEG round-trip
    brightness: float = 1.0
    contrast: float = 1.0
    cast: str = "none"     # none | tungsten | cool
    banding: bool = False
    clip_gain: float = 1.0
    blue_atten: float = 1.0
    gradient: float = 0.0  # +/- fraction across the frame
    grayprint: str = "none"  # none | bayer | fs — B/W printer simulation
    graytone: str = "none"   # none | mild | medium | harsh — printer tone crush
    grayrender: bool = False  # print the tone-safe gray render, not driver luma
    keystone: float = 1.0  # <1 compresses one edge (directed foreshortening)
    keystone_side: str = "top"   # top | bottom (bottom = calibration-ring side)
    moire: float = 0.0     # 2D sinusoidal screen amplitude, ~3.7px period
    reflection: bool = False     # scanning phone's silhouette on the display
    glare: str = "none"    # none | center | patch (saturated feathered disc)
    bg: int = 0            # 0 = paper (235,233,228); else flat gray background
    # 'ok' cells gate the >=95% pass rate. 'robust' cells are beyond-envelope:
    # they must never wrong-decode or crash, but a structured failure is fine.
    expect: str = "ok"

    def key(self) -> str:
        return f"v{self.version}|{self.axis}|{self.level}"

    def seed(self) -> int:
        return zlib.crc32(self.key().encode())


@dataclass
class CellResult:
    key: str
    axis: str
    level: str
    version: int
    ok: bool
    wrong: bool
    reason: str | None
    stage: str | None
    flags: list[str]
    expect: str = "ok"


_BAYER8 = (np.array([
    [0, 32, 8, 40, 2, 34, 10, 42],
    [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38],
    [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41],
    [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37],
    [63, 31, 55, 23, 61, 29, 53, 21],
], dtype=np.float64) / 64.0 + 1.0 / 128.0)


# Printer tone reproduction (reflectance domain): net gamma after driver
# compensation, plus toe crush (darks -> solid toner) and shoulder blowout
# (lights -> bare paper). 'medium' is a typical office laser; 'harsh' is the
# pessimistic old-printer case.
_TONE_CURVES = {"mild": (1.1, 0.04, 0.96), "medium": (1.25, 0.08, 0.93),
                "harsh": (1.4, 0.12, 0.88)}


def _apply_tone(gray01: np.ndarray, tone: str) -> np.ndarray:
    if tone == "none":
        return gray01
    gamma, toe, shoulder = _TONE_CURVES[tone]
    out = np.power(np.clip(gray01, 0.0, 1.0), gamma)
    out = np.where(out < toe, 0.0, out)
    out = np.where(out > shoulder, 1.0, out)
    return out


def simulate_bw_print(matrix: np.ndarray, dither: str, tone: str = "none",
                      grayrender: bool = False) -> np.ndarray:
    """B/W printer chain: (driver Rec.601 luma | our tone-safe gray render)
    -> printer tone curve -> halftone at 16 px/module -> ink spread -> camera
    integration down to the battery's 10 px/module."""
    from PIL import ImageFilter
    if grayrender:
        from .render import matrix_to_gray
        rgb = matrix_to_gray(matrix, scale=16, quiet_zone=4).astype(np.float64)
    else:
        rgb = matrix_to_rgb(matrix, scale=16, quiet_zone=4).astype(np.float64)
    gray01 = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]) / 255.0
    gray01 = _apply_tone(gray01, tone)
    if dither == "bayer":
        h, w = gray01.shape
        thresh = np.tile(_BAYER8, (h // 8 + 1, w // 8 + 1))[:h, :w]
        ink = (gray01 > thresh).astype(np.float64)
    elif dither == "fs":
        img = gray01.copy()
        h, w = img.shape
        ink = np.zeros_like(img)
        for y in range(h):
            for x in range(w):
                old = img[y, x]
                new = 1.0 if old > 0.5 else 0.0
                ink[y, x] = new
                err = old - new
                if x + 1 < w:
                    img[y, x + 1] += err * 7 / 16
                if y + 1 < h:
                    if x > 0:
                        img[y + 1, x - 1] += err * 3 / 16
                    img[y + 1, x] += err * 5 / 16
                    if x + 1 < w:
                        img[y + 1, x + 1] += err * 1 / 16
    else:
        ink = gray01
    im = Image.fromarray(np.clip(ink * 255.0, 0, 255).astype(np.uint8), mode="L")
    im = im.filter(ImageFilter.GaussianBlur(radius=0.6))
    target = im.size[0] * 10 // 16
    im = im.resize((target, target), Image.BOX)
    g = np.asarray(im)
    return np.stack([g] * 3, axis=-1)


def _place(matrix: np.ndarray, cell: Cell, rng: np.random.Generator
           ) -> tuple[np.ndarray, np.ndarray]:
    """Returns (float image, scene quad TL/TR/BL/BR) — the quad feeds the
    occlusion overlays (glare, reflection) with symbol-relative positions."""
    sym = (simulate_bw_print(matrix, cell.grayprint, cell.graytone, cell.grayrender)
           if cell.grayprint != "none"
           else matrix_to_rgb(matrix, scale=10, quiet_zone=4))
    sw = sym.shape[0]
    a = np.deg2rad(cell.angle)
    ca, sa = np.cos(a), np.sin(a)
    half = cell.size_px / 2.0
    base = np.array([[-half, -half], [half, -half], [-half, half], [half, half]])
    if cell.keystone < 1.0:
        row = 0 if cell.keystone_side == "top" else 1
        base[base[:, 1] == (-half if row == 0 else half), 0] *= cell.keystone
    rot = np.stack([base[:, 0] * ca - base[:, 1] * sa,
                    base[:, 0] * sa + base[:, 1] * ca], axis=1)
    jit = rng.uniform(-cell.jit, cell.jit, size=(4, 2)) * cell.size_px
    center = CANVAS / 2 + rng.uniform(-40, 40, size=2)
    quad = rot + jit + center
    h = solve_dlt([(0, 0), (sw, 0), (0, sw), (sw, sw)], [tuple(p) for p in quad])
    hinv = invert_h(h)
    coeffs = [hinv[0, 0], hinv[0, 1], hinv[0, 2],
              hinv[1, 0], hinv[1, 1], hinv[1, 2], hinv[2, 0], hinv[2, 1]]
    fill = (cell.bg, cell.bg, cell.bg) if cell.bg else BG
    scene = Image.fromarray(sym).transform(
        (CANVAS, CANVAS), Image.PERSPECTIVE, coeffs,
        resample=Image.BILINEAR, fillcolor=fill)
    img = np.asarray(scene).astype(np.float64)
    # Paper texture: mild per-pixel noise on the background look.
    img = img + rng.normal(0.0, 1.5, size=img.shape)
    return img, quad


def _photometrics(img: np.ndarray, cell: Cell, rng: np.random.Generator,
                  quad: np.ndarray) -> np.ndarray:
    q_center = (quad[0] + quad[1] + quad[2] + quad[3]) / 4.0
    if cell.reflection:
        # The scanning phone's own silhouette on the displaying screen —
        # present in essentially every screen-to-screen attempt (doc 10.3).
        rw = 0.30 * cell.size_px
        rh = 0.45 * cell.size_px
        off = rng.uniform(-0.15, 0.15, size=2) * cell.size_px
        cx, cy = q_center + off
        ys, xs = np.mgrid[0:img.shape[0], 0:img.shape[1]]
        inside = ((np.abs(xs - cx) < rw / 2) & (np.abs(ys - cy) < rh / 2))
        img = np.where(inside[..., None], img * 0.65, img)
    if cell.glare != "none":
        # Saturated feathered disc: at the symbol center (interleaving must
        # spread the damage) or on the calibration patch (the stage-8 fallback
        # must rescue it).
        target = q_center if cell.glare == "center" else (q_center + quad[3]) / 2.0
        sigma = 0.09 * cell.size_px
        ys, xs = np.mgrid[0:img.shape[0], 0:img.shape[1]]
        blob = 170.0 * np.exp(-((xs - target[0]) ** 2 + (ys - target[1]) ** 2)
                              / (2.0 * sigma * sigma))
        img = img + blob[..., None]
    if cell.moire > 0:
        ys, xs = np.mgrid[0:img.shape[0], 0:img.shape[1]]
        screen = (1.0 + cell.moire * np.sin(xs / 3.7 * 2 * np.pi)
                  * np.sin(ys / 3.7 * 2 * np.pi))
        img = img * screen[..., None]
    if cell.blur > 0:
        from PIL import ImageFilter
        img = np.asarray(Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
                         .filter(ImageFilter.GaussianBlur(radius=cell.blur))).astype(np.float64)
    if cell.gradient != 0.0:
        ramp = 1.0 + cell.gradient * (np.linspace(-1, 1, img.shape[1]))[None, :, None]
        img = img * ramp
    if cell.cast == "tungsten":
        img = img * np.array([1.12, 1.0, 0.82])
    elif cell.cast == "cool":
        img = img * np.array([0.88, 1.0, 1.12])
    if cell.blue_atten != 1.0:
        img = img * np.array([1.0, 1.0, cell.blue_atten])
    img = img * cell.brightness
    img = (img - 128.0) * cell.contrast + 128.0
    if cell.clip_gain != 1.0:
        img = img * cell.clip_gain
    if cell.banding:
        rows = np.arange(img.shape[0])
        band = 1.0 + 0.12 * np.sin(rows / 47.0 * 2 * np.pi)[:, None, None]
        img = img * band
    if cell.noise > 0:
        img = img + rng.normal(0.0, cell.noise, size=img.shape)
    out = np.clip(img, 0, 255).astype(np.uint8)
    if cell.jpeg_q > 0:
        buf = io.BytesIO()
        Image.fromarray(out).save(buf, format="JPEG", quality=cell.jpeg_q)
        buf.seek(0)
        out = np.asarray(Image.open(buf).convert("RGB"))
    return out


def render_cell(matrix: np.ndarray, cell: Cell) -> np.ndarray:
    rng = np.random.default_rng(cell.seed())
    img, quad = _place(matrix, cell, rng)
    return _photometrics(img, cell, rng, quad)


def default_cells() -> list[Cell]:
    cells: list[Cell] = []
    for v in (1, 2, 3, 4):
        e = ECC_FOR_BASE[v]
        # Geometry grid: rotation x perspective (the M4 headline axes).
        for angle in (0.0, 10.0, 20.0, 35.0):
            for jit in (0.0, 0.03, 0.06):
                cells.append(Cell(v, e, "geometry", f"rot{int(angle)}-jit{jit}",
                                  angle=angle, jit=jit))
        # One-factor photometric axes at the standard mild geometry.
        cells.append(Cell(v, e, "blur", "0.8", blur=0.8))
        cells.append(Cell(v, e, "blur", "1.5", blur=1.5))
        cells.append(Cell(v, e, "noise", "4", noise=4))
        cells.append(Cell(v, e, "noise", "8", noise=8))
        cells.append(Cell(v, e, "jpeg", "q85", jpeg_q=85))
        cells.append(Cell(v, e, "jpeg", "q70", jpeg_q=70))
        cells.append(Cell(v, e, "brightness", "0.85", brightness=0.85))
        cells.append(Cell(v, e, "brightness", "1.15", brightness=1.15))
        cells.append(Cell(v, e, "contrast", "0.85", contrast=0.85))
        cells.append(Cell(v, e, "cast", "tungsten", cast="tungsten"))
        cells.append(Cell(v, e, "cast", "cool", cast="cool"))
        cells.append(Cell(v, e, "banding", "12%", banding=True))
        cells.append(Cell(v, e, "clip", "1.25x", clip_gain=1.25))
        cells.append(Cell(v, e, "blue-atten", "0.6", blue_atten=0.6))
        cells.append(Cell(v, e, "gradient", "20%", gradient=0.20))
        # Size extremes.
        cells.append(Cell(v, e, "size", "small", size_px=300))
        cells.append(Cell(v, e, "size", "large", size_px=680))
        # Combined distortion — the kitchen table (10.2 requires these).
        cells.append(Cell(v, e, "combined", "a", angle=25, jit=0.05, blur=1.0,
                          cast="tungsten", noise=4))
        cells.append(Cell(v, e, "combined", "b", angle=35, jit=0.04, blur=0.8,
                          brightness=0.9, gradient=0.15, noise=4))
        # Full rotations — orientation recovery must stay gated.
        for ang in (45.0, 90.0, 180.0, 270.0):
            cells.append(Cell(v, e, "rotation", f"{int(ang)}", angle=ang, jit=0.02))
        # Directed keystone (vanishing-point foreshortening — what real angled
        # photos actually look like; random jit almost never produces it).
        cells.append(Cell(v, e, "keystone", "top-0.85", keystone=0.85))
        cells.append(Cell(v, e, "keystone", "top-0.75", keystone=0.75))
        cells.append(Cell(v, e, "keystone", "bottom-0.85", keystone=0.85,
                          keystone_side="bottom"))
        cells.append(Cell(v, e, "keystone", "bottom-0.70", keystone=0.70,
                          keystone_side="bottom", expect="robust"))
        # Screen-photo-of-screen realities (doc 10.3 + risk table).
        cells.append(Cell(v, e, "moire", "0.10", moire=0.10))
        cells.append(Cell(v, e, "moire", "0.30", moire=0.30))
        cells.append(Cell(v, e, "reflection", "phone", reflection=True))
        # Localized glare (risk table: interleaving + stage-8 fallback).
        cells.append(Cell(v, e, "glare", "center", glare="center"))
        cells.append(Cell(v, e, "glare", "patch", glare="patch"))
        # Low light: refuse-or-decode, never guess (risk table).
        cells.append(Cell(v, e, "lowlight", "b0.4-n15", brightness=0.4, noise=15,
                          blue_atten=0.75, expect="robust"))
        # Non-paper backgrounds (the binarizer's global-mid cap is the limit).
        cells.append(Cell(v, e, "darkbg", "150", bg=150))
        cells.append(Cell(v, e, "darkbg", "80", bg=80, expect="robust"))
        # B/W printer simulation — the grayscale nearest-prototype mode.
        cells.append(Cell(v, e, "grayprint", "bayer", grayprint="bayer"))
        cells.append(Cell(v, e, "grayprint", "fs", grayprint="fs"))
        cells.append(Cell(v, e, "grayprint", "tungsten", grayprint="bayer",
                          cast="tungsten"))  # B/W print under warm light — the field case
        cells.append(Cell(v, e, "grayprint", "cool", grayprint="fs", cast="cool"))
        cells.append(Cell(v, e, "grayprint", "jpeg", grayprint="bayer", jpeg_q=70))
        cells.append(Cell(v, e, "grayprint", "bayer-hard", grayprint="bayer",
                          angle=25, jit=0.04, noise=5, blur=0.8, expect="robust"))
        # The tone-safe gray RENDER (what the print sheet actually ships) must
        # survive real printer tone curves; the color render provably does not
        # (medium tone reproduced the first field failure). Print uses ECC H —
        # that is what the spec prescribes for paper (5.2) and what the sheet,
        # CLI --gray guidance, and the app's B/W mode emit.
        cells.append(Cell(v, "H", "grayrender", "medium", grayprint="bayer",
                          graytone="medium", grayrender=True))
        cells.append(Cell(v, "H", "grayrender", "harsh", grayprint="fs",
                          graytone="harsh", grayrender=True))
        # Harsh engine AND a color cast together is the beyond-envelope corner
        # (8/8 fresh seeds decode, but single unlucky draws can exceed parity).
        cells.append(Cell(v, "H", "grayrender", "harsh-cast", grayprint="bayer",
                          graytone="harsh", grayrender=True, cast="tungsten",
                          expect="robust"))
    return cells


def run(cells: list[Cell] | None = None) -> list[CellResult]:
    cells = cells if cells is not None else default_cells()
    encoded: dict[tuple[int, str], tuple[np.ndarray, bytes]] = {}
    results = []
    for cell in cells:
        k = (cell.version, cell.ecc)
        if k not in encoded:
            body = (f"Photo battery V{cell.version}@{cell.ecc} — "
                    f"the decoder is the project.").encode()
            encoded[k] = (encode(body, TYPE_TEXT, version=cell.version,
                                 ecc=cell.ecc).matrix, body)
        matrix, body = encoded[k]
        img = render_cell(matrix, cell)
        d, trace = decode_photo(img)
        results.append(CellResult(
            key=cell.key(), axis=cell.axis, level=cell.level, version=cell.version,
            ok=bool(d.ok and d.body == body),
            wrong=bool(d.ok and d.body != body),
            reason=d.reason, stage=trace.fail_stage, flags=list(d.flags),
            expect=cell.expect,
        ))
    return results


def summarize(results: list[CellResult]) -> dict:
    def axis_table(key):
        table = {}
        for r in results:
            kk = str(getattr(r, key))
            passed, total = table.get(kk, (0, 0))
            table[kk] = (passed + (1 if r.ok else 0), total + 1)
        return {k: f"{p}/{t}" for k, (p, t) in sorted(table.items())}

    gating = [r for r in results if r.expect == "ok"]
    robust = [r for r in results if r.expect == "robust"]
    passed = sum(1 for r in gating if r.ok)
    return {
        "cells": len(results),
        "gating_cells": len(gating),
        "passed": passed,
        "rate": round(passed / len(gating), 4),
        # Beyond-envelope cells: decode or refuse cleanly — either is fine,
        # a wrong decode never is (counted in wrong_decodes below).
        "robust_cells": len(robust),
        "robust_decoded": sum(1 for r in robust if r.ok),
        "wrong_decodes": sum(1 for r in results if r.wrong),
        "by_axis": axis_table("axis"),
        "by_version": axis_table("version"),
        "failures": [asdict(r) for r in results if not r.ok and r.expect == "ok"],
    }
