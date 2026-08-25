# PRISM-8 (Project H.C.C.B)

A personal 8-color 2D barcode: **3 bits per module** from the 8 corners of the RGB cube,
~2–3× QR's data density at the same size, decoded entirely client-side. No server, no
account, no expiry. See [Master-PRISM-8_Project_Description.md](Master-PRISM-8_Project_Description.md)
for the full project description; [spec/SPEC.md](spec/SPEC.md) is the frozen symbology spec (v1.0).

## Layout

```
spec/                SPEC.md (the law) · constants.json (single source of truth) · test-vectors/
core-py/             Python reference implementation (Phase A lab)
  prism8/            palette, layout, rs, payload, encode, decode, render, cli
  tools/             gen_constants.py, gen_vectors.py
  tests/             pytest suite (round-trip matrix, failure taxonomy, spec-sync guards)
core-kt/             Kotlin port for Android (M6 — not started)
android/             Android app, CameraX + decode loop (M7 — not started)
web/                 PARKED — pre-pivot browser walking skeleton, kept for reference only
assets/              samples, real-photo corpus (grows from M4)
```

## Quick start (Windows)

```
.venv\Scripts\prism8 encode "hello world" -e M -o out.png
.venv\Scripts\prism8 decode out.png
.venv\Scripts\prism8 capacity
```

Run the tests:

```
.venv\Scripts\python -m pytest core-py/tests -q
```

Regenerate the derived spec artifacts after any deliberate spec amendment:

```
cd core-py
..\.venv\Scripts\python tools\gen_constants.py ..\spec\constants.json
..\.venv\Scripts\python tools\gen_vectors.py ..\spec\test-vectors
```

## Milestone status

| Milestone | Status |
|---|---|
| M0 — Spec freeze (`spec/SPEC.md` v1.0) | **done** |
| M1 — Encoder (PNG/SVG, all versions/ECC, mask scoring, deterministic) | **done** |
| M2 — Perfect-image decode (100% round-trip matrix) | **done** |
| M3 — Screenshot decode (132-cell battery, 100%, zero wrong) | **done** |
| ~~M3½ — Web walking skeleton~~ | **cut 2026-08-19** — project retargeted to native Android |
| M4 — Angled photo decode (the swamp) | **synthetic gate passed + adversarially hardened** (188-cell §10.2 battery: 100% of gating cells, zero wrong decodes in ~1,150 red-team decodes) — real-photo corpus pending your camera |
| M5 — Print + bad light | — |
| M6 — Kotlin port (was: TS port) | **done** — §10.4 parity gate passed: 14 scenes bit-identical to Python, 72/72 RS differential cases match reedsolo |
| M7 — Android app | **v0.2.0 shipped** (`prism8-v0.2.0-debug.apk`) — Scan with AR debug overlay + Create screens; first real-camera decode confirmed by the owner 2026-08-19; acceptance (family member decodes unassisted) pending |
| Bonus — grayscale (B/W print) mode | **done** — nearest-prototype luma classification; a symbol printed on a B/W laser printer decodes, flagged `grayscale`; 12/12 battery cells, parity-gated in both cores |

Build the APK:

```
cd android
C:\Gradle\gradle-8.10.2\bin\gradle :app:assembleDebug
```

(JDK 17 at `C:\Program Files\Eclipse Adoptium\jdk-17.0.20.8-hotspot`, SDK at `C:\Android` —
both installed 2026-08-19. Kotlin core tests: `gradle :core:test`.)

**Direction change (2026-08-19):** the shipping product is a native **Android app**, not a
web PWA. All iOS/in-app-browser work is out of scope. The Python lab (M4/M5), the spec, the
golden vectors, and the reference-numerics determinism rules are unaffected — they were built
to make the port target swappable. `web/` is parked, not deleted; remove it whenever.

## Spec debt (needs a deliberate SPEC v1.1 amendment — owner's call)

1. The SPEC 8 failure taxonomy is incomplete: the payload layer emits reasons outside the
   closed set (`bad magic`, `envelope truncated`, `unsupported payload-format version`, the
   wifi-body reasons), and stage-6 fourth-corner failures reuse `no finder triad` (only
   `trace.fail_stage` disambiguates). Either amend the taxonomy or pin a remapping before
   the Kotlin port freezes strings.
2. `RS block <n> unrecoverable` uses a 0-based n — pinned in `constants.json`
   (`rs.block_index_base`), spec is silent.
3. Field note: `version mismatch` is also the user-visible symptom of a too-dark/too-noisy
   photo (timing walk drowns before version logic is reached) — consider a dedicated reason.
4. V4@L guidance: under kitchen-table conditions its margin collapses first (needs ≥ ~7 px/module
   or ECC H). Recommend documenting V4@L as screen-to-screen only.
