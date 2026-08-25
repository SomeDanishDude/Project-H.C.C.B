"""Run the full M4 synthetic distortion battery and print the per-axis matrix.

Usage: python tools/photo_battery.py [results.json]
"""

import json
import os
import sys
import time

from prism8.photo_battery import run, summarize


def main() -> int:
    t0 = time.perf_counter()
    summary = summarize(run())
    elapsed = time.perf_counter() - t0

    print(f"cells: {summary['cells']}  passed: {summary['passed']}  "
          f"rate: {summary['rate']:.2%}  wrong: {summary['wrong_decodes']}  ({elapsed:.1f}s)")
    print(f"  by_axis: {summary['by_axis']}")
    print(f"  by_version: {summary['by_version']}")
    for f in summary["failures"]:
        print(f"  FAIL {f['key']}  stage={f['stage']} reason={f['reason']}")

    if len(sys.argv) > 1:
        parent = os.path.dirname(sys.argv[1])
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(sys.argv[1], "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
        print(f"wrote {sys.argv[1]}")

    gate = summary["rate"] >= 0.95 and summary["wrong_decodes"] == 0
    print("GATE:", "PASS (>=95%, zero wrong decodes)" if gate else "FAIL")
    return 0 if gate else 1


if __name__ == "__main__":
    sys.exit(main())
