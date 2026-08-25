# PRISM-8 — a personal 8-color 2D barcode

**Project description · Symbology spec v0.1 (draft) · App stack · Roadmap**

Status: pre-M0. Every number marked **≈** is a working estimate, to be frozen at milestone M0. This document is the master reference; when code and document disagree, the document wins until deliberately amended.

---

## 1. What this is

A homemade 2D barcode format ("symbology") that encodes **3 bits per module** using the 8 corner colors of the RGB cube, instead of QR's 1 bit per black/white module. Result: roughly **2–3× the data density of a QR code at the same physical size**, and a code that looks like a small piece of generative rainbow art rather than an insurance form.

It is encoded and decoded by our own software: a Python desktop lab for development, and a web app (PWA) as the shipping product that friends and family open from a link — no app store, no account, no server round-trips to decode. The code on the paper or screen is self-contained and will still mean something in 20 years, regardless of whether any company, server, or hobbyist-motivation-level survives.

Primary use cases: sharing links, Wi-Fi credentials, contact cards, short notes, and small secrets between our own devices — screen-to-screen first, print second.

---

## 2. Design principles

1. **Self-contained forever (the anti–Microsoft-Tag clause).** The symbol encodes the actual payload, never an ID that a server resolves. Nothing in this system phones home. A printed PRISM-8 outlives every backend because there is no backend.
2. **Luminance first, color second.** Everything needed to *find* and *orient* the code (finders, timing, format info) is black/white and readable from brightness alone. Color is only trusted *after* the calibration patch has been read. The decoder bootstraps from the most reliable channel to the least.
3. **The decoder is the project.** Encoding is an afternoon; decoding a crumpled, badly lit photo is the actual work. Every design decision is judged by whether it makes the decoder's life easier.
4. **Debug visibility is a feature, not a garnish.** The AR overlay / debug views are first-class deliverables. A failure we can't see is a failure we can't fix.
5. **The spec is law and versioned.** `SPEC.md` gets a version number. Encoder and decoder implement a spec version; they never freelance.

---

## 3. Goals and non-goals

**Goals**

- Family and friends can decode a code by opening a web link on any modern phone. No install, no account.
- Screen-to-screen transfer is the first-class path (phone showing code → phone scanning code).
- Printed codes work on ordinary home printers under ordinary indoor lighting.
- Payloads up to roughly half a kilobyte to a kilobyte — links, Wi-Fi, contacts, notes.
- The codes are genuinely nice to look at.
- We understand every byte and every pixel of the pipeline. This is as much a learning project as a product.

**Non-goals**

- Competing with QR adoption. QR won; we're building a boutique format for our own ecosystem, on purpose.
- Large file transfer (photos, video). Wrong tool; see stretch goals for the animated mode if the itch persists.
- Industrial robustness (motion conveyor scanning, extreme range, laser etching). Not our life.
- Standardization, ISO anything, or convincing anyone else to implement it.

---

## 4. Name

Working title: **PRISM-8**. Alternative candidates for the eventual bikeshedding session: *Prism*, *Kaleido*, *Octa*, *Regnbue* (for the Danish contingent). Naming is explicitly deferred; shipping under the working title is allowed and even encouraged.

---

## 5. Symbology specification (v0.1 draft)

### 5.1 Module and palette

The atomic unit is a **module**: one square cell carrying one of 8 colors, i.e. **3 bits**.

The palette is the 8 corners of the RGB cube. Each channel is either fully on or fully off, so classification is **three independent binary decisions** (is R high? is G high? is B high?) rather than one 8-way nearest-color problem.

| Index | Bits (R G B) | Color   | Hex       |
|------:|:------------:|---------|-----------|
| 0     | 0 0 0        | Black   | `#000000` |
| 1     | 0 0 1        | Blue    | `#0000FF` |
| 2     | 0 1 0        | Green   | `#00FF00` |
| 3     | 0 1 1        | Cyan    | `#00FFFF` |
| 4     | 1 0 0        | Red     | `#FF0000` |
| 5     | 1 0 1        | Magenta | `#FF00FF` |
| 6     | 1 1 0        | Yellow  | `#FFFF00` |
| 7     | 1 1 1        | White   | `#FFFFFF` |

