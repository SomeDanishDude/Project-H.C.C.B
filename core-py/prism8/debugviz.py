"""SPEC section 8 — the debug & AR suite. A failure we can't see is a failure
we can't fix; these views exist primarily so M4 is survivable.

Renders the seven views from a PhotoTrace as plain RGB arrays (PIL for
drawing — cv2 stays confined to capture/imshow in tools/live_debug.py).
"""

import numpy as np
from PIL import Image, ImageDraw

from . import layout
from .homography import apply_h
from .palette import PALETTE_RGB
from .photo import PhotoTrace
from .decode import DecodeResult

CORNER_COLORS = {  # color-coded corner roles (view 3)
    "TL": (255, 80, 80),
    "TR": (80, 220, 80),
    "BL": (100, 140, 255),
    "BR": (255, 210, 60),
}


def _to_pil(img: np.ndarray) -> Image.Image:
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def flattened_view(trace: PhotoTrace, px_per_module: int = 8) -> np.ndarray | None:
    """View 1 — the perspective-corrected, squared-up symbol. The single most
    useful window in the project."""
    if trace.h is None or trace.s is None or trace.img is None:
        return None
    s = trace.s
    size = s * px_per_module
    ys, xs = np.mgrid[0:size, 0:size]
    mx = (xs.astype(np.float64) + 0.5) / px_per_module
    my = (ys.astype(np.float64) + 0.5) / px_per_module
    px, py = apply_h(trace.h, mx.ravel(), my.ravel())
    ix = np.clip(np.rint(px).astype(np.int64), 0, trace.img.shape[1] - 1)
    iy = np.clip(np.rint(py).astype(np.int64), 0, trace.img.shape[0] - 1)
    return trace.img[iy, ix].reshape(size, size, 3)


def sampling_dots_view(trace: PhotoTrace) -> np.ndarray | None:
    """View 2 — exact pixels each module was read from, on the camera frame.
    Grid drift becomes visible instead of mysterious."""
    if trace.h is None or trace.s is None or trace.img is None:
        return None
    im = _to_pil(trace.img).copy()
    draw = ImageDraw.Draw(im)
    s = trace.s
    ys, xs = np.mgrid[0:s, 0:s]
    px, py = apply_h(trace.h, (xs + 0.5).ravel().astype(np.float64),
                     (ys + 0.5).ravel().astype(np.float64))
    for x, y in zip(px, py):
        draw.point((x, y), fill=(0, 255, 120))
    return np.asarray(im)


def corners_view(trace: PhotoTrace) -> np.ndarray | None:
    """View 3 — corner roles, color-coded. Orientation bugs become obvious."""
    if trace.img is None:
        return None
    im = _to_pil(trace.img).copy()
    draw = ImageDraw.Draw(im)
    for cl in trace.clusters:
        r = cl.module * 3.5
        draw.ellipse([cl.x - r, cl.y - r, cl.x + r, cl.y + r],
                     outline=(160, 160, 160), width=1)
    if trace.triad is not None:
        marks = {"TL": trace.triad.tl, "TR": trace.triad.tr, "BL": trace.triad.bl}
        if trace.br_corner is not None:
            marks["BR"] = trace.br_corner
        r = max(6.0, trace.triad.module * 2)
        for name, (x, y) in marks.items():
            c = CORNER_COLORS[name]
            draw.ellipse([x - r, y - r, x + r, y + r], outline=c, width=3)
            draw.text((x + r + 2, y - r), name, fill=c)
    return np.asarray(im)


def side_by_side_view(trace: PhotoTrace, px_per_module: int = 8) -> np.ndarray | None:
    """View 4 — clean re-render of the decoded grid next to the camera crop."""
    flat = flattened_view(trace, px_per_module)
    if flat is None or trace.matrix is None:
        return None
    lut = np.array(PALETTE_RGB, dtype=np.uint8)
    clean = np.repeat(np.repeat(lut[trace.matrix], px_per_module, 0), px_per_module, 1)
    gap = np.full((flat.shape[0], 8, 3), 40, dtype=np.uint8)
    return np.concatenate([flat, gap, clean], axis=1)


def confidence_view(trace: PhotoTrace, px_per_module: int = 8) -> np.ndarray | None:
    """View 5 — per-module distance-to-threshold, green -> red. Shows where and
    why it is failing (the desk-lamp shadow lights up red)."""
    if trace.confidence is None:
        return None
    conf = trace.confidence.min(axis=2)  # weakest channel rules
    lim = 60.0
    t = np.clip(conf / lim, 0.0, 1.0)
    rgb = np.stack([(1 - t) * 255, t * 255, np.zeros_like(t)], axis=-1).astype(np.uint8)
    return np.repeat(np.repeat(rgb, px_per_module, 0), px_per_module, 1)


def channels_view(trace: PhotoTrace, px_per_module: int = 8) -> np.ndarray | None:
    """View 6 — R, G, B binarized separately. Blue's suffering, on display."""
    if trace.grid_norm is None or trace.thresholds is None:
        return None
    panels = []
    for ch in range(3):
        bit = trace.grid_norm[:, :, ch] >= trace.thresholds[ch]
        panel = np.zeros((*bit.shape, 3), dtype=np.uint8)
        panel[:, :, ch] = np.where(bit, 255, 30)
        panels.append(np.repeat(np.repeat(panel, px_per_module, 0), px_per_module, 1))
        panels.append(np.full((panels[0].shape[0], 6, 3), 40, dtype=np.uint8))
    return np.concatenate(panels[:-1], axis=1)


def finder_scan_view(trace: PhotoTrace) -> np.ndarray | None:
    """View 7 — the binary image with candidate clusters, pre-triad."""
    if trace.binary is None:
        return None
    im = _to_pil(np.where(trace.binary[..., None], 0, 255) * np.ones(3)).copy()
    draw = ImageDraw.Draw(im)
    for cl in trace.clusters:
        r = cl.module * 3.5
        draw.ellipse([cl.x - r, cl.y - r, cl.x + r, cl.y + r],
                     outline=(255, 0, 0), width=2)
        draw.text((cl.x + r, cl.y - r), str(cl.hits), fill=(255, 0, 0))
    return np.asarray(im)


ALL_VIEWS = {
    "1-flattened": flattened_view,
    "2-sampling-dots": sampling_dots_view,
    "3-corners": corners_view,
    "4-side-by-side": side_by_side_view,
    "5-confidence": confidence_view,
    "6-channels": channels_view,
    "7-finder-scan": finder_scan_view,
}


def save_views(trace: PhotoTrace, result: DecodeResult, outdir: str) -> list[str]:
    import os
    os.makedirs(outdir, exist_ok=True)
    written = []
    for name, fn in ALL_VIEWS.items():
        view = fn(trace)
        if view is not None:
            path = os.path.join(outdir, f"{name}.png")
            _to_pil(view).save(path)
            written.append(path)
    status = "ok" if result.ok else f"FAIL: {result.reason} (stage {trace.fail_stage})"
    with open(os.path.join(outdir, "result.txt"), "w", encoding="utf-8") as f:
        f.write(f"{status}\nflags: {result.flags}\ntiming: {trace.timing_scores}\n")
    return written
