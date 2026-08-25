"""M4 — the camera CV chain: geometry numerics, angled decode, the battery gate."""

import numpy as np
import pytest

from prism8 import encode
from prism8.homography import solve_dlt, invert_h, apply_h_point, gauss_solve
from prism8.photo import decode_photo
from prism8.photo_battery import Cell, render_cell, run, summarize, ECC_FOR_BASE
from prism8.payload import TYPE_TEXT
from prism8.render import matrix_to_rgb


def test_dlt_roundtrip():
    src = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (10.0, 10.0)]
    dst = [(3.0, 7.0), (95.2, 12.1), (8.9, 101.5), (110.0, 108.3)]
    h = solve_dlt(src, dst)
    for (sx, sy), (dx, dy) in zip(src, dst):
        px, py = apply_h_point(h, sx, sy)
        assert abs(px - dx) < 1e-9 and abs(py - dy) < 1e-9
    hinv = invert_h(h)
    for (sx, sy), (dx, dy) in zip(src, dst):
        px, py = apply_h_point(hinv, dx, dy)
        assert abs(px - sx) < 1e-9 and abs(py - sy) < 1e-9


def test_gauss_singular_returns_none():
    assert gauss_solve([[1.0, 2.0], [2.0, 4.0]], [1.0, 2.0]) is None


@pytest.mark.parametrize("angle", [0, 15, 35])
def test_rotated_photo_decodes(angle):
    body = f"rotated {angle} degrees".encode()
    r = encode(body, TYPE_TEXT, version=2, ecc="M")
    cell = Cell(2, "M", "test", f"rot{angle}", angle=angle, jit=0.02)
    img = render_cell(r.matrix, cell)
    d, trace = decode_photo(img)
    assert d.ok and d.body == body, (d.reason, trace.fail_stage)


def test_illumination_gradient_decodes():
    """The desk-lamp case: local gain normalization has to carry this."""
    body = b"gradient survives"
    r = encode(body, TYPE_TEXT, version=2, ecc="M")
    cell = Cell(2, "M", "test", "gradient", gradient=0.20)
    img = render_cell(r.matrix, cell)
    d, trace = decode_photo(img)
    assert d.ok and d.body == body, (d.reason, trace.fail_stage)


def test_blank_image_fails_structured():
    d, trace = decode_photo(np.full((400, 400, 3), 250, dtype=np.uint8))
    assert not d.ok and d.reason == "no finder triad"


def test_photo_battery_gate():
    """The M4 CI gate (project description 10.2): >= 95% decode at moderate
    settings, wrong decodes exactly zero."""
    summary = summarize(run())
    assert summary["wrong_decodes"] == 0, summary["failures"]
    assert summary["rate"] >= 0.95, summary["failures"]


def test_decode_photo_deterministic():
    """Same image twice -> byte-identical everything. A future set-ordering or
    threading hazard must not land silently (9.1 doctrine)."""
    body = b"determinism gate"
    r = encode(body, TYPE_TEXT, version=2, ecc="M")
    for cell in (Cell(2, "M", "det", "clean"),
                 Cell(2, "M", "det", "combined", angle=30, jit=0.05, blur=1.0,
                      cast="tungsten", noise=6),
                 Cell(2, "M", "det", "fallback", blue_atten=0.08)):
        img = render_cell(r.matrix, cell)
        d1, t1 = decode_photo(img)
        d2, t2 = decode_photo(img)
        assert (d1.ok, d1.reason, d1.body, tuple(d1.flags)) \
            == (d2.ok, d2.reason, d2.body, tuple(d2.flags)), cell.level
        if t1.matrix is not None:
            assert np.array_equal(t1.matrix, t2.matrix)
            assert np.array_equal(t1.thresholds, t2.thresholds)


def test_broken_patch_takes_fallback_on_photo_path():
    """A destroyed calibration patch (all cells black) must fail the integrity
    check and be rescued by the stage-8 2-means fallback THROUGH the photo
    chain (gain normalization included), carrying the flag (SPEC 8 stage 8)."""
    from prism8 import layout
    body = b"broken patch, angled photo"
    r = encode(body, TYPE_TEXT, version=2, ecc="M")
    broken = r.matrix.copy()
    s = layout.side(2)
    for (x, y) in layout.calibration_cell_coords(s):
        broken[y, x] = 0
    img = render_cell(broken, Cell(2, "M", "test", "broken-patch", angle=15, jit=0.02))
    d, trace = decode_photo(img)
    assert d.ok and d.body == body, (d.reason, trace.fail_stage)
    assert "calibration fallback" in d.flags


