"""SPEC 8 stage 3: finder scan.

Run-length scan of the binary image for the 1:1:3:1:1 signature, a vertical
cross-check, clustering of candidate centers, and triad selection by
right-angle geometry with size consistency. Sub-pixel refinement of the three
chosen centers (stage 4's first half) also lives here.
"""

import math

from dataclasses import dataclass

import numpy as np


@dataclass
class Candidate:
    x: float
    y: float
    module: float  # estimated module size in px


@dataclass
class Cluster:
    x: float
    y: float
    module: float
    hits: int


@dataclass
class Triad:
    tl: tuple[float, float]
    tr: tuple[float, float]
    bl: tuple[float, float]
    module: float      # mean module size, px
    m_tl: float = 0.0  # per-corner module sizes — perspective makes them differ
    m_tr: float = 0.0
    m_bl: float = 0.0
    min_hits: int = 0  # weakest cluster's scan-hit count — impostors sit at 2


def _ratio_ok(runs: list[int]) -> bool:
    """runs = [b, w, bbb, w, b]; check the 1:1:3:1:1 signature."""
    total = runs[0] + runs[1] + runs[2] + runs[3] + runs[4]
    if total < 7:
        return False
    m = total / 7.0
    tol = max(0.65, m * 0.55)
    return (abs(runs[0] - m) < tol and abs(runs[1] - m) < tol
            and abs(runs[2] - 3.0 * m) < 3.0 * tol
            and abs(runs[3] - m) < tol and abs(runs[4] - m) < tol)


def _scan_line(dark_line: np.ndarray) -> list[tuple[float, float]]:
    """One row/column -> [(center_along_line, module_px)] candidates."""
    edges = np.flatnonzero(np.diff(dark_line.astype(np.int8)))
    if edges.size < 4:
        return []
    # Run boundaries: runs[i] spans [starts[i], starts[i+1])
    starts = np.concatenate(([0], edges + 1, [dark_line.size]))
    out = []
    first_dark = 0 if dark_line[0] else 1
    for i in range(first_dark, len(starts) - 5, 2):  # windows starting on a dark run
        runs = [int(starts[i + k + 1] - starts[i + k]) for k in range(5)]
        if _ratio_ok(runs):
            # -0.5: run boundaries are corner-convention; samplers use integer-center
            center = (float(starts[i + 2]) + float(starts[i + 3])) / 2.0 - 0.5
            out.append((center, (runs[0] + runs[1] + runs[2] + runs[3] + runs[4]) / 7.0))
    return out


def _cross_check(binary: np.ndarray, x: int, y: float, module: float) -> tuple[float, float] | None:
    """Verify the 1:1:3:1:1 signature vertically through (x, y); return the
    refined y-center and vertical module estimate."""
    h = binary.shape[0]
    span = int(module * 6) + 2
    y0 = max(0, int(y) - span)
    y1 = min(h, int(y) + span + 1)
    col = binary[y0:y1, x]
    for cy, m in _scan_line(col):
        if abs((y0 + cy) - y) <= module * 2.0 and 0.4 < m / module < 2.5:
            return y0 + cy, m
    return None


def scan_finders(binary: np.ndarray, row_step: int = 2) -> list[Candidate]:
    """Row scan + vertical cross-check -> candidate finder centers."""
    h = binary.shape[0]
    candidates: list[Candidate] = []
    for y in range(0, h, row_step):
        for cx, m in _scan_line(binary[y]):
            checked = _cross_check(binary, min(int(cx), binary.shape[1] - 1), float(y), m)
            if checked is not None:
                cy, mv = checked
                candidates.append(Candidate(cx, cy, (m + mv) / 2.0))
    return candidates


def cluster_candidates(candidates: list[Candidate]) -> list[Cluster]:
    clusters: list[Cluster] = []
    for c in candidates:
        placed = False
        for cl in clusters:
            if abs(c.x - cl.x) < cl.module * 2.5 and abs(c.y - cl.y) < cl.module * 2.5:
                n = cl.hits
                cl.x = (cl.x * n + c.x) / (n + 1)
                cl.y = (cl.y * n + c.y) / (n + 1)
                cl.module = (cl.module * n + c.module) / (n + 1)
                cl.hits = n + 1
                placed = True
                break
        if not placed:
            clusters.append(Cluster(c.x, c.y, c.module, 1))
    clusters.sort(key=lambda cl: -cl.hits)
    return [cl for cl in clusters if cl.hits >= 2]


