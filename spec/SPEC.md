# PRISM-8 Symbology Specification

**SPEC v1.1 — FROZEN**

Amended from v1.0 by **A11 (mask scoring)** — see §5.3 and the amendment log in
`Master-PRISM-8_Project_Description.md` §16. A11 changes which mask an encoder selects, and with
it the format word and module matrix of a re-encoded symbol. It does **not** change how a symbol
is read: the decoder takes the mask ID from the format word and never scores anything, so
**symbols produced under v1.0 still decode correctly under v1.1.** Golden vectors and the Kotlin
parity corpus were regenerated; both cores pass.

Transcribed from `Master-PRISM-8_Project_Description.md` (project spec v0.2 draft), sections 5–7.
This document is the law. Encoder and decoder implement this spec version; they never freelance.
When code and this document disagree, this document wins until deliberately amended.

Machine-readable constants live in `spec/constants.json` (single source of truth for both
implementations). Golden stage-boundary files live in `spec/test-vectors/`.

---

## 1. Conventions (normative for every other section)

**Coordinates.** A module is addressed as **(x, y)**: x = column index, y = row index, both
**0-indexed from the top-left module** of the symbol, in absolute symbol coordinates. The quiet
zone has no coordinates; it lies outside the symbol. The symbol spans x = 0..S−1, y = 0..S−1
with S = 21 + 8·v.

**Luminance encoding.** In all black/white function patterns, **black = 1, white = 0**.

**Bit order.** All bit streams are **MSB-first** everywhere:

- Each data module contributes 3 bits appended to the stream in the order **R, G, B** (R first).
  R is the MSB of the module's palette index, B the LSB.
- When the module bitstream is chopped into 8-bit codewords, the first bit of the stream is the
  **most significant bit** of the first codeword.
- When the codeword stream is serialized back into 3-bit module symbols (encoder direction), the
  most significant bit of each codeword is emitted first.

**Multi-byte integers** in the payload envelope are little-endian; this explicitly includes the
`crc16` field (§6).

## 2. Module and palette

The atomic unit is a **module**: one square cell carrying one of 8 colors, i.e. **3 bits**.
The palette is the 8 corners of the RGB cube; classification is three independent binary
decisions (R high? G high? B high?).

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

**R is the most significant bit, B the least.**

## 3. Versions and capacity

Symbol side length in modules: **S(v) = 21 + 8·v**.

| Version | Size (modules) | Data modules | Raw bytes (codewords) | Payload @ L | @ M | @ H |
|--------:|:--------------:|-------------:|----------------------:|------------:|----:|----:|
| V1      | 29 × 29        | 551          | 206                   | 180         | 154 | 124 |
| V2      | 37 × 37        | 1,063        | 398                   | 348         | 298 | 238 |
| V3      | 45 × 45        | 1,703        | 638                   | 558         | 478 | 382 |
| V4      | 53 × 53        | 2,471        | 926                   | 810         | 694 | 556 |

Payload is gross capacity; **net user body = payload − 8 envelope bytes** (§6).

Error-correction levels (targets; exact counts in §5.2):

- **L** — 12.5% parity — pristine screen-to-screen only
- **M** — 25% parity — the default
- **H** — 40% parity — print, bad light, chaos

## 4. Symbol anatomy

```
┌───────────────────────────────┐
│ ▣ ▣ ▣            ▣ ▣ ▣        │   ▣▣▣  = finder patterns (7×7, B/W)
│ ▣   ▣  ─timing─  ▣   ▣        │          top-left, top-right, bottom-left
│ ▣ ▣ ▣            ▣ ▣ ▣        │
│  f₁│    f₂ ──►                │   f₁ f₂ f₃ = format word copies (8 B/W
│   t                           │          modules each): below TL finder,
│   i     data region           │          below TR finder, right of BL finder
│   m    (8-color modules)      │
│   e                           │   ▓▒▓  = calibration patch, bottom-right:
│ ▣ ▣ ▣  f₃                     │          black ring · white ring · 8 colors
│ ▣   ▣  │            ▓ ▓ ▓     │
│ ▣ ▣ ▣  ▼            ▓ ▒ ▓     │   Quiet zone: ≥ 2 modules of white
│                     ▓ ▓ ▓     │   around everything. Non-negotiable.
└───────────────────────────────┘
```