def test_multi_symbol_frame_prefers_prominent():
    """Two genuine symbols in frame: the larger/stronger one must win (triad
    ordering by cluster strength), and the result must be a real payload."""
    from PIL import Image as PILImage
    main = encode(b"MAIN payload", TYPE_TEXT, version=1, ecc="M")
    decoy = encode(b"DECOY payload", TYPE_TEXT, version=1, ecc="M")
    img = render_cell(main.matrix, Cell(1, "M", "test", "multi", angle=15, jit=0.02))
    dsym = matrix_to_rgb(decoy.matrix, scale=10, quiet_zone=4)
    small = np.asarray(PILImage.fromarray(dsym).resize((130, 130), PILImage.BILINEAR))
    img = img.copy()
    img[10:140, 760:890] = small
    d, _ = decode_photo(img)
    assert d.ok and d.body == b"MAIN payload"


@pytest.mark.parametrize("dither", ["bayer", "fs"])
def test_grayscale_print_decodes(dither):
    """A B/W-printed symbol (palette collapsed to 8 luma levels) must decode
    via nearest-prototype grayscale mode, flagged 'grayscale'."""
    body = b"printed on dad's laser printer"
    r = encode(body, TYPE_TEXT, version=2, ecc="H")
    img = render_cell(r.matrix, Cell(2, "H", "test", f"gp-{dither}", grayprint=dither))
    d, trace = decode_photo(img)
    assert d.ok and d.body == body, (d.reason, trace.fail_stage)
    assert "grayscale" in d.flags


def test_grayscale_survives_white_balance_cast():
    """The field case: a B/W print photographed under warm light. The white
    cells of the symbol calibrate the cast away before the achromatic gate."""
    body = b"tungsten kitchen light"
    r = encode(body, TYPE_TEXT, version=2, ecc="H")
    for cast in ("tungsten", "cool"):
        img = render_cell(r.matrix, Cell(2, "H", "test", f"gpc-{cast}",
                                         grayprint="bayer", cast=cast))
        d, trace = decode_photo(img)
        assert d.ok and d.body == body, (cast, d.reason, trace.fail_stage)
        assert "grayscale" in d.flags


def test_gray_render_survives_printer_tone_curves():
    """The tone-safe gray render (what the print sheet ships) must decode under
    every modeled printer tone curve; the color render provably dies at
    'medium' — which is exactly the first real-world field failure."""
    body = b"dad's printer, take two"
    r = encode(body, TYPE_TEXT, version=2, ecc="H")
    for tone in ("mild", "medium", "harsh"):
        img = render_cell(r.matrix, Cell(2, "H", "test", f"gr-{tone}",
                                         grayprint="bayer", graytone=tone,
                                         grayrender=True))
        d, trace = decode_photo(img)
        assert d.ok and d.body == body, (tone, d.reason, trace.fail_stage)
        assert "grayscale" in d.flags


def test_degraded_grayscale_refuses_at_calibration():
    """An achromatic capture whose luma ladder is destroyed must refuse with
    'calibration invalid' — not burn a garbage RS decode."""
    body = b"too dim to ladder"
    r = encode(body, TYPE_TEXT, version=2, ecc="H")
    img = render_cell(r.matrix, Cell(2, "H", "test", "gp-dim",
                                     grayprint="bayer", brightness=0.35))
    d, trace = decode_photo(img)
    assert not d.ok
    assert d.reason == "calibration invalid" and trace.fail_stage == "calibration"


def test_color_scene_never_takes_grayscale_branch():
    """Chromatic captures must never be classified through the luma ladder."""
    body = b"stay chromatic"
    r = encode(body, TYPE_TEXT, version=2, ecc="M")
    for cell in (Cell(2, "M", "test", "plain"),
                 Cell(2, "M", "test", "cast", cast="tungsten"),
                 Cell(2, "M", "test", "dim", brightness=0.7)):
        d, _ = decode_photo(render_cell(r.matrix, cell))
        assert d.ok and "grayscale" not in d.flags, cell.level


def test_debug_views_render(tmp_path):
    """Every debug view renders on a successful trace (SPEC section 8)."""
    from prism8.debugviz import ALL_VIEWS, save_views
    body = b"debug me"
    r = encode(body, TYPE_TEXT, version=1, ecc="M")
    img = render_cell(r.matrix, Cell(1, "M", "test", "debug"))
    d, trace = decode_photo(img)
    assert d.ok
    for name, fn in ALL_VIEWS.items():
        assert fn(trace) is not None, name
    written = save_views(trace, d, str(tmp_path))
    assert len(written) == 7