Bit order: **R is the most significant bit, B the least.** Rationale: blue is the noisiest camera channel and the most likely to flip; placing it in the LSB means a blue misread corrupts the "smallest" amount of numeric structure. (Mostly a tidiness argument — Reed-Solomon treats all corruption equally — but tidiness is free.)

### 5.2 Versions and capacity

Symbol side length in modules: **S(v) = 21 + 8·v**

| Version | Size (modules) | Data modules ≈ | Raw bytes ≈ | Payload @ L ≈ | @ M ≈ | @ H ≈ |
|--------:|:--------------:|---------------:|------------:|--------------:|------:|------:|
| V1      | 29 × 29        | 550            | 206         | 180           | 154   | 124   |
| V2      | 37 × 37        | 1,060          | 397         | 347           | 297   | 238   |
| V3      | 45 × 45        | 1,700          | 637         | 557           | 478   | 382   |
| V4      | 53 × 53        | 2,470          | 926         | 810           | 694   | 555   |

Error-correction levels (fraction of codewords that are RS parity):

- **L** ≈ 12.5% parity — pristine screen-to-screen only
- **M** ≈ 25% parity — the default
- **H** ≈ 40% parity — print, bad light, chaos, logo-in-the-middle ambitions

For scale: a QR code at 29×29 tops out somewhere around 50–70 bytes depending on ECC level. All numbers above are back-of-envelope pending M0 spec freeze; treat as targets, not law.

### 5.3 Symbol anatomy

```
┌───────────────────────────────┐
│ ▣ ▣ ▣            ▣ ▣ ▣        │   ▣▣▣  = finder patterns (7×7, B/W)
│ ▣   ▣  ─timing─  ▣   ▣        │          top-left, top-right, bottom-left
│ ▣ ▣ ▣            ▣ ▣ ▣        │
│  f│                           │   f    = format strip (B/W, duplicated)
│   t                           │   t    = timing lines (row 6 / col 6)
│   i     data region           │
│   m    (8-color modules)      │   ▒▒   = calibration patch, bottom-right
│   e                           │          (all 8 palette colors + white border)
│ ▣ ▣ ▣                         │
│ ▣   ▣                  ▒ ▒    │   Quiet zone: ≥ 2 modules of white
│ ▣ ▣ ▣                  ▒ ▒    │   around everything. Non-negotiable.
└───────────────────────────────┘
```

**Finder patterns.** Three 7×7 concentric black/white bullseyes in the top-left, top-right, and bottom-left corners, identical in construction to QR's: any scanline through the center crosses dark:light:dark:light:dark in a **1:1:3:1:1** ratio. We keep this exact ratio because it is the entire detection trick — rare in natural images, cheap to scan for, orientation-free. Finders are strictly black/white so they are findable before any color knowledge exists (Principle 2). Each finder is wrapped in a 1-module white **separator** on its inner sides.

**Orientation.** As in QR, the corner *lacking* a finder defines orientation. In our case that corner isn't empty — it hosts the calibration patch, whose known internal color order acts as an orientation checksum on top.

**Calibration patch.** A 4×2 block in the bottom-right corner containing all 8 palette colors in index order (0–3 top row, 4–7 bottom row), wrapped in a 1-module white border. It does triple duty:

1. **Orientation confirmation** (the color order is asymmetric),
2. **White balance reference** — the decoder learns what *this camera under this lighting* renders each palette color as,
3. **Per-channel threshold source** — R/G/B high–low midpoints are derived from the patch, not from hardcoded constants.

This patch is the difference between a demo and a product. Warm kitchen light, cheap sensors, aggressive auto-white-balance: the patch absorbs all of it.

**Timing lines.** Row 6 and column 6 (0-indexed), alternating black/white between the finders. They tell the decoder the module pitch and provide grid-drift correction for the homography.

