"""Generate spec/constants.json — the single source of truth consumed by
core-py and core-ts (SPEC / project description 9.2).

The coordinate formulas in prism8.layout remain the source of truth for the
function region; the bitmaps emitted here are generated cross-check data.

Usage: python tools/gen_constants.py [output_path]
"""

import json
import sys
from pathlib import Path

from prism8 import layout, rs
from prism8.palette import PALETTE_HEX
from prism8.payload import crc16
from prism8.encode import PAD_BITS


def region_bitmap_hex(version: int) -> list[str]:
    """Each row as a hex string, MSB = x=0, padded to a whole number of nibbles."""
    region = layout.function_region(version)
    s = layout.side(version)
    width = (s + 3) // 4  # hex chars per row
    rows = []
    for y in range(s):
        value = 0
        for x in range(s):
            value = (value << 1) | int(region[y, x])
        value <<= (width * 4 - s)  # left-align: MSB of the hex string is x=0
        rows.append(f"{value:0{width}x}")
    return rows


def main(out_path: str) -> None:
    rs_vector_data = bytes(range(16))
    rs_vector_parity = rs.rs_parity(rs_vector_data, 10)

    constants = {
        "spec_version": "1.0",
        "palette_hex": PALETTE_HEX,
        "bit_order": {"module_bits": "R,G,B (R = MSB)", "streams": "MSB-first",
                      "multibyte_integers": "little-endian"},
        "versions": {
            str(v): {
                "side": layout.side(v),
                "data_modules": layout.data_module_count(v),
                "codewords": rs.CODEWORDS[v],
                "slack_bits": 3 * layout.data_module_count(v) - 8 * rs.CODEWORDS[v],
                "blocks": len(rs.block_structure(v, "M")),
            } for v in layout.VERSIONS
        },
        "ecc": {
            e: {
                str(v): {
                    "total_parity": rs.TOTAL_PARITY[v][e],
                    "gross_payload": rs.gross_payload(v, e),
                    "data_per_block": [d for d, _ in rs.block_structure(v, e)],
                    "parity_per_block": [p for _, p in rs.block_structure(v, e)],
                } for v in layout.VERSIONS
            } for e in layout.ECC_LEVELS
        },
        "format_word": {
            "layout": "b7..b5 version, b4..b3 ecc, b2..b1 mask, b0 even-parity",
            "ecc_bits": {"L": 0, "M": 1, "H": 2},
            "copies": 3,
            "vote": "per-bit majority of 3 copies",
        },
        "masks": {
            "conditions": ["never", "(x+y) % 2 == 0", "y % 2 == 0", "x % 2 == 0"],
            "xor_values": list(layout.MASK_XOR),
            "tie_break": "lowest score, ties to lowest mask index",
            "scoring": {
                "note": "SPEC 5.3 (amendment A11). Data modules only — function "
                        "patterns are identical across all four candidates and "
                        "must not be scored.",
                "region": "data modules only",
                "run_min": layout.RUN_MIN,
                "run_weight": "L - 2 per maximal same-colour run of length L >= run_min",
                "block": "2x2",
                "block_weight": layout.BLOCK_WEIGHT,
                "skew_tolerance_divisor": layout.SKEW_TOLERANCE_DIV,
                "skew_weight": "max(0, |2*high_c - D| - D // skew_tolerance_divisor), "
                               "summed over channels R, G, B",
            },
        },
        "pad_bits": list(PAD_BITS),
        "fill_bytes": [236, 17],
        "rs": {
            "field_polynomial": 0x11D,
            "alpha": 2,
            "fcr": 0,
            "structure": "systematic, data first",
            "block_index_base": 0,
            "test_vector": {
                "note": "parity for RSCodec(10, fcr=0, prim=0x11D, generator=2)",
                "data": rs_vector_data.hex(),
                "parity": rs_vector_parity.hex(),
            },
        },
        "crc16": {
            "name": "CRC-16/CCITT-FALSE",
            "polynomial": 0x1021,
            "init": 0xFFFF,
            "reflect_in": False,
            "reflect_out": False,
            "xor_out": 0x0000,
            "stored": "little-endian",
            "test_vector": {"input_ascii": "123456789", "crc": crc16(b"123456789")},
        },
        "envelope": {
            "magic": "5038",
            "fmt_ver": 1,
            "overhead_bytes": 8,
            "types": {"0": "utf-8 text", "1": "url", "2": "wifi",
                      "3": "reserved-undefined", "4": "raw bytes", "5": "reserved-undefined"},
        },
        "quiet_zone_min_modules": 2,
        "decoder_tunables": {
            "calibration_fallback_separation_factor": 2.0,
            "calibration_min_separation": 30.0,
            "saturation_ceiling": 250,
            "saturation_low_margin": 30,
            "timing_score_min": 0.80,
            "ring_score_min": 0.85,
            "gain_min_range": 20.0,
            "gray_spread_max": 20.0,
            "gray_min_gap": 10.0,
            "gray_luma_order": [0, 1, 4, 5, 2, 3, 6, 7],
            "gray_print_levels": [0, 61, 88, 115, 142, 169, 196, 255],
            "adaptive_threshold_bias": 8,
            "adaptive_threshold_window_div": 8,
            "pixel_snap": "floor(x + 0.5) — half-up, matches Kotlin Math.round",
            "note": "lab-tunable decoder behavior, not symbology (SPEC 8 stages 2/5/8)",
        },
        "function_region_bitmaps": {
            "note": "generated cross-check; row-wise hex, MSB of each row string is x=0",
            "rows": {str(v): region_bitmap_hex(v) for v in layout.VERSIONS},
        },
    }

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(constants, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "../spec/constants.json")
