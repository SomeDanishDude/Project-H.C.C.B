"""Generate spec/test-vectors/ — golden files at every encode-path stage boundary
(project description 9.2): payload bytes -> filled codewords -> post-interleave
stream -> module-index stream -> masked symbol matrix.

core-ts asserts these so an interop mismatch localizes to a stage.

Usage: python tools/gen_vectors.py [output_dir]
"""

import json
import sys
from pathlib import Path

from prism8 import layout, rs
from prism8.encode import encode, codewords_to_symbols
from prism8.payload import build_envelope, TYPE_TEXT

CONFIGS = [(1, "M"), (2, "H"), (4, "L")]


def generate(config_dir: Path, version: int, ecc: str) -> None:
    body = f"PRISM-8 golden vector V{version}@{ecc} — fixed forever.".encode()

    envelope = build_envelope(TYPE_TEXT, body)
    filled = rs.fill_payload(envelope, version, ecc)
    stream = rs.encode_codewords(filled, version, ecc)
    symbols = codewords_to_symbols(stream, layout.data_module_count(version))
    result = encode(body, TYPE_TEXT, version=version, ecc=ecc)

    config_dir.mkdir(parents=True, exist_ok=True)

    def write(name: str, text: str) -> None:
        (config_dir / name).write_text(text + "\n", encoding="utf-8", newline="\n")

    write("payload.hex", envelope.hex())
    write("filled.hex", filled.hex())
    write("interleaved.hex", stream.hex())
    write("modules.txt", "".join(str(v) for v in symbols))
    write("matrix.txt", "\n".join(
        "".join(str(int(c)) for c in row) for row in result.matrix
    ))
    write("meta.json", json.dumps({
        "version": version, "ecc": ecc, "body_utf8": body.decode(),
        "chosen_mask": result.mask, "mask_scores": list(result.scores),
        "stages": {
            "payload.hex": "envelope bytes (magic..crc16)",
            "filled.hex": "envelope + 0xEC/0x11 fill to gross capacity",
            "interleaved.hex": "post-RS interleaved codeword stream",
            "modules.txt": "pre-mask 3-bit module symbols along the placement path",
            "matrix.txt": "final masked symbol, rows of palette indices",
        },
    }, indent=2))


def main(out_dir: str) -> None:
    root = Path(out_dir)
    for version, ecc in CONFIGS:
        generate(root / f"v{version}-{ecc}", version, ecc)
        print(f"wrote {root / f'v{version}-{ecc}'}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "../spec/test-vectors")