### 4.1 Finder patterns

Three 7×7 concentric black/white bullseyes (outer ring black, then white ring, then a 3×3 black
core), producing the 1:1:3:1:1 scanline ratio. Strictly black/white. Positions:

- **Top-left (TL):** x = 0..6, y = 0..6
- **Top-right (TR):** x = S−7..S−1, y = 0..6
- **Bottom-left (BL):** x = 0..6, y = S−7..S−1

**Separators** (all white, 15 modules per finder, 45 total):

- TL: row y = 7, x = 0..7, plus column x = 7, y = 0..6
- TR: row y = 7, x = S−8..S−1, plus column x = S−8, y = 0..6
- BL: row y = S−8, x = 0..7, plus column x = 7, y = S−7..S−1

**Orientation.** The corner lacking a finder is the bottom-right; it hosts the calibration patch,
whose black ring is a luminance-only landmark and whose known internal color order is a second,
color-domain orientation check.

### 4.2 Timing lines

- **Horizontal:** row y = 6, x = 8..S−9 (S−16 modules)
- **Vertical:** column x = 6, y = 8..S−9 (S−16 modules)

**Phase:** the module at index 8 is **black**, then strictly alternating. S−17 = 8v+4 is always
even, so both end modules (index 8 and index S−9) are black at every version.

### 4.3 Format strip

The format word is **8 bits**, layout MSB→LSB:

```
b7 b6 b5   b4 b3   b2 b1   b0
version    ecc     mask    parity
```

| Field   | Bits   | Values |
|---------|--------|--------|
| version | b7..b5 | v itself: 1=V1, 2=V2, 3=V3, 4=V4; values 0 and 5–7 invalid |
| ecc     | b4..b3 | 00=L, 01=M, 10=H, 11 invalid |
| mask    | b2..b1 | 00=m0, 01=m1, 10=m2, 11=m3 |
| parity  | b0     | set so the full 8-bit word has **even weight** |

Written in **three complete copies of 8 modules each (24 modules total)**, black = 1, all
black/white only:

**Copy 1 — below the TL finder,** read left to right, b7 first, **skipping the vertical timing
module at (6,8)**:

```
(0,8) (1,8) (2,8) (3,8) (4,8) (5,8) (7,8) (8,8)
 b7    b6    b5    b4    b3    b2    b1    b0
```

**Copy 2 — below the TR finder,** row y = 8, left to right, b7 first:

```
(S−8,8) (S−7,8) (S−6,8) (S−5,8) (S−4,8) (S−3,8) (S−2,8) (S−1,8)
```

**Copy 3 — right of the BL finder,** column x = 8, top to bottom, b7 first:

```
(8,S−8) (8,S−7) (8,S−6) (8,S−5) (8,S−4) (8,S−3) (8,S−2) (8,S−1)
```

**Decoding and vote semantics:** sample all 24 modules; per bit position take the **majority of
the three copies** (a tie is impossible). Then check: (a) even parity over the voted word —
failure is `format parity fail`; (b) field validity (version ∈ 1..4, ecc ≠ 11) — failure is
`format invalid`. Copy 1 occupies version-independent coordinates and MAY be read alone as a
bootstrap hint before S is known; the normative format value is always the 3-copy vote.

### 4.4 Calibration patch

Flush in the bottom-right corner; three nested layers, outside in:

1. **Black ring**, 1 module thick: perimeter of x = S−8..S−1, y = S−6..S−1 (8×6, 24 ring modules).
2. **White ring**, 1 module thick: perimeter of x = S−7..S−2, y = S−5..S−2 (6×4, 16 ring modules).
3. **Color cells**, 4×2: x = S−6..S−3, y = S−4..S−3, all 8 palette colors in index order in the
   canonical (un-rotated) frame: top row y = S−4 is 0,1,2,3 left to right; bottom row y = S−3 is
   4,5,6,7.

