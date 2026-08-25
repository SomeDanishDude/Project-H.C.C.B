"""Run the full M3 screenshot battery and print the per-axis success matrix.

Usage: python tools/screenshot_battery.py [results.json]
"""

import json
import sys
import time

from prism8.battery import run, summarize


def main() -> int:
    t0 = time.perf_counter()
    results = run()
    summary = summarize(results)
    elapsed = time.perf_counter() - t0

    print(f"cells: {summary['cells']}  passed: {summary['passed']}  "
          f"rate: {summary['rate']:.2%}  wrong: {summary['wrong_decodes']}  "
          f"({elapsed:.1f}s)")
    for axis in ("by_factor", "by_method", "by_photo", "by_version"):
        print(f"  {axis}: {summary[axis]}")
    for f in summary["failures"]:
        print(f"  FAIL V{f['version']}@{f['ecc']} x{f['factor']} {f['method']}/{f['photo']} "
              f"pitch={f['pitch']} reason={f['reason']}")

    if len(sys.argv) > 1:
        import os
        parent = os.path.dirname(sys.argv[1])
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(sys.argv[1], "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
        print(f"wrote {sys.argv[1]}")

    gate = summary["rate"] >= 0.99 and summary["wrong_decodes"] == 0
    print("GATE:", "PASS (>=99%, zero wrong decodes)" if gate else "FAIL")
    return 0 if gate else 1


if __name__ == "__main__":
    sys.exit(main())
