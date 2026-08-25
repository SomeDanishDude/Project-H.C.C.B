"""SPEC 10.1 — the round-trip matrix: every version x ECC x randomized payloads,
matrix-level and rendered-PNG level, plus module-corruption tolerance.
Wrong decodes are a separate metric required to be zero."""

import random

import numpy as np
import pytest

from prism8 import encode, decode_matrix
from prism8.decode import decode_image
from prism8.layout import VERSIONS, ECC_LEVELS, function_region
from prism8.render import matrix_to_rgb
from prism8.rs import net_payload
from prism8.payload import TYPE_BYTES, TYPE_TEXT

CASES = [(v, e) for v in VERSIONS for e in ECC_LEVELS]


@pytest.mark.parametrize("v,e", CASES)
def test_matrix_roundtrip_random_payloads(v, e):
    rng = random.Random(v * 100 + ord(e))
    for trial in range(5):
        n = rng.randrange(0, net_payload(v, e) + 1)
        body = bytes(rng.randrange(256) for _ in range(n))
        r = encode(body, TYPE_BYTES, version=v, ecc=e)
        d = decode_matrix(r.matrix)
        assert d.ok, (v, e, trial, d.reason)
        assert d.body == body
        assert (d.version, d.ecc, d.mask) == (v, e, r.mask)


@pytest.mark.parametrize("v,e", CASES)
def test_matrix_roundtrip_max_capacity(v, e):
    rng = random.Random(v * 7 + ord(e))
    body = bytes(rng.randrange(256) for _ in range(net_payload(v, e)))
    r = encode(body, TYPE_BYTES, version=v, ecc=e)
    d = decode_matrix(r.matrix)
    assert d.ok and d.body == body


@pytest.mark.parametrize("v,e", CASES)
def test_png_roundtrip(v, e):
    body = f"PNG round trip V{v}@{e} — æøå ✓".encode()
    r = encode(body, TYPE_TEXT, version=v, ecc=e)
    for scale in (3, 14):
        img = matrix_to_rgb(r.matrix, scale=scale, quiet_zone=2)
        d = decode_image(img)
        assert d.ok, (v, e, scale, d.reason)
        assert d.body == body


@pytest.mark.parametrize("v,e", CASES)
def test_corruption_tolerance(v, e):
    """Flip data modules; each corrupts <= 2 codewords, so stay under half the
    weakest block's correction budget and decode must still succeed."""
    from prism8.rs import block_structure
    rng = random.Random(9000 + v * 10 + ord(e))
    body = bytes(rng.randrange(256) for _ in range(net_payload(v, e) // 2))
    r = encode(body, TYPE_BYTES, version=v, ecc=e)
    min_correct = min(p // 2 for _, p in block_structure(v, e))
    n_blocks = len(block_structure(v, e))
    flips = (min_correct * n_blocks) // 2 - 1  # <= half the total budget, in codewords
    n_modules = max(1, flips // 2)             # each module hits <= 2 codewords

    region = function_region(v)
    data_cells = [(x, y) for y in range(region.shape[0]) for x in range(region.shape[1])
                  if not region[y, x]]
    corrupted = r.matrix.copy()
    for (x, y) in rng.sample(data_cells, n_modules):
        corrupted[y, x] ^= rng.randrange(1, 8)
    d = decode_matrix(corrupted)
    assert d.ok, (v, e, n_modules, d.reason)
    assert d.body == body


def test_no_wrong_decodes_under_heavy_corruption():
    """CRC tripwire: heavy corruption must yield a clean failure or the right
    answer — never CRC-passing garbage (SPEC 10.2's zero-wrong-decode metric)."""
    rng = random.Random(4242)
    body = b"the truth, the whole truth"
    r = encode(body, TYPE_BYTES, version=1, ecc="M")
    region = function_region(1)
    data_cells = [(x, y) for y in range(29) for x in range(29) if not region[y, x]]
    wrong = 0
    for trial in range(30):
        corrupted = r.matrix.copy()
        for (x, y) in rng.sample(data_cells, 200):
            corrupted[y, x] = rng.randrange(8)
        d = decode_matrix(corrupted)
        if d.ok and d.body != body:
            wrong += 1
    assert wrong == 0


def test_auto_version_selection():
    r = encode(b"x" * 100, TYPE_BYTES, ecc="M")   # 108 total <= 154 -> V1
    assert r.version == 1
    r = encode(b"x" * 200, TYPE_BYTES, ecc="M")   # 208 > 154 -> V2
    assert r.version == 2
    with pytest.raises(ValueError, match="exceeds"):
        encode(b"x" * 800, TYPE_BYTES, ecc="M")   # > V4@M net 686


def test_encode_determinism():
    a = encode("same input", TYPE_TEXT, version=2, ecc="H")
    b = encode("same input", TYPE_TEXT, version=2, ecc="H")
    assert a.mask == b.mask
    assert np.array_equal(a.matrix, b.matrix)
