"""Export the M6 parity-gate data for core-kt (project description 10.4).

1. rs_differential.txt — corrupted RS blocks with reedsolo's exact outcome
   (corrected hex or FAIL). The Kotlin decoder must reproduce every line.
2. scenes/scene-NN/ — battery scenes as lossless PNG + the Python chain's
   exact outputs (matrix, payload, flags). Kotlin must produce bit-identical
   matrices and payloads from byte-identical RGB input.

Usage: python tools/gen_parity.py ../core-kt/src/test/resources
"""

import os
import random
import sys

from PIL import Image

from prism8 import rs, encode
from prism8.payload import TYPE_TEXT
from prism8.photo import decode_photo
from prism8.photo_battery import Cell, render_cell, ECC_FOR_BASE


def gen_rs_differential(path: str) -> None:
    rng = random.Random(20260819)
    lines = []
    configs = [(v, e) for v in (1, 2, 3, 4) for e in ("L", "M", "H")]
    for v, e in configs:
        d_len, p_len = rs.block_structure(v, e)[0]
        for corrupt in (0, 1, p_len // 4, p_len // 2, p_len // 2 + 2, p_len):
            data = bytes(rng.randrange(256) for _ in range(d_len))
            block = bytearray(data + rs.rs_parity(data, p_len))
            positions = rng.sample(range(len(block)), min(corrupt, len(block)))
            for pos in positions:
                block[pos] ^= rng.randrange(1, 256)
            try:
                out = rs.rs_decode_block(bytes(block), p_len, 0).hex()
            except rs.RSBlockError:
                out = "FAIL"
            lines.append(f"{d_len} {p_len} {bytes(block).hex()} {out}")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {path} ({len(lines)} cases)")


SCENES = [
    Cell(1, "M", "parity", "clean", angle=0, jit=0.0),
    Cell(1, "M", "parity", "rot35", angle=35, jit=0.03),
    Cell(2, "H", "parity", "rot180", angle=180, jit=0.02),
    Cell(2, "H", "parity", "combined", angle=25, jit=0.05, blur=1.0,
         cast="tungsten", noise=4),
    Cell(3, "M", "parity", "keystone", keystone=0.80),
    Cell(3, "M", "parity", "gradient", gradient=0.20),
    Cell(4, "L", "parity", "small", size_px=300),
    Cell(4, "L", "parity", "jpeg", jpeg_q=70),
    Cell(1, "M", "parity", "fallback", blue_atten=0.08),   # exercises 2-means
    Cell(2, "H", "parity", "moire", moire=0.30),
    Cell(3, "M", "parity", "glarepatch", glare="patch"),
    Cell(4, "L", "parity", "rot90", angle=90, jit=0.02),
    Cell(1, "M", "parity", "lowlight-fail", brightness=0.35, noise=18),  # may fail
    Cell(2, "H", "parity", "darkbg-fail", bg=80),                        # fails
    Cell(2, "H", "parity", "grayprint", grayprint="bayer"),  # grayscale mode
    Cell(3, "M", "parity", "grayprint-fs", grayprint="fs"),
    Cell(2, "H", "parity", "grayprint-cast", grayprint="bayer",
         cast="tungsten"),  # exercises the white-balance path in gray mode
]


def gen_scenes(root: str) -> None:
    for i, cell in enumerate(SCENES):
        body = f"Parity scene {i:02d} V{cell.version}@{cell.ecc} {cell.level}".encode()
        matrix = encode(body, TYPE_TEXT, version=cell.version, ecc=cell.ecc).matrix
        img = render_cell(matrix, cell)
        result, trace = decode_photo(img)

        d = os.path.join(root, "scenes", f"scene-{i:02d}")
        os.makedirs(d, exist_ok=True)
        Image.fromarray(img).save(os.path.join(d, "scene.png"))

        def write(name, text):
            with open(os.path.join(d, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")

        if result.ok:
            write("expected.txt", "OK " + (result.reason or "-"))
            write("payload.hex", result.body.hex())
            write("flags.txt", ",".join(result.flags) if result.flags else "-")
            write("matrix.txt", "\n".join(
                "".join(str(int(c)) for c in row) for row in trace.matrix))
        else:
            write("expected.txt", f"FAIL {result.reason}")
        print(f"scene-{i:02d} {cell.level}: "
              f"{'OK' if result.ok else 'FAIL ' + str(result.reason)}")


if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "../core-kt/src/test/resources"
    os.makedirs(root, exist_ok=True)
    gen_rs_differential(os.path.join(root, "rs_differential.txt"))
    gen_scenes(root)