Total footprint: 8×6 = **48 modules**.

Duties: fourth-corner landmark; alignment-pattern surrogate; luminance-domain orientation check;
white-balance reference; per-channel threshold source.

**Integrity check (normative):** among the 8 color cells, each channel must classify high in
**exactly 4 cells, in the known positions** (R high in cells 4–7; G high in 2,3,6,7; B high in
1,3,5,7). If the check fails, the decoder MUST NOT proceed on the raw patch thresholds; it MAY
attempt the fallback defined in §8 stage 8, and emits `calibration invalid` only if the fallback
is not attempted or does not separate cleanly.

### 4.5 Function-region map and module budget

The **function region** is the union of: finders, separators, timing lines, the three
format-strip copies, and the full 48-module calibration patch footprint. Every module not in the
function region is a **data module**. Implementations MUST derive the region from the coordinate
definitions above (the generated region bitmaps in `constants.json` are a cross-check, not the
source of truth).

| Component | Modules |
|---|---|
| Finders (3 × 49) | 147 |
| Separators (3 × 15) | 45 |
| Timing (2 × (S−16)) | 2S−32 |
| Format strip (3 × 8) | 24 |
| Calibration patch (8 × 6) | 48 |
| **Total function** | **264 + 2(S−16)** |

| Version | S  | Total modules | Function | **Data modules** |
|--------:|:--:|-----:|-----:|-----:|
| V1 | 29 | 841  | 290 | **551**  |
| V2 | 37 | 1369 | 306 | **1063** |
| V3 | 45 | 2025 | 322 | **1703** |
| V4 | 53 | 2809 | 338 | **2471** |

**Quiet zone:** minimum 2 modules of white around the entire symbol. Renderers include it.

## 5. Data placement, masking, interleaving, error correction

### 5.1 Placement path

Normative, a pure function of the region map with no per-row state:

> For y = 0, 1, …, S−1: if **y is even**, visit x = 0, 1, …, S−1 ascending; if **y is odd**,
> visit x = S−1, …, 1, 0 descending. Emit the cell **iff it is not in the function region**.

The k-th emitted cell carries the k-th 3-bit symbol of the module bitstream. Direction is tied to
**physical row parity**, not to a count of previously visited rows.

### 5.2 Bit packing and padding

Let D = data modules, C = ⌊3D/8⌋ = codeword count. At every version D mod 8 = 7, so
**3D − 8C = 5**: always exactly **5 slack bits**. Padding is defined at the bit level:

> The module bitstream is the 8C codeword bits (MSB-first) followed by the pad bits **0 0 0 1 1**
> (the first 5 bits of the repeating pattern `000111…` at phase 0).

The encoder MUST emit exactly these pad bits (they are then masked like any data-region bits);
the decoder MUST ignore them.

### 5.3 Masking

Masks are XOR patterns applied to the 3-bit value of **every data-region module** — data, RS
parity, and the 5 pad bits alike; function-region modules are never masked.

| Mask | Condition (apply XOR when true) | XOR value |
|-----:|--------------------------------|-----------|
| m0 | never | `000` |
| m1 | (x + y) mod 2 = 0 | `111` |
| m2 | y mod 2 = 0 | `111` |
| m3 | x mod 2 = 0 | `101` |

**Scoring (normative, amended by A11):** for each of the four masks, paint the **complete
candidate symbol** — all function patterns, the format word carrying *that candidate's* mask ID
and recomputed parity bit, and the masked data region. Then score **over the data region only**;
every sum below ignores function modules. Let **D** be the data-module count for the version.

- **penalty₁** — scan every row and every column. Within each line, a function module
  **terminates** the current run. For every maximal run of **L ≥ 3** consecutive same-colored
  **data** modules, add **L − 2**.
