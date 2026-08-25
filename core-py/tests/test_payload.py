"""SPEC 6 — envelope, CRC, content types."""

import pytest

from prism8.payload import (
    build_envelope, parse_envelope, crc16, build_wifi_body, parse_wifi_body,
    EnvelopeError, TYPE_TEXT, TYPE_WIFI, TYPE_CONTACT, TYPE_ENCRYPTED, TYPE_BYTES,
)


def test_crc_spec_vector():
    # SPEC 6.1: CRC-16/CCITT-FALSE over "123456789" == 0x29B1
    assert crc16(b"123456789") == 0x29B1


def test_envelope_roundtrip():
    env = build_envelope(TYPE_TEXT, b"hello")
    assert env[:2] == b"P8"
    assert env[2] == 0x01
    assert env[3] == TYPE_TEXT
    assert int.from_bytes(env[4:6], "little") == 5
    ptype, body, warning = parse_envelope(env)
    assert (ptype, body, warning) == (TYPE_TEXT, b"hello", None)


def test_envelope_trailing_fill_ignored():
    env = build_envelope(TYPE_BYTES, bytes(range(16)))
    padded = env + bytes([0xEC, 0x11] * 20)
    ptype, body, warning = parse_envelope(padded)
    assert body == bytes(range(16))


def test_envelope_crc_mismatch():
    env = bytearray(build_envelope(TYPE_TEXT, b"hello"))
    env[7] ^= 0xFF  # corrupt body
    with pytest.raises(EnvelopeError, match="crc mismatch"):
        parse_envelope(bytes(env))


def test_envelope_bad_magic():
    env = bytearray(build_envelope(TYPE_TEXT, b"x"))
    env[0] = 0x51
    with pytest.raises(EnvelopeError, match="bad magic"):
        parse_envelope(bytes(env))


def test_reserved_types_must_not_be_emitted():
    for t in (TYPE_CONTACT, TYPE_ENCRYPTED):
        with pytest.raises(ValueError):
            build_envelope(t, b"")


def test_unknown_type_degrades_gracefully():
    # Hand-build a type-9 envelope; decoder must offer raw bytes + warning.
    inner = bytes([0x01, 9]) + (3).to_bytes(2, "little") + b"abc"
    env = b"P8" + inner + crc16(inner).to_bytes(2, "little")
    ptype, body, warning = parse_envelope(env)
    assert ptype == 9 and body == b"abc" and warning == "unknown payload type"


def test_wifi_roundtrip_with_nul_ssid():
    # SSIDs may legally contain 0x00 (SPEC 6.2) — NUL delimiters would break here.
    ssid = b"caf\x00e"
    body = build_wifi_body(ssid, "hunter2xx", 2, hidden=True)
    parsed = parse_wifi_body(body)
    assert parsed == {"ssid": ssid, "password": b"hunter2xx", "auth": 2, "hidden": True}


def test_wifi_open_requires_empty_password():
    with pytest.raises(ValueError):
        build_wifi_body("net", "secret", 0)


def test_wifi_invalid_auth():
    body = build_wifi_body("net", "pw", 2)
    bad = body[:-1] + bytes([5])  # auth 5 invalid
    with pytest.raises(EnvelopeError):
        parse_wifi_body(bad)


def test_wifi_length_limits():
    with pytest.raises(ValueError):
        build_wifi_body(b"x" * 33, "pw", 2)
    with pytest.raises(ValueError):
        build_wifi_body("net", b"x" * 64, 2)
