"""Hand-rolled geometry numerics (SPEC 8 stages 4-6, project description 9.1).

Spec-path rules: plain float64, only +, -, x, /, sqrt, fixed evaluation order,
explicit loops for every reduction (numpy pairwise summation orders operations
differently from a naive Kotlin loop, so reductions are spelled out). Elementwise
numpy ops are fine — they have no reduction order.

No cv2, no np.linalg — the DLT solve is ~60 lines of Gaussian elimination on
purpose: the Kotlin port (M6) mirrors this file line for line.
"""

import math

import numpy as np


def gauss_solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Solve A x = b with partial pivoting. Returns None if singular."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = col
        best = abs(m[col][col])
        for r in range(col + 1, n):
            v = abs(m[r][col])
            if v > best:
                best = v
                piv = r
        if best < 1e-12:
            return None
        if piv != col:
            m[col], m[piv] = m[piv], m[col]
        inv = 1.0 / m[col][col]
        for c in range(col, n + 1):
            m[col][c] = m[col][c] * inv
        for r in range(n):
            if r != col and m[r][col] != 0.0:
                f = m[r][col]
                for c in range(col, n + 1):
                    m[r][c] = m[r][c] - f * m[col][c]
    return [m[r][n] for r in range(n)]


def solve_dlt(src: list[tuple[float, float]], dst: list[tuple[float, float]]) -> np.ndarray | None:
    """3x3 homography H mapping each src point to its dst point (4 pairs, 8x8 DLT)."""
    assert len(src) == 4 and len(dst) == 4
    a: list[list[float]] = []
    b: list[float] = []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1.0, 0.0, 0.0, 0.0, -x * u, -y * u])
        b.append(u)
        a.append([0.0, 0.0, 0.0, x, y, 1.0, -x * v, -y * v])
        b.append(v)
    h = gauss_solve(a, b)
    if h is None:
        return None
    return np.array([[h[0], h[1], h[2]],
                     [h[3], h[4], h[5]],
                     [h[6], h[7], 1.0]], dtype=np.float64)


def apply_h(h: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Map point arrays through H (elementwise; no reductions)."""
    w = h[2, 0] * xs + h[2, 1] * ys + h[2, 2]
    px = (h[0, 0] * xs + h[0, 1] * ys + h[0, 2]) / w
    py = (h[1, 0] * xs + h[1, 1] * ys + h[1, 2]) / w
    return px, py


def apply_h_point(h: np.ndarray, x: float, y: float) -> tuple[float, float]:
    w = h[2, 0] * x + h[2, 1] * y + h[2, 2]
    return ((h[0, 0] * x + h[0, 1] * y + h[0, 2]) / w,
            (h[1, 0] * x + h[1, 1] * y + h[1, 2]) / w)


def invert_h(h: np.ndarray) -> np.ndarray | None:
    """3x3 inverse via the adjugate (only x, -, /)."""
    a, b, c = h[0]
    d, e, f = h[1]
    g, i, j = h[2]
    det = a * (e * j - f * i) - b * (d * j - f * g) + c * (d * i - e * g)
    if abs(det) < 1e-15:
        return None
    inv = np.array([
        [e * j - f * i, c * i - b * j, b * f - c * e],
        [f * g - d * j, a * j - c * g, c * d - a * f],
        [d * i - e * g, b * g - a * i, a * e - b * d],
    ], dtype=np.float64)
    return inv / det


def bilinear_sample(img: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Sample HxWxC float64 (or uint8) image at fractional points -> NxC float64.
    Points are clamped to the image interior. Elementwise math only."""
    h, w = img.shape[:2]
    xs = np.clip(xs, 0.0, w - 1.001)
    ys = np.clip(ys, 0.0, h - 1.001)
    x0 = xs.astype(np.int64)
    y0 = ys.astype(np.int64)
    fx = xs - x0
    fy = ys - y0
    if img.ndim == 3:
        fx = fx[:, None]
        fy = fy[:, None]
    p00 = img[y0, x0].astype(np.float64)
    p01 = img[y0, x0 + 1].astype(np.float64)
    p10 = img[y0 + 1, x0].astype(np.float64)
    p11 = img[y0 + 1, x0 + 1].astype(np.float64)
    top = p00 + (p01 - p00) * fx
    bot = p10 + (p11 - p10) * fx
    return top + (bot - top) * fy


def fit_line_tls(points: list[tuple[float, float]]) -> tuple[float, float, float, float] | None:
    """Total-least-squares line through >= 2 points: returns (px, py, dx, dy) —
    a point on the line and its unit direction. Explicit-order reductions."""
    n = len(points)
    if n < 2:
        return None
    sx = 0.0
    sy = 0.0
    for (x, y) in points:
        sx = sx + x
        sy = sy + y
    mx = sx / n
    my = sy / n
    sxx = 0.0
    sxy = 0.0
    syy = 0.0
    for (x, y) in points:
        ux = x - mx
        uy = y - my
        sxx = sxx + ux * ux
        sxy = sxy + ux * uy
        syy = syy + uy * uy
    # Principal eigenvector of [[sxx,sxy],[sxy,syy]] (closed form, sqrt only).
    tr = sxx + syy
    diff = sxx - syy
    disc = diff * diff + 4.0 * sxy * sxy
    root = math.sqrt(disc)
    lam = (tr + root) / 2.0
    # Eigenvector: (sxy, lam - sxx) unless degenerate, then (lam - syy, sxy).
    dx = sxy
    dy = lam - sxx
    norm = math.sqrt(dx * dx + dy * dy)
    if norm < 1e-12:
        dx = lam - syy
        dy = sxy
        norm = math.sqrt(dx * dx + dy * dy)
        if norm < 1e-12:
            return None
    return mx, my, dx / norm, dy / norm


def intersect_lines(l1: tuple[float, float, float, float],
                    l2: tuple[float, float, float, float]) -> tuple[float, float] | None:
    """Intersection of two (point, direction) lines."""
    p1x, p1y, d1x, d1y = l1
    p2x, p2y, d2x, d2y = l2
    denom = d1x * d2y - d1y * d2x
    if abs(denom) < 1e-12:
        return None
    t = ((p2x - p1x) * d2y - (p2y - p1y) * d2x) / denom
    return p1x + t * d1x, p1y + t * d1y