- **penalty₂** — for every position (x, y) with 0 ≤ x, y ≤ S−2 whose **2×2** block consists of
  four **data** modules that are all the same color, add **3**. Overlapping blocks all count.
- **penalty₃** — for each channel c ∈ {R, G, B}, let *high(c)* be the number of data modules whose
  c bit is 1. Add **max(0, |2·high(c) − D| − ⌊D / 8⌋)**, summed over the three channels.
- **score = penalty₁ + penalty₂ + penalty₃.**

All three are integer sums; no floating-point value appears anywhere in scoring.

The encoder selects the **lowest score; ties break to the lowest mask index.** The decoder never
scores anything — it reads the mask ID and XORs it back out, so **this clause has no effect on
decoding** and v1.0 symbols remain readable.

> **Why the region restriction (A11).** The function patterns are byte-identical across all four
> candidates, so scoring them adds the same constant to every candidate while swamping the signal
> that actually differs. Under v1.0 that floor was 11 — 8 from the calibration ring's edge run and
> 3 from the finder cores — and the four candidates tied at 11–12 on essentially every symbol.
> The tie-break then handed each one to m0, whose condition is *never*: **masking was specified,
> scored, and never applied.**
>
> **Why the thresholds differ from QR.** QR's N1 run length of 5 and its penalties are calibrated
> for a 2-color palette. At 8 colors a run of 5 occurs about 0.3 times per symbol, and v1.0's
> 3×3 uniform-block test (a mis-transcription of QR's 2×2 rule) fires roughly once in 25,000
> symbols. Both were effectively dead. **L ≥ 3** and a **2×2** block restore useful signal at 8
> colors; the weight of 3 for penalty₂ is QR's N2 weight, kept.
>
> **Why penalty₃ exists.** §8 stage 8's 2-means calibration fallback depends on each channel being
> roughly balanced across the data region. v1.0 asserted that m1/m2 "force exact balance" but
> never actually selected them. penalty₃ makes that dependency explicit and enforceable. The
> ⌊D / 8⌋ tolerance keeps it silent under normal statistical fluctuation, so structural terms
> decide the ordinary case and penalty₃ bites only on genuine skew.

### 5.4 Error correction — the code

Reed-Solomon over GF(256). Pinned parameters:

| Parameter | Value |
|---|---|
| Field polynomial | `0x11D` = x⁸+x⁴+x³+x²+1 |
| Primitive element α | 2 (`0x02`) |
| Generator polynomial for p parity codewords | g(x) = ∏ᵢ₌₀^(p−1) (x − αⁱ), i.e. **fcr = 0** |
| Codeword structure per block | **systematic: data codewords first, parity appended** |

(These are `reedsolo`'s defaults — `RSCodec(p, fcr=0, prim=0x11D, generator=2)` — and
QR-compatible.) A worked test vector lives in `spec/constants.json`.

**Belt and braces:** the payload carries a CRC-16 (§6.1) as the tripwire against RS
miscorrection.

### 5.5 Parity budget and block structure

For total codewords C and level fraction f ∈ {0.125, 0.25, 0.40}:

> **Total parity P = 2 · round(f·C / 2)** (round half up). **Gross payload D_total = C − P.**
> **Block count n = ⌈C / 255⌉.** Data codewords are split across the n blocks as evenly as
> possible, smaller blocks first; parity codewords likewise. Block b consists of its data
> codewords followed by its parity codewords.

The frozen tables (the tables are the law; the formula records the derivation):

| Version | Data modules | C | Slack bits | n |
|--------:|---:|---:|---:|---:|
| V1 | 551  | 206 | 5 | 1 |
| V2 | 1063 | 398 | 5 | 2 |
| V3 | 1703 | 638 | 5 | 3 |
| V4 | 2471 | 926 | 5 | 4 |

| Version | Level | P | **Gross payload (bytes)** | Data per block | Parity per block |
|--------:|:--:|---:|---:|---|---|
| V1 | L | 26  | **180** | 180 | 26 |
| V1 | M | 52  | **154** | 154 | 52 |
| V1 | H | 82  | **124** | 124 | 82 |
| V2 | L | 50  | **348** | 174, 174 | 25, 25 |
| V2 | M | 100 | **298** | 149, 149 | 50, 50 |
| V2 | H | 160 | **238** | 119, 119 | 80, 80 |
| V3 | L | 80  | **558** | 186, 186, 186 | 26, 27, 27 |
| V3 | M | 160 | **478** | 159, 159, 160 | 53, 53, 54 |
| V3 | H | 256 | **382** | 127, 127, 128 | 85, 85, 86 |
| V4 | L | 116 | **810** | 202, 202, 203, 203 | 29, 29, 29, 29 |
| V4 | M | 232 | **694** | 173, 173, 174, 174 | 58, 58, 58, 58 |
| V4 | H | 370 | **556** | 139, 139, 139, 139 | 92, 92, 93, 93 |

**Pre-RS fill:** if the payload (envelope included) is shorter than D_total, pad up to D_total
with the alternating fill codewords **`0xEC`, `0x11`, `0xEC`, …** before block splitting.

### 5.6 Interleaving

With blocks B₀…Bₙ₋₁:

> Emit data codeword 0 of B₀, B₁, …, Bₙ₋₁; then data codeword 1 of each; and so on, **skipping
> blocks that have run out**; then all parity codewords in the same round-robin order.

De-interleaving is the exact inverse; n and per-block counts are fully determined by
(version, ecc) from the format word.

## 6. Payload format

```
magic      2 bytes   0x50 0x38  ("P8")
fmt_ver    1 byte    payload-format version (currently 0x01)
type       1 byte    content type (table below)
length     2 bytes   body length, little-endian
body       n bytes
crc16      2 bytes   CRC-16/CCITT-FALSE over fmt_ver..body, little-endian
```

### 6.1 CRC

> **CRC-16/CCITT-FALSE**: polynomial `0x1021`, initial value `0xFFFF`, no input reflection, no
> output reflection, final XOR `0x0000`. Computed over `fmt_ver`, `type`, `length`, and `body`,
> in that order. Stored **little-endian**.
>
> Test vector: over the ASCII bytes `"123456789"` the CRC is **`0x29B1`** (stored as `B1 29`).

### 6.2 Content types

| Type | Meaning                | Body                                        |
|-----:|------------------------|---------------------------------------------|
| 0    | UTF-8 text             | raw text                                    |
| 1    | URL                    | UTF-8 URL (decoder offers "open")           |
| 2    | Wi-Fi credentials      | length-prefixed fields, below               |
| 3    | Contact                | **reserved — undefined**                    |
| 4    | Raw bytes              | arbitrary binary                            |
| 5    | Encrypted blob         | **reserved — undefined**                    |

Encoders MUST NOT emit types 3 or 5; decoders MUST handle them exactly like unknown types.

**Type 2 (Wi-Fi)** body (SSIDs are 0–32 arbitrary octets; NUL delimiters are unsound):

```
ssid_len   1 byte    0–32
ssid       n bytes
pass_len   1 byte    0–63
password   n bytes
auth       1 byte    see table
```

| auth (low 7 bits) | Meaning |
|---:|---|
| 0 | open (password empty) |
| 1 | WEP |
| 2 | WPA/WPA2-PSK |
| 3 | WPA3-SAE |

Bit 7 (`0x80`) is the **hidden-network flag**, OR-ed on. Other values 4–127: invalid.

**Unknown or reserved envelope types (3, 5, 6–255):** the decoder MUST NOT fail the whole
decode; it reports `unknown payload type` and SHOULD offer the body as raw bytes.

## 7. Encoder pipeline

1. Build payload (header + body + CRC-16, §6).
2. Pad to the version/level's gross capacity with fill codewords `0xEC`, `0x11`, … (§5.5); split
   into RS blocks; compute parity; interleave (§5.6).
3. Serialize to a bitstream (MSB-first); append the 5 pad bits `0 0 0 1 1`; chop into 3-bit
   module symbols.
4. Lay out the symbol: paint function patterns, walk the placement path painting data modules.
5. For each mask m0–m3: paint the complete candidate symbol; score per §5.3; keep the lowest
   score, ties to the lowest mask index.
6. Emit **PNG** (integer module scale plus quiet zone) and **SVG**. Determinism is defined at the
   module-matrix level; PNG bytes may differ across zlib versions.

## 8. Decoder pipeline

Identical algorithm in the Python lab and the TS port. Stages:

1. **Acquire** a frame; downscale to ≤ ~1080p on the long edge.
2. **Luminance + adaptive threshold** (color is not yet trusted).
3. **Finder scan:** run-length scan rows and columns for 1:1:3:1:1; cluster candidate centers;
   select triads forming plausible right-angle geometry; reject impostors by size consistency.
4. **Provisional geometry (version-free).** Sub-pixel refine the three finder centers.
   Provisional module pitch = mean finder outer width / 7. Build a provisional homography from
   the three finder centers mapped to the unit frame — TL→(0,0), TR→(1,0), BL→(0,1) — plus the
   affine-parallelogram fourth point TR+BL−TL→(1,1).
5. **Version detection.** Walk both timing lines in the provisional frame, counting modules
   between the separators; each yields S_candidate = count + 16. Also read format copy 1 as a
   hint. Resolution rule: if the two timing counts agree and yield a defined version, that is the
   candidate. If they disagree, and the copy-1 format word passes parity and names a defined
   version consistent with one of them, use it. Otherwise: `version mismatch`.
6. **Fourth corner and final homography.** With S known, seed a local search with the
   parallelogram estimate and refine the bottom-right corner against the calibration ring's outer
   black-to-quiet-zone edges. Re-solve the DLT homography with all four corners in module
   coordinates; optionally refine against timing-line crossings.
7. **Format read (luminance only).** Sample all three copies, per-bit 3-copy majority, check
   parity and field validity. The format version MUST equal the stage-5 version; mismatch is
   `version mismatch`. Failures: `format parity fail`, `format invalid`.
8. **Calibration.** Sample the 8 patch cells; derive per-channel high/low references and midpoint
   thresholds. Two gates:
   - **Integrity check** (§4.4): each channel high in exactly its 4 known cells.
   - **Saturation check:** a patch is treated as clipped when a channel's high–low separation is
     compressed against the sensor ceiling (its *low* references also reading near the ceiling).
     Ceiling value and trigger are lab-tunable constants in `constants.json`.

   If either fails, the decoder MAY attempt the **fallback**: per-channel 2-means clustering over
   all sampled data-module values, with B/W function patterns as luminance anchors. It separates
   cleanly iff, per channel, the two cluster means differ by more than 2× the pooled
   within-cluster standard deviation (factor is lab-tunable). Clean separation → decode proceeds,
   success carries a `calibration fallback` flag; otherwise `calibration invalid`.

   **Illumination gradients (SHOULD):** module thresholds SHOULD be gain-normalized against
   local luminance references along the timing lines and finder/separator edges, not applied
   frame-globally. Exact scheme is decoder-internal.
9. **Module sampling:** average a 3×3 pixel neighborhood at each cell **center** (never the
   edges); classify each channel against its threshold → 3 bits. Record per-module
   **confidence** = distance from threshold, per channel.
10. **Un-mask → de-interleave → RS decode per block → CRC check → parse payload.**
11. **Emit** result + confidence map.

**Failure taxonomy (structured, never a bare false):** `no finder triad`, `version mismatch`,
`format parity fail`, `format invalid`, `calibration invalid`, `RS block <n> unrecoverable`,
`crc mismatch`, `unknown payload type`. Success may carry the `calibration fallback` flag.

---

*SPEC v1.1 — frozen. Amendments require a version bump and an entry in the project description's
amendment log.*
