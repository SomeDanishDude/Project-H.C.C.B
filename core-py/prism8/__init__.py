"""PRISM-8 — a personal 8-color 2D barcode. Reference implementation (SPEC v1.0)."""

SPEC_VERSION = "1.0"

from .palette import PALETTE_RGB, PALETTE_HEX, index_to_rgb, rgb_to_index
from .encode import encode, EncodeResult
from .decode import decode_matrix, decode_image, DecodeResult
from .payload import (
    TYPE_TEXT, TYPE_URL, TYPE_WIFI, TYPE_CONTACT, TYPE_BYTES, TYPE_ENCRYPTED,
    build_envelope, parse_envelope, crc16, build_wifi_body, parse_wifi_body,
)

__all__ = [
    "SPEC_VERSION",
    "PALETTE_RGB", "PALETTE_HEX", "index_to_rgb", "rgb_to_index",
    "encode", "EncodeResult",
    "decode_matrix", "decode_image", "DecodeResult",
    "TYPE_TEXT", "TYPE_URL", "TYPE_WIFI", "TYPE_CONTACT", "TYPE_BYTES", "TYPE_ENCRYPTED",
    "build_envelope", "parse_envelope", "crc16", "build_wifi_body", "parse_wifi_body",
]
