"""M3 gate — screenshot battery: >= 99% decode, wrong decodes exactly zero
(project description 10.2 + M3 acceptance criteria). Fully deterministic."""

from prism8.battery import run, summarize, Cell


def test_screenshot_battery_gate():
    summary = summarize(run())
    assert summary["wrong_decodes"] == 0, summary["failures"]
    assert summary["rate"] >= 0.99, summary["failures"]


def test_calibration_fallback_kicks_in_on_broken_patch():
    """Corrupt the calibration color cells: integrity check must fail, the
    2-means fallback must rescue the decode and flag it (SPEC 8 stage 8)."""
    import numpy as np
    from prism8 import encode, layout
    from prism8.decode import decode_image
    from prism8.render import matrix_to_rgb
    from prism8.payload import TYPE_TEXT

    body = b"fallback exercise"
    r = encode(body, TYPE_TEXT, version=1, ecc="M")
    s = layout.side(1)
    broken = r.matrix.copy()
    for (x, y) in layout.calibration_cell_coords(s):
        broken[y, x] = 0  # all-black patch: integrity check cannot pass
    d = decode_image(matrix_to_rgb(broken, scale=12, quiet_zone=4))
    assert d.ok and d.body == body
    assert "calibration fallback" in d.flags


def test_low_contrast_cell_fails_cleanly():
    """A flat gray image must fail with a structured reason, not decode garbage."""
    import numpy as np
    from prism8.decode import decode_image
    img = np.full((300, 300, 3), 180, dtype=np.uint8)
    img[100:200, 100:200] = 120  # a contrasty square that is not a symbol
    d = decode_image(img)
    assert not d.ok and d.reason in ("no finder triad", "version mismatch")
