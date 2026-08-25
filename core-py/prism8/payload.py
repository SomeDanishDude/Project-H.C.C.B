"""SPEC 6 — payload envelope, CRC-16/CCITT-FALSE, content types."""

MAGIC = b"P8"
FMT_VER = 0x01

TYPE_TEXT = 0
TYPE_URL = 1
TYPE_WIFI = 2
TYPE_CONTACT = 3    # reserved — undefined; MUST NOT be emitted
TYPE_BYTES = 4
TYPE_ENCRYPTED = 5  # reserved — undefined; MUST NOT be emitted

EMITTABLE_TYPES = (TYPE_TEXT, TYPE_URL, TYPE_WIFI, TYPE_BYTES)
KNOWN_TYPES = (TYPE_TEXT, TYPE_URL, TYPE_WIFI, TYPE_BYTES)

WIFI_AUTH_OPEN = 0
WIFI_AUTH_WEP = 1
WIFI_AUTH_WPA2 = 2
WIFI_AUTH_WPA3 = 3
WIFI_HIDDEN_FLAG = 0x80

ENVELOPE_OVERHEAD = 8  # magic(2) + fmt_ver(1) + type(1) + length(2) + crc16(2)


class EnvelopeError(Exception):
    """Structured envelope failure; str(e) is the failure reason."""


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection, xorout 0x0000."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def build_envelope(ptype: int, body: bytes) -> bytes:
    if ptype not in EMITTABLE_TYPES:
        raise ValueError(f"type {ptype} is reserved/undefined — encoders MUST NOT emit it")
    if len(body) > 0xFFFF:
        raise ValueError("body exceeds 65535 bytes")
    inner = bytes([FMT_VER, ptype]) + len(body).to_bytes(2, "little") + body
    return MAGIC + inner + crc16(inner).to_bytes(2, "little")


def parse_envelope(data: bytes) -> tuple[int, bytes, str | None]:
    """Parse an envelope from the start of `data` (trailing fill bytes ignored).

    Returns (type, body, warning) — warning is 'unknown payload type' for
    reserved/unknown types (body still offered as raw bytes, SPEC 6.2).
    Raises EnvelopeError with a structured reason on malformed data or CRC mismatch.
    """
    if len(data) < ENVELOPE_OVERHEAD:
        raise EnvelopeError("envelope truncated")
    if data[:2] != MAGIC:
        raise EnvelopeError("bad magic")
    fmt_ver = data[2]
    if fmt_ver != FMT_VER:
        raise EnvelopeError(f"unsupported payload-format version {fmt_ver}")
    ptype = data[3]
    length = int.from_bytes(data[4:6], "little")
    if 6 + length + 2 > len(data):
        raise EnvelopeError("length field exceeds available data")
    body = data[6:6 + length]
    stored_crc = int.from_bytes(data[6 + length:8 + length], "little")
    if crc16(data[2:6 + length]) != stored_crc:
        raise EnvelopeError("crc mismatch")
    warning = None if ptype in KNOWN_TYPES else "unknown payload type"
    return ptype, body, warning


# ---------------------------------------------------------------------------
# Type 2 — Wi-Fi credentials (SPEC 6.2)
# ---------------------------------------------------------------------------

def build_wifi_body(ssid: bytes | str, password: bytes | str, auth: int, hidden: bool = False) -> bytes:
    ssid_b = ssid.encode("utf-8") if isinstance(ssid, str) else bytes(ssid)
    pass_b = password.encode("utf-8") if isinstance(password, str) else bytes(password)
    if not 0 <= len(ssid_b) <= 32:
        raise ValueError("ssid must be 0-32 octets")
    if not 0 <= len(pass_b) <= 63:
        raise ValueError("password must be 0-63 octets")
    if auth not in (WIFI_AUTH_OPEN, WIFI_AUTH_WEP, WIFI_AUTH_WPA2, WIFI_AUTH_WPA3):
        raise ValueError(f"invalid auth value {auth}")
    if auth == WIFI_AUTH_OPEN and pass_b:
        raise ValueError("open network must have an empty password")
    auth_byte = auth | (WIFI_HIDDEN_FLAG if hidden else 0)
    return (
        bytes([len(ssid_b)]) + ssid_b + bytes([len(pass_b)]) + pass_b + bytes([auth_byte])
    )


def parse_wifi_body(body: bytes) -> dict:
    pos = 0
    if pos >= len(body):
        raise EnvelopeError("wifi body truncated")
    ssid_len = body[pos]
    pos += 1
    if ssid_len > 32 or pos + ssid_len > len(body):
        raise EnvelopeError("wifi body invalid ssid")
    ssid = body[pos:pos + ssid_len]
    pos += ssid_len
    if pos >= len(body):
        raise EnvelopeError("wifi body truncated")
    pass_len = body[pos]
    pos += 1
    if pass_len > 63 or pos + pass_len > len(body):
        raise EnvelopeError("wifi body invalid password")
    password = body[pos:pos + pass_len]
    pos += pass_len
    if pos + 1 != len(body):
        raise EnvelopeError("wifi body length mismatch")
    auth_byte = body[pos]
    auth = auth_byte & 0x7F
    if auth > 3:
        raise EnvelopeError(f"wifi auth value {auth} invalid")
    return {
        "ssid": ssid,
        "password": password,
        "auth": auth,
        "hidden": bool(auth_byte & WIFI_HIDDEN_FLAG),
    }
