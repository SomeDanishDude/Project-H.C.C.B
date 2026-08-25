"""SPEC 5.4–5.6 — RS parameters, frozen parity/block tables, interleaving."""

import pytest

from prism8 import rs
from prism8.layout import VERSIONS, ECC_LEVELS

# SPEC 5.5 frozen block table: (version, ecc) -> (data per block, parity per block)
FROZEN_BLOCKS = {
    (1, "L"): ([180], [26]),
    (1, "M"): ([154], [52]),
    (1, "H"): ([124], [82]),
    (2, "L"): ([174, 174], [25, 25]),
    (2, "M"): ([149, 149], [50, 50]),
    (2, "H"): ([119, 119], [80, 80]),
    (3, "L"): ([186, 186, 186], [26, 27, 27]),
    (3, "M"): ([159, 159, 160], [53, 53, 54]),
    (3, "H"): ([127, 127, 128], [85, 85, 86]),
    (4, "L"): ([202, 202, 203, 203], [29, 29, 29, 29]),
    (4, "M"): ([173, 173, 174, 174], [58, 58, 58, 58]),
    (4, "H"): ([139, 139, 139, 139], [92, 92, 93, 93]),
}


@pytest.mark.parametrize("v,e", [(v, e) for v in VERSIONS for e in ECC_LEVELS])
def test_block_structure_matches_frozen_table(v, e):
    structure = rs.block_structure(v, e)
    data_lens = [d for d, _ in structure]
    parity_lens = [p for _, p in structure]
    assert (data_lens, parity_lens) == FROZEN_BLOCKS[(v, e)]
    assert sum(data_lens) == rs.gross_payload(v, e)
    assert sum(data_lens) + sum(parity_lens) == rs.CODEWORDS[v]
    assert all(d + p <= 255 for d, p in structure)


def test_parity_formula_derivation():
    """P = 2*round(f*C/2) (round half up) — the formula that derived the frozen table."""
    from decimal import Decimal, ROUND_HALF_UP
    for v in VERSIONS:
        c = rs.CODEWORDS[v]
        for e, f in (("L", "0.125"), ("M", "0.25"), ("H", "0.40")):
            half = Decimal(f) * c / 2
            expected = 2 * int(half.quantize(Decimal(1), rounding=ROUND_HALF_UP))
            assert rs.TOTAL_PARITY[v][e] == expected, (v, e)


def test_rs_parameters_roundtrip():
    data = bytes(range(32))
    parity = rs.rs_parity(data, 8)
    assert len(parity) == 8
    # systematic: decoding data+parity returns data unchanged
    assert rs.rs_decode_block(data + parity, 8, 0) == data


def test_rs_corrects_up_to_half_parity():
    data = bytes(range(64))
    parity = rs.rs_parity(data, 16)
    block = bytearray(data + parity)
    for i in (3, 17, 40, 55, 70, 75, 60, 5):  # 8 = 16/2 corrupted codewords
        block[i] ^= 0xA5
    assert rs.rs_decode_block(bytes(block), 16, 0) == data


def test_rs_unrecoverable_raises_structured():
    data = bytes(range(64))
    parity = rs.rs_parity(data, 8)
    block = bytearray(data + parity)
    for i in range(0, 40, 2):  # 20 errors >> 4 correctable
        block[i] ^= 0xFF
    with pytest.raises(rs.RSBlockError) as exc:
        rs.rs_decode_block(bytes(block), 8, 3)
    assert str(exc.value) == "RS block 3 unrecoverable"


@pytest.mark.parametrize("v,e", [(v, e) for v in VERSIONS for e in ECC_LEVELS])
def test_interleave_deinterleave_inverse(v, e):
    import random
    rng = random.Random(1234)
    payload = bytes(rng.randrange(256) for _ in range(rs.gross_payload(v, e)))
    stream = rs.encode_codewords(payload, v, e)
    assert len(stream) == rs.CODEWORDS[v]
    blocks = rs.deinterleave(stream, v, e)
    structure = rs.block_structure(v, e)
    pos = 0
    for (d_len, p_len), block in zip(structure, blocks):
        assert len(block) == d_len + p_len
        assert block[:d_len] == payload[pos:pos + d_len]
        pos += d_len
    assert rs.decode_codewords(stream, v, e) == payload


def test_fill_pattern():
    filled = rs.fill_payload(b"AB", 1, "M")
    assert len(filled) == 154
    assert filled[:2] == b"AB"
    assert filled[2:8] == bytes([0xEC, 0x11, 0xEC, 0x11, 0xEC, 0x11])


def test_fill_overflow_raises():
    with pytest.raises(ValueError, match="exceeds"):
        rs.fill_payload(bytes(155), 1, "M")