def _triad_score(a: Cluster, b: Cluster, c: Cluster) -> tuple[float, Triad] | None:
    """Try `a` as the right-angle (TL) vertex; b/c as TR/BL in some order."""
    v1x, v1y = b.x - a.x, b.y - a.y
    v2x, v2y = c.x - a.x, c.y - a.y
    l1 = math.sqrt(v1x * v1x + v1y * v1y)
    l2 = math.sqrt(v2x * v2x + v2y * v2y)
    if l1 < 1e-6 or l2 < 1e-6:
        return None
    mean_m = (a.module + b.module + c.module) / 3.0
    # Arms must be several modules long and similar.
    if l1 < mean_m * 6 or l2 < mean_m * 6:
        return None
    len_ratio = abs(l1 - l2) / max(l1, l2)
    if len_ratio > 0.40:
        return None
    cos = abs(v1x * v2x + v1y * v2y) / (l1 * l2)
    if cos > 0.50:  # permissive: perspective skews angles; stage 5 validates
        return None
    sizes = sorted([a.module, b.module, c.module])
    size_ratio = sizes[2] / sizes[0]
    if size_ratio > 2.0:
        return None
    score = cos + len_ratio + (size_ratio - 1.0)
    min_hits = min(a.hits, b.hits, c.hits)
    cross = v1x * v2y - v1y * v2x
    if cross > 0:  # image y grows downward: positive cross => (b, c) = (TR, BL)
        triad = Triad((a.x, a.y), (b.x, b.y), (c.x, c.y), mean_m,
                      a.module, b.module, c.module, min_hits)
    else:
        triad = Triad((a.x, a.y), (c.x, c.y), (b.x, b.y), mean_m,
                      a.module, c.module, b.module, min_hits)
    return score, triad


def select_triads(clusters: list[Cluster], limit: int = 8) -> list[Triad]:
    """Plausible right-angle triads among the strongest clusters, ordered by
    cluster strength first (real finders accumulate many scan hits; warped
    data-region impostors sit at the 2-hit floor), geometric score second
    (SPEC 8 stage 3). Ordering also decides multi-symbol frames: the most
    prominent symbol is tried first. The pipeline validates every candidate
    against the timing-line + calibration-ring evidence, so a generous list
    costs milliseconds and buys the true triad a seat."""
    top = clusters[:10]
    scored_all: list[tuple[float, Triad]] = []
    n = len(top)
    for i in range(n):
        for j in range(n):
            for k in range(j + 1, n):
                if i == j or i == k:
                    continue
                scored = _triad_score(top[i], top[j], top[k])
                if scored is not None:
                    scored_all.append(scored)
    scored_all.sort(key=lambda t: (-t[1].min_hits, t[0]))
    return [t for _, t in scored_all[:limit]]


def select_triad(clusters: list[Cluster]) -> Triad | None:
    triads = select_triads(clusters, limit=1)
    return triads[0] if triads else None


def refine_center(binary: np.ndarray, cx: float, cy: float, module: float) -> tuple[float, float]:
    """Sub-pixel refine one finder center: average the centers of the middle
    dark run across rows/columns crossing the 3x3 core (SPEC 8 stage 4)."""
    h, w = binary.shape
    span = int(module * 5) + 2

    def middle_run_center(line: np.ndarray, offset: int, pos: float) -> float | None:
        edges = np.flatnonzero(np.diff(line.astype(np.int8)))
        starts = np.concatenate(([0], edges + 1, [line.size]))
        for i in range(len(starts) - 1):
            s, e = int(starts[i]), int(starts[i + 1])
            if line[s] and s + offset <= pos < e + offset:
                if 1.5 * module < (e - s) < 4.5 * module:
                    return offset + (s + e) / 2.0 - 0.5
                return None
        return None

    reach = max(1, int(module * 1.0))
    sx = 0.0
    nx = 0
    for dy in range(-reach, reach + 1):
        y = int(cy) + dy
        if 0 <= y < h:
            x0 = max(0, int(cx) - span)
            x1 = min(w, int(cx) + span)
            c = middle_run_center(binary[y, x0:x1], x0, cx)
            if c is not None:
                sx = sx + c
                nx += 1
    sy = 0.0
    ny = 0
    for dx in range(-reach, reach + 1):
        x = int(cx) + dx
        if 0 <= x < w:
            y0 = max(0, int(cy) - span)
            y1 = min(h, int(cy) + span)
            c = middle_run_center(binary[y0:y1, x], y0, cy)
            if c is not None:
                sy = sy + c
                ny += 1
    return (sx / nx if nx else cx), (sy / ny if ny else cy)