**Format strip.** An 8-bit word: `version(3) | ecc_level(2) | mask_id(2) | parity(1)`. Encoded in **black/white modules only** (black = 1), repeated 3× for majority voting, and placed in two copies along the top-left finder's separator edges (mirroring QR's redundancy idea). Critically: the format strip is readable from luminance alone, *before* color calibration — the decoder must know the version and mask before it can even locate the calibration patch precisely.

**Quiet zone.** Minimum 2 modules of white around the entire symbol. Not decorative. Renderers include it; documentation shouts about it; cropping it is the classic self-inflicted wound.

### 5.4 Data placement, masking, interleaving

**Placement path.** Data modules are written along a row-serpentine path (left→right, then right→left on the next row, etc.) across the data region, skipping all function zones (finders, separators, timing, format, calibration). Since we own both encoder and decoder, we choose the simplest path that is easy to enumerate identically in two languages.

**Bit packing.** Each module contributes 3 bits (R,G,B order). The serpentine stream of 3-bit symbols is concatenated into a bitstream, then chopped into **8-bit codewords** for Reed-Solomon. Trailing slack is padded with the repeating pattern `0b000 0b111 …` (alternating black/white — has the side benefit of not creating color flats).

**Masking.** Before painting, data modules are XORed with a mask to break up large same-color regions and accidental finder-lookalikes. Four masks, 2-bit ID in the format strip:

| Mask | Condition (module x,y)  | XOR value |
|-----:|-------------------------|-----------|
| m0   | never                   | `000`     |
| m1   | (x + y) even            | `111`     |
| m2   | y even                  | `111`     |
| m3   | (x + y) even            | `101`     |

The encoder renders all four, scores each with a simple penalty (longest same-color run + count of ≥3×3 single-color blocks), and picks the lowest. Nothing fancier is warranted at our scale.

**Interleaving.** Codewords are split into RS blocks (see 5.5) and interleaved round-robin, so a localized smudge or glare spot distributes its damage across blocks instead of concentrating it in one.

### 5.5 Error correction

**Reed-Solomon over GF(256)**, generator polynomial `0x11D` — the same field as QR, chosen deliberately so that reference implementations, tutorials, and test vectors are abundant. Parity fraction per level as in 5.2. Block size caps at 255 codewords (GF(256) limit); larger symbols split into multiple interleaved blocks.

**Belt and braces:** the payload carries a CRC-16 (see 5.6). At extreme corruption, RS can occasionally "correct" its way to a confidently wrong answer; the CRC is the tripwire that turns a silent wrong decode into a clean failure.

### 5.6 Payload format

```
magic      2 bytes   0x50 0x38  ("P8")
fmt_ver    1 byte    payload-format version (currently 0x01)
type       1 byte    content type (table below)
length     2 bytes   body length, little-endian
body       n bytes
crc16      2 bytes   CRC-16/CCITT over fmt_ver..body
```

| Type | Meaning                | Body                                        |
|-----:|------------------------|---------------------------------------------|
| 0    | UTF-8 text             | raw text                                    |
| 1    | URL                    | UTF-8 URL (decoder offers "open")           |
| 2    | Wi-Fi credentials      | `ssid \x00 password \x00 auth_byte`         |
| 3    | Contact (vCard-lite)   | minimal key-value fields                    |
| 4    | Raw bytes              | arbitrary binary                            |
| 5    | Encrypted blob         | stretch goal — libsodium sealed box; family-gossip grade |

---

## 6. Encoder pipeline

Deliberately boring. In order:

1. Build payload (header + body + CRC-16).
2. Split into RS blocks per the chosen version/ECC level; compute parity; interleave codewords.
3. Serialize to a bitstream; pad; chop into 3-bit module symbols.
4. Lay out the symbol: paint function patterns, walk the serpentine path painting data modules.
5. Render all four masks; score; keep the winner; write mask ID + version + ECC into the format strip.
6. Emit **PNG** (integer module scale, e.g. 12–16 px/module, plus quiet zone) and **SVG** (for crisp printing at any size).

The encoder should be finishable in one to two evenings, and it will feel like the project is nearly done. It is not. See section 7.

---

## 7. Decoder pipeline

The project. Identical algorithm in the Python lab and the TS port; stages:

