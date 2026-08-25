"""SPEC 3–5 — geometry: budgets, collisions, timing phase, format word, placement, masks."""

import numpy as np
import pytest

from prism8 import layout
from prism8.palette import BLACK, WHITE

FROZEN_DATA_MODULES = {1: 551, 2: 1063, 3: 1703, 4: 2471}
FROZEN_FUNCTION = {1: 290, 2: 306, 3: 322, 4: 338}


@pytest.mark.parametrize("v", layout.VERSIONS)
def test_module_budget(v):
    s = layout.side(v)
    assert s == 21 + 8 * v
    region = layout.function_region(v)
    assert int(region.sum()) == FROZEN_FUNCTION[v] == 264 + 2 * (s - 16)
    assert layout.data_module_count(v) == FROZEN_DATA_MODULES[v]
    assert FROZEN_DATA_MODULES[v] % 8 == 7  # guarantees the universal 5 slack bits


@pytest.mark.parametrize("v", layout.VERSIONS)
def test_format_cells_no_collision(v):
    """SPEC 4.3: no format cell collides with finder/separator/timing/calibration."""
    s = layout.side(v)
    seen = set()
    for copy in layout.format_copy_coords(s):
        assert len(copy) == 8
        for (x, y) in copy:
            assert not layout.in_finder(x, y, s)
            assert not layout.in_separator(x, y, s)
            assert not layout.in_timing(x, y, s)
            assert not layout.in_calibration(x, y, s)
            assert (x, y) not in seen
            seen.add((x, y))
    assert len(seen) == 24


@pytest.mark.parametrize("v", layout.VERSIONS)
def test_timing_phase(v):
    """Module at index 8 black, alternating, both ends black (SPEC 4.2)."""
    s = layout.side(v)
    m = layout.paint_function_patterns(v, layout.build_format_word(v, "M", 0))
    assert m[6, 8] == BLACK and m[6, s - 9] == BLACK
    assert m[8, 6] == BLACK and m[s - 9, 6] == BLACK
    for x in range(8, s - 8):
        assert m[6, x] == (BLACK if x % 2 == 0 else WHITE)
    for y in range(8, s - 8):
        assert m[y, 6] == (BLACK if y % 2 == 0 else WHITE)


def test_format_word_examples():
    # V2, M(01), m1(01): bits 010 01 01 x -> 0100 1010, weight 3 -> parity 1
    assert layout.build_format_word(2, "M", 1) == 0b01001011
    # V1, L(00), m0(00): 0010 0000, weight 1 -> parity 1
    assert layout.build_format_word(1, "L", 0) == 0b00100001
    for v in layout.VERSIONS:
        for e in layout.ECC_LEVELS:
            for m in range(4):
                w = layout.build_format_word(v, e, m)
                assert bin(w).count("1") % 2 == 0
                assert layout.parse_format_word(w) == (v, e, m)


def test_format_word_rejects():
    assert layout.parse_format_word(0b00100000) is None  # odd weight
    # version 0 with even parity: 0000 0000
    assert layout.parse_format_word(0b00000000) is None
    # ecc=11 with even parity: 001 11 00 1 -> weight 4
    assert layout.parse_format_word(0b00111001) is None


@pytest.mark.parametrize("v", layout.VERSIONS)
def test_placement_path(v):
    path = layout.placement_path(v)
    assert len(path) == FROZEN_DATA_MODULES[v]
    region = layout.function_region(v)
    assert len(set(path)) == len(path)
    for (x, y) in path:
        assert not region[y, x]
    # Boustrophedon by physical row parity: within a row, even y ascends, odd y descends.
    from itertools import groupby
    for y, group in groupby(path, key=lambda c: c[1]):
        xs = [x for x, _ in group]
        assert xs == (sorted(xs) if y % 2 == 0 else sorted(xs, reverse=True))


@pytest.mark.parametrize("v", layout.VERSIONS)
def test_calibration_patch_layout(v):
    s = layout.side(v)
    m = layout.paint_function_patterns(v, layout.build_format_word(v, "M", 0))
    # 8 color cells in index order, canonical frame (SPEC 4.4)
    cells = layout.calibration_cell_coords(s)
    assert [int(m[y, x]) for (x, y) in cells] == [0, 1, 2, 3, 4, 5, 6, 7]
    # black outer ring corners
    assert m[s - 1, s - 1] == BLACK and m[s - 6, s - 8] == BLACK
    # white inner ring
    assert m[s - 2, s - 2] == WHITE and m[s - 5, s - 7] == WHITE


def test_mask_conditions():
    # SPEC 5.3 table; m3 is "x even" (the v0.1 duplicate-of-m1 bug is dead).
    assert layout.mask_condition(1, 0, 0) and not layout.mask_condition(1, 1, 0)
    assert layout.mask_condition(2, 5, 0) and not layout.mask_condition(2, 5, 1)
    assert layout.mask_condition(3, 0, 5) and not layout.mask_condition(3, 1, 5)
    assert layout.MASK_XOR == (0b000, 0b111, 0b111, 0b101)


def test_score_symbol_punishes_flats():
    """A flat data region must score far worse than a varied one: long runs,
    uniform 2x2 blocks, and total channel skew all fire at once."""
    v = 1
    word = layout.build_format_word(v, "M", 0)
    flat = layout.paint_function_patterns(v, word)
    varied = flat.copy()
    for k, (x, y) in enumerate(layout.placement_path(v)):
        flat[y, x] = 0
        varied[y, x] = k % 8
    assert layout.score_symbol(flat, v) > 3 * layout.score_symbol(varied, v)


def test_score_symbol_excludes_function_region():
    """A11: function patterns are byte-identical across all four candidates, so
    they must contribute nothing. Overwriting every data module with one colour
    and scoring must depend only on that colour — not on the finders or the
    calibration ring, which v0.2 counted and which pinned every score at 11-12."""
    v = 1
    word = layout.build_format_word(v, "M", 0)
    a = layout.paint_function_patterns(v, word)
    b = a.copy()
    for x, y in layout.placement_path(v):
        a[y, x] = 0   # all black data
        b[y, x] = 7   # all white data
    # Both are maximally flat, so the structural penalties must agree exactly;
    # if the function region leaked in, the black/white asymmetry of the finders
    # and the calibration ring would separate them.
    assert layout.score_symbol(a, v) == layout.score_symbol(b, v)


def test_score_symbol_a11_masks_stay_distinguishable():
    """A11 regression guard. In v0.2 all four candidates tied at 11-12 on every
    symbol and the tie-break silently handed each one to mask 0, so masking never
    applied. The four scores must differ, and the choice must not be constant."""
    from prism8.encode import encode
    from prism8.payload import TYPE_TEXT

    chosen = set()
    for v in (1, 2, 3, 4):
        for e in ("L", "M", "H"):
            r = encode(f"A11 guard V{v}@{e}".encode(), TYPE_TEXT, version=v, ecc=e)
            assert len(set(r.scores)) > 1, f"V{v}@{e} scores all tied: {r.scores}"
            chosen.add(r.mask)
    assert len(chosen) > 1, f"every symbol chose the same mask: {chosen}"
