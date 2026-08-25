"""Cross-checks: spec/constants.json and spec/test-vectors/ must match the code.
If one of these fails, either the code drifted from the spec or a generator
wasn't re-run after a deliberate amendment."""

import json
from pathlib import Path

import numpy as np
import pytest

from prism8 import layout, rs, decode_matrix
from prism8.encode import encode, codewords_to_symbols, PAD_BITS
from prism8.payload import build_envelope, crc16, TYPE_TEXT

SPEC_DIR = Path(__file__).resolve().parents[2] / "spec"


@pytest.fixture(scope="module")
def constants():
    return json.loads((SPEC_DIR / "constants.json").read_text(encoding="utf-8"))


def test_version_tables(constants):
    for v in layout.VERSIONS:
        entry = constants["versions"][str(v)]
        assert entry["side"] == layout.side(v)
        assert entry["data_modules"] == layout.data_module_count(v)
        assert entry["codewords"] == rs.CODEWORDS[v]
        assert entry["slack_bits"] == 5


def test_ecc_tables(constants):
    for e in layout.ECC_LEVELS:
        for v in layout.VERSIONS:
            entry = constants["ecc"][e][str(v)]
            structure = rs.block_structure(v, e)
            assert entry["total_parity"] == rs.TOTAL_PARITY[v][e]
            assert entry["gross_payload"] == rs.gross_payload(v, e)
            assert entry["data_per_block"] == [d for d, _ in structure]
            assert entry["parity_per_block"] == [p for _, p in structure]


def test_rs_test_vector(constants):
    tv = constants["rs"]["test_vector"]
    assert rs.rs_parity(bytes.fromhex(tv["data"]), len(bytes.fromhex(tv["parity"]))) \
        == bytes.fromhex(tv["parity"])
    assert constants["rs"]["field_polynomial"] == 0x11D
    assert constants["rs"]["alpha"] == 2
    assert constants["rs"]["fcr"] == 0


def test_crc_test_vector(constants):
    tv = constants["crc16"]["test_vector"]
    assert crc16(tv["input_ascii"].encode()) == tv["crc"] == 0x29B1


def test_misc_constants(constants):
    assert constants["pad_bits"] == list(PAD_BITS)
    assert constants["fill_bytes"] == [0xEC, 0x11]
    assert constants["masks"]["xor_values"] == list(layout.MASK_XOR)
    assert constants["quiet_zone_min_modules"] == 2


def test_region_bitmaps(constants):
    """The generated bitmaps must match the coordinate formulas (the source of truth)."""
    for v in layout.VERSIONS:
        s = layout.side(v)
        region = layout.function_region(v)
        rows = constants["function_region_bitmaps"]["rows"][str(v)]
        assert len(rows) == s
        width = (s + 3) // 4
        for y, row_hex in enumerate(rows):
            value = int(row_hex, 16) >> (width * 4 - s)
            for x in range(s):
                bit = (value >> (s - 1 - x)) & 1
                assert bool(bit) == bool(region[y, x]), (v, x, y)


@pytest.mark.parametrize("v,e", [(1, "M"), (2, "H"), (4, "L")])
def test_golden_vectors(v, e):
    d = SPEC_DIR / "test-vectors" / f"v{v}-{e}"
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    body = meta["body_utf8"].encode()

    envelope = build_envelope(TYPE_TEXT, body)
    assert envelope.hex() == (d / "payload.hex").read_text().strip()

    filled = rs.fill_payload(envelope, v, e)
    assert filled.hex() == (d / "filled.hex").read_text().strip()

    stream = rs.encode_codewords(filled, v, e)
    assert stream.hex() == (d / "interleaved.hex").read_text().strip()

    symbols = codewords_to_symbols(stream, layout.data_module_count(v))
    assert "".join(str(x) for x in symbols) == (d / "modules.txt").read_text().strip()

    result = encode(body, TYPE_TEXT, version=v, ecc=e)
    assert result.mask == meta["chosen_mask"]
    matrix_text = "\n".join("".join(str(int(c)) for c in row) for row in result.matrix)
    assert matrix_text == (d / "matrix.txt").read_text().strip()

    # And the golden matrix itself must decode.
    rows = (d / "matrix.txt").read_text().strip().splitlines()
    matrix = np.array([[int(c) for c in row] for row in rows], dtype=np.int8)
    decoded = decode_matrix(matrix)
    assert decoded.ok and decoded.body == body