1. **Acquire** a frame; downscale to ≤ ~1080p on the long edge for speed.
2. **Luminance + adaptive threshold** (color is not yet trusted — Principle 2).
3. **Finder scan:** run-length scan rows and columns for the 1:1:3:1:1 ratio; cluster candidate centers; select triads forming a plausible right-angle geometry; reject impostors by size consistency.
4. **Corner refinement:** sub-pixel refine the three finder centers; estimate the fourth corner from the vector parallelogram; refine it against the calibration patch's white border.
5. **Homography** from the four corners via DLT (a small 8×8 linear solve — ~60 lines hand-rolled, no library required); optionally refine using timing-line crossings.
6. **Version detection:** count timing-line modules → symbol size.
7. **Format strip read** (luminance only): version cross-check, ECC level, mask ID — via 3× majority vote across both copies.
8. **Calibration:** sample the 8 patch cells; derive per-channel high/low references and midpoint thresholds for *this* frame.
9. **Module sampling:** for each grid cell, average a 3×3 pixel neighborhood at the cell **center** (never the edges — this is the chroma-subsampling defense); classify each channel against its threshold → 3 bits. Record per-module **confidence** = distance from threshold, per channel.
10. **Un-mask → de-interleave → RS decode per block → CRC check → parse payload.**
11. **Emit** result + the confidence map (feeds the debug heatmap and an auto-quality score).

Failure at any stage returns a structured reason ("no finder triad", "format vote split", "RS block 2 unrecoverable"), never a bare false. Structured failures are what make the debug suite useful and the field reports actionable.

---

## 8. Debug & AR suite

First-class deliverable (Principle 4). Views, in rough order of value:

1. **Flattened view** — the perspective-corrected, squared-up symbol (`warpPerspective` output). The single most useful window in the project.
2. **Sampling dots** — overlay on the flattened view showing the exact pixel each module was read from. Grid drift becomes visible instead of mysterious.
3. **Corner markers, color-coded** — distinct color per detected corner role ("this is what I think is top-left"). Orientation bugs go from baffling to obvious.
4. **Decoded-grid side-by-side** — the clean re-render of what was decoded next to the actual camera crop; wrong modules can be spotted by eye.
5. **Confidence heatmap** — per-module distance-to-threshold, green→red. Shows *where* and *why* it's failing (that desk-lamp shadow will light up red and explain everything).
6. **Channel isolation** — R, G, B binarized separately. This is where blue's suffering is displayed for public viewing.
7. **Finder-scan visualizer** — candidate run-length hits before clustering; for debugging stage 3.

Desktop: one `cv2.imshow` window per view, number keys 1–7 to toggle, live from a webcam pointed at a phone/print. Web: an overlay `<canvas>` on the camera feed plus a collapsible debug panel, gated behind a `?debug=1` query flag.

**Rule:** any failing camera frame can be saved to the test corpus with one keypress. Every bug becomes a regression test on the spot.

---

## 9. Architecture & app stack

### 9.1 Phase A — Python desktop lab (development home until M5)

- **Python 3.12**, venv or uv
- `opencv-python` (capture, warp, drawing), `numpy`, `reedsolo` (RS in ~zero effort), `pillow` (PNG/SVG emit), `click` (CLI), `pytest`
- CLI: `prism8 encode "text" -v 2 -e M -o out.png` · `prism8 decode photo.jpg --debug`
- `live_debug.py`: webcam harness with the numbered debug views

Iteration speed here is ~10× the browser. All algorithm development happens in the lab; the browser only receives finished, tested logic.

### 9.2 Single source of truth

All spec constants (palette hex values, version sizes, mask definitions, format-strip layout, RS parameters) live in **one `spec/constants.json`**, consumed by both the Python and TS implementations. Two hand-maintained copies of the same magic numbers is how ports rot.

### 9.3 Phase B — Web app / PWA (the shipping product)

