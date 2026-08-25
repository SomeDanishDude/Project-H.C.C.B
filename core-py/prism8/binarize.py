"""SPEC 8 stages 1-2: downscale + luminance + adaptive threshold.

Exact integer arithmetic throughout — the integral image is int64 cumulative
sums, so the Kotlin port produces bit-identical binaries with zero float drift.
"""

import numpy as np

MAX_LONG_EDGE = 1080


def downscale(img: np.ndarray) -> np.ndarray:
    """Integer decimation to <= ~1080 px on the long edge (SPEC 8 stage 1).
    Plain stride slicing: deterministic, interpolation-free, port-trivial."""
    long_edge = max(img.shape[0], img.shape[1])
    step = (long_edge + MAX_LONG_EDGE - 1) // MAX_LONG_EDGE
    return img[::step, ::step] if step > 1 else img


def luminance_sum(img: np.ndarray) -> np.ndarray:
    """r+g+b as int32 (0..765) — an exact, monotone luminance proxy."""
    i = img.astype(np.int32)
    return i[:, :, 0] + i[:, :, 1] + i[:, :, 2]


def adaptive_threshold(lum: np.ndarray, window_div: int = 8, bias: int = 8) -> np.ndarray:
    """True = dark. A pixel is dark iff it is below BOTH the local window mean
    (integral image, minus a small bias) AND the global dark/light midpoint.
    The global cap stops the local rule from tagging slightly-darker background
    as 'dark' along the quiet-zone boundary — those phantom pixels otherwise
    poison the corner search. All arithmetic is exact integers."""
    h, w = lum.shape
    win = max(16, min(h, w) // window_div)
    half = win // 2

    # Global references via exact integer percentiles (partition, not summation).
    flat = lum.ravel()
    k_lo = max(0, flat.size * 2 // 100)
    k_hi = min(flat.size - 1, flat.size * 98 // 100)
    lo = int(np.partition(flat, k_lo)[k_lo])
    hi = int(np.partition(flat, k_hi)[k_hi])
    global_mid = (lo + hi) // 2

    # Integral image with a zero border row/column (int64: exact, port-identical).
    integral = np.zeros((h + 1, w + 1), dtype=np.int64)
    integral[1:, 1:] = lum.astype(np.int64)
    np.cumsum(integral, axis=0, out=integral)
    np.cumsum(integral, axis=1, out=integral)

    ys = np.arange(h)
    xs = np.arange(w)
    y0 = np.clip(ys - half, 0, h)[:, None]
    y1 = np.clip(ys + half + 1, 0, h)[:, None]
    x0 = np.clip(xs - half, 0, w)[None, :]
    x1 = np.clip(xs + half + 1, 0, w)[None, :]

    area = (y1 - y0) * (x1 - x0)
    window_sum = (integral[y1, x1] - integral[y1, x0]
                  - integral[y0, x1] + integral[y0, x0])
    # dark iff lum * area < (mean - bias) * area  (kept in integers) AND lum < global mid
    local_dark = lum.astype(np.int64) * area < window_sum - np.int64(bias) * 3 * area
    return local_dark & (lum < global_mid)
