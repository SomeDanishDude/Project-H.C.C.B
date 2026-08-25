"""SPEC 7 — encoder pipeline. Deliberately boring."""

from dataclasses import dataclass

import numpy as np

from . import layout, rs
from .payload import build_envelope, ENVELOPE_OVERHEAD

PAD_BITS = (0, 0, 0, 1, 1)  # SPEC 5.2 — always exactly these 5 bits


@dataclass
class EncodeResult:
    matrix: np.ndarray  # SxS palette indices [y, x]
    version: int
    ecc: str
    mask: int
    scores: tuple[int, int, int, int]  # per-mask scores, for the curious


def pick_version(payload_len: int, ecc: str) -> int:
    """Smallest version whose gross capacity fits the envelope."""
    for v in layout.VERSIONS:
        if payload_len <= rs.gross_payload(v, ecc):
            return v
    raise ValueError(
        f"payload of {payload_len} bytes (envelope included) exceeds V4@{ecc} "
        f"capacity {rs.gross_payload(4, ecc)}"
    )


def codewords_to_symbols(codewords: bytes, data_modules: int) -> list[int]:
    """Serialize codewords MSB-first, append pad bits 0 0 0 1 1, chop into 3-bit symbols."""
    bits: list[int] = []
    for byte in codewords:
        for i in range(7, -1, -1):
            bits.append((byte >> i) & 1)
    bits.extend(PAD_BITS)
    assert len(bits) == 3 * data_modules, (len(bits), data_modules)
    return [
        (bits[3 * k] << 2) | (bits[3 * k + 1] << 1) | bits[3 * k + 2]
        for k in range(data_modules)
    ]


def _paint_candidate(version: int, ecc: str, mask: int,
                     path: list[tuple[int, int]], symbols: list[int]) -> np.ndarray:
    """Complete candidate symbol: function patterns + that mask's format word
    + masked data region (SPEC 5.3 scoring requires completeness)."""
    word = layout.build_format_word(version, ecc, mask)
    m = layout.paint_function_patterns(version, word)
    xor = layout.MASK_XOR[mask]
    for k, (x, y) in enumerate(path):
        value = symbols[k]
        if layout.mask_condition(mask, x, y):
            value ^= xor
        m[y, x] = value
    return m


def encode(body: bytes | str, ptype: int = 0, version: int | None = None,
           ecc: str = "M") -> EncodeResult:
    """Encode a payload body into a PRISM-8 module matrix."""
    if isinstance(body, str):
        body = body.encode("utf-8")
    if ecc not in layout.ECC_LEVELS:
        raise ValueError(f"invalid ecc {ecc!r}")

    # 1. payload envelope
    envelope = build_envelope(ptype, body)
    if version is None:
        version = pick_version(len(envelope), ecc)

    # 2. fill, block-split, RS parity, interleave
    filled = rs.fill_payload(envelope, version, ecc)
    stream = rs.encode_codewords(filled, version, ecc)

    # 3. bitstream -> 3-bit module symbols
    d = layout.data_module_count(version)
    symbols = codewords_to_symbols(stream, d)

    # 4-5. paint all four complete candidates, score, pick lowest (ties -> lowest index)
    path = layout.placement_path(version)
    best_mask, best_score, best_matrix = -1, None, None
    scores = []
    for mask in range(4):
        candidate = _paint_candidate(version, ecc, mask, path, symbols)
        score = layout.score_symbol(candidate, version)
        scores.append(score)
        if best_score is None or score < best_score:
            best_mask, best_score, best_matrix = mask, score, candidate

    return EncodeResult(
        matrix=best_matrix, version=version, ecc=ecc,
        mask=best_mask, scores=tuple(scores),
    )