- **Vite + TypeScript**; **Preact** (or plain TS) for the thin UI shell
- `core-ts/`: the encoder/decoder as a **dependency-free** TypeScript package — portable, testable, no framework contamination
- Camera: `getUserMedia({ video: { facingMode: "environment" } })` → hidden canvas → `getImageData` → decode loop in a **Web Worker** (UI stays at 60 fps)
- **No OpenCV.js.** It's ~8 MB and we need four primitives: adaptive threshold, run-length scan, DLT homography, bilinear sampling. All hand-rollable in a few hundred lines of typed-array TS, all educational. WASM remains an escape hatch if profiling ever demands it; it likely won't at 37×37.
- Reed-Solomon: a small GF(256) implementation (~200 lines) — port it from the Python side; writing the tables yourself is half the fun
- **PWA** via `vite-plugin-pwa`: installable to home screen, offline-capable. Encoder included in the web app too, so codes can be *made* on a phone — screen-to-screen needs nothing else.
- Hosting: GitHub Pages / Cloudflare Pages (free, static). **HTTPS is mandatory for camera access**; `localhost` is exempt during dev.
- Nice-to-haves where supported: torch and zoom via `MediaStreamTrack` capabilities; Web Share API for decoded payloads.

### 9.4 Repository layout

```
prism8/
├── spec/
│   ├── SPEC.md              # the law, versioned
│   └── constants.json       # single source of truth
├── core-py/
│   ├── prism8/              # palette, layout, encode, detect, warp, classify, rs, payload
│   ├── tools/               # cli.py, live_debug.py, torture_sheet.py
│   └── tests/               # golden/, synthetic/, test_roundtrip.py, ...
├── core-ts/                 # dependency-free port, mirrors core-py module-for-module
├── web/                     # Vite + Preact PWA shell
└── assets/                  # real-photo corpus, print sheets
```

---

## 10. Testing strategy

1. **Round-trip matrix:** every version × ECC level × randomized payloads, encode→decode in memory. Trivial and merciless.
2. **Synthetic distortion battery:** programmatic augmentations of clean renders — rotation (≤ 35°), perspective skew, Gaussian blur, sensor noise, JPEG compression, brightness/contrast shifts, simulated white-balance casts. CI gate (provisional): ≥ 95% decode at moderate settings, with a published success-matrix per distortion axis so regressions have coordinates.
3. **Real-photo corpus:** committed to `assets/`, grown continuously via the one-keypress rule (§8). Checklist coverage: steep angles, kitchen tungsten light, direct sunlight, glare on glossy screen, crumpled print, distance extremes.
4. **Cross-implementation parity:** the TS port must produce bit-identical decodes on the entire golden corpus before it is considered a port rather than a rewrite.
5. **Print torture sheet:** a generated PDF with codes at multiple physical sizes and ECC levels — print, photograph, feed the corpus.
---

## 11. Roadmap & milestones

Effort in "evenings" — honest estimates, not aspirations.

| Milestone | Deliverable | Acceptance criteria | Effort |
|-----------|-------------|---------------------|--------|
| **M0 — Spec freeze** | `SPEC.md` v1.0: every **≈** in this doc replaced by a decided number | Encoder and decoder can be written from the spec alone, without asking the author anything | 1 evening |
| **M1 — Encoder** | `prism8 encode` → valid PNG/SVG | Renders all versions/ECC levels; masks score & apply; output is deterministic | 1–2 evenings |
| **M2 — Perfect-image decode** | Decode our own PNG fed straight back in | 100% round-trip matrix pass | 2–3 evenings |
| **M3 — Screenshot decode** | Decode screen captures (scaled, resampled) | ≥ 99% on screenshot battery | 1–2 evenings |
| **M4 — Angled photo decode** | Homography + calibration + full CV chain | ≥ 90% on real-photo corpus at ≤ 35° angle, indoor light | **the swamp**: 1–3 weeks of evenings |
| **M5 — Print + bad light** | Robustness pass on paper | ≥ 85% on printed corpus, mixed lighting, ECC-H | second swamp, shorter |
| **M6 — TS port** | `core-ts` at parity | Bit-identical decodes on golden corpus vs Python | 3–5 evenings |
| **M7 — PWA ship** | Hosted web app, installable | A family member decodes a code unassisted, first try, on their own phone | 2–4 evenings |
| **M8+** | Stretch goals | — | open-ended |

