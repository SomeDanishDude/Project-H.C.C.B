"""M3 screenshot battery (SPEC / project description 10.2, screenshot slice).

Programmatic augmentations of clean renders: non-integer rescaling under four
resampling filters, mild photometric shifts, off-white page background, minimum
quiet zone. Every cell is fully deterministic (no RNG anywhere), so the gate
is reproducible by construction. Wrong decodes (ok=True with the wrong bytes)
are tracked as a separate metric required to be zero.
"""

from dataclasses import dataclass, asdict

import numpy as np
from PIL import Image, ImageFilter

from .layout import VERSIONS
from .decode import decode_image
from .encode import encode
from .payload import TYPE_TEXT
from .render import matrix_to_rgb

BASE_SCALE = 12
FACTORS = (0.25, 0.3, 0.45, 0.6, 0.85, 1.0, 1.3, 2.1)
METHODS = {
    "nearest": Image.NEAREST,
    "bilinear": Image.BILINEAR,
    "bicubic": Image.BICUBIC,
    "lanczos": Image.LANCZOS,
}
# Cycled deterministically across cells; 'crop2' uses the 2-module minimum quiet zone.
PHOTOMETRIC = ("none", "bright-", "bright+", "contrast-", "gamma", "offwhite", "crop2", "blur")
ECC_FOR_BASE = {1: "M", 2: "H", 3: "M", 4: "L"}


@dataclass
class Cell:
    version: int
    ecc: str
    factor: float
    method: str
    photo: str


@dataclass
class CellResult:
    version: int
    ecc: str
    factor: float
    method: str
    photo: str
    pitch: float          # px per module after rescale
    ok: bool
    wrong: bool           # decoded fine but produced the wrong bytes — must never happen
    reason: str | None
    flags: list[str]


def default_cells() -> list[Cell]:
    """The gating battery: every version, all factors x methods, photometric
    variants cycled, plus one combined-distortion cell per version (10.2 requires
    combined cells — per-axis-only passes CI while failing the kitchen table)."""
    cells = []
    i = 0
    for v in VERSIONS:
        for factor in FACTORS:
            for method in METHODS:
                cells.append(Cell(v, ECC_FOR_BASE[v], factor, method,
                                  PHOTOMETRIC[i % len(PHOTOMETRIC)]))
                i += 1
    for v in VERSIONS:
        cells.append(Cell(v, ECC_FOR_BASE[v], 0.45, "bicubic", "combined"))
    return cells


def _apply_photometric(img: np.ndarray, photo: str) -> np.ndarray:
    f = img.astype(np.float64)
    if photo in ("bright-", "combined"):
        f = f * 0.88
    if photo == "bright+":
        f = f * 1.12
    if photo == "contrast-":
        f = (f - 128.0) * 0.85 + 128.0
    if photo in ("gamma", "combined"):
        f = (np.clip(f, 0, 255) / 255.0) ** 1.08 * 255.0
    return np.clip(f, 0, 255).astype(np.uint8)


def _pad_background(img: np.ndarray, value: int, margin: int) -> np.ndarray:
    h, w = img.shape[:2]
    out = np.full((h + 2 * margin, w + 2 * margin, 3), value, dtype=np.uint8)
    out[margin:margin + h, margin:margin + w] = img
    return out


def render_cell(matrix: np.ndarray, cell: Cell) -> tuple[np.ndarray, float]:
    """Clean render -> rescale -> photometric -> background. Returns (image, pitch)."""
    quiet = 2 if cell.photo == "crop2" else 4
    base = matrix_to_rgb(matrix, scale=BASE_SCALE, quiet_zone=quiet)
    size = max(16, round(base.shape[0] * cell.factor))
    resized = np.asarray(
        Image.fromarray(base).resize((size, size), resample=METHODS[cell.method])
    )
    if cell.photo in ("blur", "combined"):
        resized = np.asarray(
            Image.fromarray(resized).filter(ImageFilter.GaussianBlur(radius=0.8))
        )
    out = _apply_photometric(resized, cell.photo)
    if cell.photo in ("offwhite", "combined"):
        out = _pad_background(out, 242, margin=max(8, size // 12))
    s = matrix.shape[0]
    pitch = size / (s + 2 * quiet)
    return out, pitch


def run(cells: list[Cell] | None = None) -> list[CellResult]:
    cells = cells if cells is not None else default_cells()
    encoded: dict[tuple[int, str], tuple[np.ndarray, bytes]] = {}
    results = []
    for cell in cells:
        key = (cell.version, cell.ecc)
        if key not in encoded:
            body = f"Screenshot battery V{cell.version}@{cell.ecc} — the decoder is the project.".encode()
            encoded[key] = (encode(body, TYPE_TEXT, version=cell.version, ecc=cell.ecc).matrix, body)
        matrix, body = encoded[key]
        img, pitch = render_cell(matrix, cell)
        d = decode_image(img)
        results.append(CellResult(
            version=cell.version, ecc=cell.ecc, factor=cell.factor,
            method=cell.method, photo=cell.photo, pitch=round(pitch, 2),
            ok=bool(d.ok and d.body == body),
            wrong=bool(d.ok and d.body != body),
            reason=d.reason, flags=list(d.flags),
        ))
    return results


def summarize(results: list[CellResult]) -> dict:
    """Success matrix per distortion axis, so regressions have coordinates (10.2)."""
    def axis(key):
        table = {}
        for r in results:
            k = str(getattr(r, key))
            passed, total = table.get(k, (0, 0))
            table[k] = (passed + (1 if r.ok else 0), total + 1)
        return {k: f"{p}/{t}" for k, (p, t) in sorted(table.items())}

    passed = sum(1 for r in results if r.ok)
    return {
        "cells": len(results),
        "passed": passed,
        "rate": round(passed / len(results), 4),
        "wrong_decodes": sum(1 for r in results if r.wrong),
        "by_factor": axis("factor"),
        "by_method": axis("method"),
        "by_photo": axis("photo"),
        "by_version": axis("version"),
        "failures": [asdict(r) for r in results if not r.ok],
    }
