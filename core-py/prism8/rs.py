"""SPEC 5.4–5.6 — Reed-Solomon parameters, parity/block tables, interleaving.

RS over GF(256): field poly 0x11D, alpha = 2, fcr = 0, systematic blocks.
These are reedsolo's defaults: RSCodec(p, fcr=0, prim=0x11D, generator=2).
"""

from reedsolo import RSCodec, ReedSolomonError

from .layout import VERSIONS, ECC_LEVELS

RS_PRIM = 0x11D
RS_FCR = 0
RS_GENERATOR = 2

# SPEC 5.5 frozen tables (the tables are the law).
CODEWORDS = {1: 206, 2: 398, 3: 638, 4: 926}
TOTAL_PARITY = {
    1: {"L": 26, "M": 52, "H": 82},
    2: {"L": 50, "M": 100, "H": 160},
    3: {"L": 80, "M": 160, "H": 256},
    4: {"L": 116, "M": 232, "H": 370},
}
FILL_BYTES = (0xEC, 0x11)


class RSBlockError(Exception):
    """Raised when an RS block cannot be recovered; .block is the 0-based block index."""

    def __init__(self, block: int):
        super().__init__(f"RS block {block} unrecoverable")
        self.block = block


def gross_payload(version: int, ecc: str) -> int:
    return CODEWORDS[version] - TOTAL_PARITY[version][ecc]


def net_payload(version: int, ecc: str) -> int:
    """Gross payload minus the 8 envelope bytes."""
    return gross_payload(version, ecc) - 8


def block_structure(version: int, ecc: str) -> list[tuple[int, int]]:
    """[(data_len, parity_len), ...] per block — split as evenly as possible,
    smaller blocks first (SPEC 5.5)."""
    c = CODEWORDS[version]
    p = TOTAL_PARITY[version][ecc]
    n = -(-c // 255)  # ceil
    d_total = c - p
    d_base, d_rem = divmod(d_total, n)
    p_base, p_rem = divmod(p, n)
    data_lens = [d_base] * (n - d_rem) + [d_base + 1] * d_rem
    parity_lens = [p_base] * (n - p_rem) + [p_base + 1] * p_rem
    return list(zip(data_lens, parity_lens))


_CODECS: dict[int, RSCodec] = {}


def _codec(parity_len: int) -> RSCodec:
    if parity_len not in _CODECS:
        _CODECS[parity_len] = RSCodec(parity_len, fcr=RS_FCR, prim=RS_PRIM, generator=RS_GENERATOR)
    return _CODECS[parity_len]


def rs_parity(data: bytes, parity_len: int) -> bytes:
    """Parity codewords for one systematic block."""
    return bytes(_codec(parity_len).encode(bytearray(data))[-parity_len:])


def rs_decode_block(block: bytes, parity_len: int, block_index: int) -> bytes:
    """Decode one systematic block (data + parity); returns the corrected data codewords."""
    try:
        decoded = _codec(parity_len).decode(bytearray(block))
    except ReedSolomonError:
        raise RSBlockError(block_index) from None
    # reedsolo >= 1.5 returns (msg, msg_and_ecc, errata_positions)
    msg = decoded[0] if isinstance(decoded, tuple) else decoded
    return bytes(msg)


def fill_payload(payload: bytes, version: int, ecc: str) -> bytes:
    """Pre-RS fill: pad with alternating 0xEC, 0x11 up to gross capacity (SPEC 5.5)."""
    capacity = gross_payload(version, ecc)
    if len(payload) > capacity:
        raise ValueError(
            f"payload {len(payload)} bytes exceeds V{version}@{ecc} gross capacity {capacity}"
        )
    fill = bytes(FILL_BYTES[i % 2] for i in range(capacity - len(payload)))
    return payload + fill


def encode_codewords(filled_payload: bytes, version: int, ecc: str) -> bytes:
    """Split into blocks, compute parity, interleave (SPEC 5.5–5.6)."""
    structure = block_structure(version, ecc)
    assert len(filled_payload) == sum(d for d, _ in structure)
    blocks: list[tuple[bytes, bytes]] = []
    pos = 0
    for d_len, p_len in structure:
        data = filled_payload[pos:pos + d_len]
        pos += d_len
        blocks.append((data, rs_parity(data, p_len)))
    return interleave(blocks)


def interleave(blocks: list[tuple[bytes, bytes]]) -> bytes:
    """Round-robin data codewords across blocks, then parity, skipping exhausted blocks."""
    out = bytearray()
    max_d = max(len(d) for d, _ in blocks)
    for i in range(max_d):
        for d, _ in blocks:
            if i < len(d):
                out.append(d[i])
    max_p = max(len(p) for _, p in blocks)
    for i in range(max_p):
        for _, p in blocks:
            if i < len(p):
                out.append(p[i])
    return bytes(out)


def deinterleave(stream: bytes, version: int, ecc: str) -> list[bytes]:
    """Inverse of interleave(): returns each block as data + parity, in block order."""
    structure = block_structure(version, ecc)
    assert len(stream) == CODEWORDS[version]
    data_parts = [bytearray() for _ in structure]
    parity_parts = [bytearray() for _ in structure]
    it = iter(stream)
    max_d = max(d for d, _ in structure)
    for i in range(max_d):
        for b, (d_len, _) in enumerate(structure):
            if i < d_len:
                data_parts[b].append(next(it))
    max_p = max(p for _, p in structure)
    for i in range(max_p):
        for b, (_, p_len) in enumerate(structure):
            if i < p_len:
                parity_parts[b].append(next(it))
    return [bytes(data_parts[b] + parity_parts[b]) for b in range(len(structure))]


def decode_codewords(stream: bytes, version: int, ecc: str) -> bytes:
    """De-interleave and RS-decode every block; returns the filled payload
    (gross capacity bytes). Raises RSBlockError on an unrecoverable block."""
    structure = block_structure(version, ecc)
    out = bytearray()
    for b, block in enumerate(deinterleave(stream, version, ecc)):
        out += rs_decode_block(block, structure[b][1], b)
    return bytes(out)