M4 deserves its reputation. It is roughly the size of M1–M3 combined, it will not feel like it should be, and morale management is a legitimate engineering concern. The debug suite exists primarily so M4 is survivable.

---

## 12. Risks & mitigations

| Risk | Effect | Mitigation |
|------|--------|-----------|
| Auto white balance | Camera "corrects" the rainbow into mush | Calibration patch (per-frame reference); lock AWB where the platform allows |
| Chroma subsampling (4:2:0) | Color resolution is half of luma → density win shrinks | Sample module **centers** only; recommend ≥ ~10 px/module at capture; screen-to-screen as primary path |
| Blue ↔ black confusion | Dominant misread pair (blue is dim and noisy) | Calibration thresholds per channel; RS budget; blue in LSB; channel-isolation debug view to monitor |
| Glare (glossy screens/paper) | Localized total loss | Interleaving spreads damage; ECC-H for print; matte paper recommendation |
| Moiré (screen photographing screen) | Interference patterns over modules | Center sampling tolerates slight defocus; slight distance/defocus actually helps |
| Cheap printer gamut | Cyan/blue and magenta/red drift together | Torture-sheet testing per printer; calibration absorbs uniform shifts; ECC absorbs the rest |
| Low light noise | Channel thresholds smear | Confidence gating: refuse + report rather than guess; torch toggle in web app |
| RS miscorrect at extreme damage | Confidently wrong output | Payload CRC-16 tripwire (§5.5) |
| Scope creep | v0.2 designed before v0.1 decodes | M0 freeze discipline; stretch list (§13) as the official parking lot |

---

## 13. Stretch goals (the official parking lot)

- **Animated mode:** cycle frames on-screen with a fountain code (LT-style) so frames can arrive in any order; camera watches until enough arrive. Multi-KB payloads. Caveats: rolling shutter, frame sync — a real project of its own.
- **Encrypted payload (type 5):** libsodium sealed box; share the keys in person. Family-gossip grade privacy, and a nice excuse to learn NaCl.
- **Aesthetic themes:** decorative frames and palettes *outside* the data area; possibly a logo hole in the center paid for from ECC headroom (as QR-with-logo does), capped at ~15% area.
- **Sticker sheets:** SVG → print service; physical PRISM-8s on laptops as a conversation starter/liability.
- **UI localization:** DA/EN toggle in the web app.

---

## 14. Glossary

- **Module** — one colored square; the atomic 3-bit unit.
- **Symbology** — a barcode format specification; the rules of the visual language.
- **Finder pattern** — the B/W bullseye used to locate and orient the symbol.
- **Quiet zone** — mandatory blank margin around the symbol.
- **Homography** — the 3×3 transform mapping the photographed quadrilateral back to a square; the perspective un-warp.
- **Codeword** — an 8-bit unit of the RS-protected stream.
- **Mask** — a reversible XOR pattern applied to data modules to prevent problematic visual structures.
- **Chroma subsampling (4:2:0)** — camera pipelines storing color at half the linear resolution of brightness.
- **AWB** — auto white balance; the camera's well-meaning color meddling.
- **RS / Reed-Solomon** — the error-correcting code that lets damaged symbols still decode.

---

## 15. Reading list

- Thonky's QR Code Tutorial — the classic step-by-step of QR internals: https://www.thonky.com/qr-code-tutorial/
- `jsQR` source (a readable JS QR decoder — steal the finder-scan spirit): https://github.com/cozmo/jsQR
- ZXing (the reference multi-format decoder zoo): https://github.com/zxing/zxing
- `reedsolo` (Python RS library used in Phase A): https://pypi.org/project/reedsolo/
- ISO/IEC 18004 (the QR standard — for concept reference; we are not implementing it)
- High Capacity Color Barcode / Microsoft Tag history — for perspective, humility, and the origin story of Principle 1.

---

*PRISM-8 spec v0.1 draft — next action: schedule M0 and start closing every ≈ in section 5.*
