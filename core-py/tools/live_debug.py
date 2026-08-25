"""Live webcam debug harness (SPEC section 8, desktop lab).

Point a webcam at a phone or print. Number keys 1-7 toggle the debug views,
's' saves the current frame to the corpus (every bug becomes a regression test
on the spot), ESC quits. cv2 is capture + display only — the decode is the
same spec-path chain the battery gates.

Usage:
  python tools/live_debug.py                # default camera
  python tools/live_debug.py --camera 1
  python tools/live_debug.py --image photo.jpg   # single-shot on a file
"""

import argparse
import os
import time

import cv2
import numpy as np

from prism8.photo import decode_photo
from prism8.debugviz import ALL_VIEWS

CORPUS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "assets", "corpus")
VIEW_KEYS = {ord(str(i + 1)): name for i, name in enumerate(ALL_VIEWS)}


def show(name: str, view: np.ndarray | None) -> None:
    if view is not None:
        cv2.imshow(name, cv2.cvtColor(view, cv2.COLOR_RGB2BGR))


def run_image(path: str) -> None:
    img = cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB)
    result, trace = decode_photo(img)
    print("ok:", result.ok, "reason:", result.reason, "stage:", trace.fail_stage)
    if result.text:
        print(result.text)
    for name, fn in ALL_VIEWS.items():
        show(name, fn(trace))
    print("any key to close")
    cv2.waitKey(0)


def run_camera(index: int) -> None:
    cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        raise SystemExit(f"camera {index} did not open")
    active = {"1-flattened", "3-corners"}
    os.makedirs(CORPUS_DIR, exist_ok=True)
    print("keys: 1-7 toggle views · s save frame to corpus · ESC quit")
    while True:
        ok, frame_bgr = cap.read()
        if not ok:
            continue
        frame = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        result, trace = decode_photo(frame)

        hud = frame_bgr.copy()
        status = (f"OK: {result.text[:40]!r}" if result.ok and result.text
                  else f"{result.reason} @ {trace.fail_stage}" if not result.ok
                  else "ok (binary payload)")
        cv2.putText(hud, status, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    (0, 255, 0) if result.ok else (0, 0, 255), 2)
        cv2.imshow("prism8 live", hud)
        for name in list(active):
            show(name, ALL_VIEWS[name](trace))

        key = cv2.waitKey(1) & 0xFF
        if key == 27:
            break
        if key == ord("s"):
            path = os.path.join(CORPUS_DIR, f"frame-{int(time.time())}.png")
            cv2.imwrite(path, frame_bgr)
            print("saved", path)
        if key in VIEW_KEYS:
            name = VIEW_KEYS[key]
            if name in active:
                active.discard(name)
                cv2.destroyWindow(name)
            else:
                active.add(name)
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--image", default=None)
    args = ap.parse_args()
    if args.image:
        run_image(args.image)
    else:
        run_camera(args.camera)
