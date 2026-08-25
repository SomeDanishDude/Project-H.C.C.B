"""SPEC 8 — the structured failure taxonomy. Never a bare false."""

import numpy as np

from prism8 import encode, decode_matrix
from prism8.decode import decode_image
from prism8 import layout, rs
from prism8.encode import codewords_to_symbols, _paint_candidate
from prism8.payload import build_envelope, crc16, TYPE_TEXT


def _flip_format_bit(matrix, s, bit_pos, copies=(0, 1, 2)):
    m = matrix.copy()
    coords = layout.format_copy_coords(s)
    for c in copies:
        x, y = coords[c][bit_pos]
        m[y, x] = 7 - m[y, x]  # black <-> white
    return m


def test_format_parity_fail():
    r = encode("x", TYPE_TEXT, version=1, ecc="M")
    s = layout.side(1)
    # Flip one bit in all three copies: vote flips, parity now odd.
    bad = _flip_format_bit(r.matrix, s, 7)  # b0 = parity bit itself
    d = decode_matrix(bad)
    assert not d.ok and d.reason == "format parity fail"


def test_format_invalid_fields():
    r = encode("x", TYPE_TEXT, version=1, ecc="M")
    s = layout.side(1)
    # ecc is M (01); flipping b4 makes it 11 (invalid). Also flip the parity
    # bit b0 so the word still has even weight -> must fail on fields, not parity.
    bad = _flip_format_bit(r.matrix, s, 3)  # position 3 = b4
    bad = _flip_format_bit(bad, s, 7)       # position 7 = b0
    d = decode_matrix(bad)
    assert not d.ok and d.reason == "format invalid"


def test_single_copy_damage_is_survivable():
    """One damaged copy loses the vote 1-2; decode must still succeed (SPEC 4.3)."""
    r = encode("majority vote works", TYPE_TEXT, version=1, ecc="M")
    s = layout.side(1)
    bad = r.matrix.copy()
    for bit_pos in range(8):  # obliterate copy 2 entirely
        x, y = layout.format_copy_coords(s)[1][bit_pos]
        bad[y, x] = 7 - bad[y, x]
    d = decode_matrix(bad)
    assert d.ok and d.text == "majority vote works"


def test_version_mismatch_format_vs_size():
    """Format word claims V2 inside a 29x29 symbol -> version mismatch."""
    r = encode("x", TYPE_TEXT, version=1, ecc="M")
    s = layout.side(1)
    word = layout.build_format_word(2, "M", r.mask)
    bad = r.matrix.copy()
    for copy in layout.format_copy_coords(s):
        for bit_pos, (x, y) in enumerate(copy):
            bad[y, x] = 0 if (word >> (7 - bit_pos)) & 1 else 7
    d = decode_matrix(bad)
    assert not d.ok and d.reason == "version mismatch"


def test_bad_side_length():
    d = decode_matrix(np.full((30, 30), 7, dtype=np.int8))
    assert not d.ok and d.reason == "version mismatch"


def test_rs_unrecoverable_reason():
    r = encode("x", TYPE_TEXT, version=1, ecc="L")
    region = layout.function_region(1)
    bad = r.matrix.copy()
    cells = [(x, y) for y in range(29) for x in range(29) if not region[y, x]]
    rng = np.random.default_rng(7)
    for i in rng.choice(len(cells), size=300, replace=False):
        x, y = cells[i]
        bad[y, x] = int(rng.integers(8))
    d = decode_matrix(bad)
    assert not d.ok
    assert d.reason.startswith("RS block") or d.reason in ("crc mismatch", "bad magic",
                                                           "envelope truncated")


def test_crc_mismatch_survives_rs():
    """An envelope with a broken CRC, RS-encoded intact: RS succeeds, CRC trips."""
    env = bytearray(build_envelope(TYPE_TEXT, b"tamper me"))
    env[-1] ^= 0x01  # break stored CRC
    filled = rs.fill_payload(bytes(env), 1, "M")
    stream = rs.encode_codewords(filled, 1, "M")
    symbols = codewords_to_symbols(stream, layout.data_module_count(1))
    matrix = _paint_candidate(1, "M", 0, layout.placement_path(1), symbols)
    d = decode_matrix(matrix)
    assert not d.ok and d.reason == "crc mismatch"


def test_unknown_payload_type_is_ok_with_warning():
    inner = bytes([0x01, 9]) + (3).to_bytes(2, "little") + b"abc"
    env = b"P8" + inner + crc16(inner).to_bytes(2, "little")
    filled = rs.fill_payload(env, 1, "M")
    stream = rs.encode_codewords(filled, 1, "M")
    symbols = codewords_to_symbols(stream, layout.data_module_count(1))
    matrix = _paint_candidate(1, "M", 0, layout.placement_path(1), symbols)
    d = decode_matrix(matrix)
    assert d.ok and d.reason == "unknown payload type" and d.body == b"abc"


def test_no_symbol_in_image():
    d = decode_image(np.full((200, 200, 3), 255, dtype=np.uint8))
    assert not d.ok and d.reason == "no finder triad"
