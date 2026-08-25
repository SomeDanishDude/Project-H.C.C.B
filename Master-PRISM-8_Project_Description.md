# PRISM-8 — a personal 8-color 2D barcode

**Project description · Symbology spec v0.2 (draft) · App stack · Roadmap**

Status: **symbology frozen as `spec/SPEC.md` v1.0; M0–M4 and M6–M7 delivered.** The v0.1 ≈-estimates in §5 have been replaced by exact, computed values; §16 records what changed, what is frozen, and what is deliberately still open.

> ### ⚠ Read this before trusting any section below
>
> **Direction change, 2026-08-19: the shipping product is a native Android app, not a web PWA.**
> This document was written before that pivot and its *product* sections were not rewritten at
> the time. Its authority is therefore split, and the split is deliberate:
>
> | Sections | Status |
> |---|---|
> | **§5 symbology, §6 encoder, §7 decoder stages** | **Still the law.** Frozen into `spec/SPEC.md` v1.0 and implemented in both cores. Where these and the code disagree, these win. The pivot did not touch a single algorithmic rule. |
> | **§2 principles, §14 glossary, §15 reading list** | Unaffected. |
> | **§1, §3, §9, §10, §11, §12, §13** | **Retargeted.** Host-specific claims (PWA, TypeScript, Node, `getUserMedia`) were rewritten for Kotlin/Android. The pre-pivot web reasoning is preserved and marked in §9.3-A rather than deleted. |
>
> Note the shape of that split: everything host-*independent* survived untouched, and everything
> host-*specific* moved. That is not luck — §9.1's reference-numerics discipline was adopted
> specifically so the port target could be swapped later, and this is the bill coming due in
> the project's favour.
>
> **`README.md` is the live status page.** For what is built, what shipped, and what is
> outstanding, read the README first — not the roadmap in §11.

---

## 1. What this is

A homemade 2D barcode format ("symbology") that encodes **3 bits per module** using the 8 corner colors of the RGB cube, instead of QR's 1 bit per black/white module. Result: roughly **2–3× the data density of a QR code at the same physical size**, and a code that looks like a small piece of generative rainbow art rather than an insurance form.

It is encoded and decoded by our own software: a Python desktop lab for development, and a **native Android app** as the shipping product, sideloaded to family phones — no account, no server round-trips to decode. The code on the paper or screen is self-contained and will still mean something in 20 years, regardless of whether any company, server, or hobbyist-motivation-level survives.

*(Pre-pivot, the shipping product was a web PWA opened from a link. That target was cut on 2026-08-19 — see the banner above and §9.3. Nothing about the symbology changed: the port target was always meant to be swappable, which is exactly why it could be swapped.)*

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

- Family and friends can decode a code by opening one app on an Android phone. No account, no network. *(Pre-pivot this goal read "by opening a web link… no install"; the install cost was accepted on 2026-08-19 in exchange for a camera stack that actually behaves — see §9.3.)*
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

## 5. Symbology specification (v0.2 draft)

### 5.0 Conventions

These conventions are normative for every other section.

**Coordinates.** A module is addressed as **(x, y)** where **x is the column index** and **y is the row index**, both **0-indexed from the top-left module** of the symbol, in absolute symbol coordinates (the quiet zone has no coordinates; it lies outside the symbol). The symbol spans x = 0..S−1, y = 0..S−1 with S = 21 + 8·v.

**Luminance encoding.** In all black/white function patterns, **black = 1, white = 0**.

**Bit order.** All bit streams are **MSB-first** everywhere:

- Each data module contributes 3 bits appended to the stream in the order **R, G, B** (R first). This matches 5.1: R is the MSB of the module's palette index, B the LSB.
- When the module bitstream is chopped into 8-bit codewords, the first bit of the stream is the **most significant bit** of the first codeword.
- When the codeword stream is serialized back into 3-bit module symbols (encoder direction), the most significant bit of each codeword is emitted first.

**Multi-byte integers** in the payload envelope are little-endian; this explicitly includes the `crc16` field (5.6).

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

| Version | Size (modules) | Data modules | Raw bytes (codewords) | Payload @ L | @ M | @ H |
|--------:|:--------------:|-------------:|----------------------:|------------:|----:|----:|
| V1      | 29 × 29        | 551          | 206                   | 180         | 154 | 124 |
| V2      | 37 × 37        | 1,063        | 398                   | 348         | 298 | 238 |
| V3      | 45 × 45        | 1,703        | 638                   | 558         | 478 | 382 |
| V4      | 53 × 53        | 2,471        | 926                   | 810         | 694 | 556 |

These values are exact and derived in 5.3.5 (data modules) and 5.5.2 (codewords and payload). **Payload is gross capacity; net user body = payload − 8 envelope bytes** (5.6) — e.g. V1@M carries 146 net bytes.

Error-correction levels (target fractions of codewords that are RS parity — exact counts in 5.5.2):

- **L** — 12.5% parity — pristine screen-to-screen only
- **M** — 25% parity — the default
- **H** — 40% parity — print, bad light, chaos, logo-in-the-middle ambitions

For scale: a 29×29 QR code (QR Version 3) carries **24–53 bytes** depending on ECC level. PRISM-8 V1 at roughly matched parity comes out ~2.9× denser.

### 5.3 Symbol anatomy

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

#### 5.3.1 Finder patterns

Three 7×7 concentric black/white bullseyes (outer ring black, then white, then a 3×3 black core), producing the 1:1:3:1:1 scanline ratio — kept exactly because that ratio is the entire detection trick: rare in natural images, cheap to scan for, orientation-free. Positions:

- **Top-left (TL):** x = 0..6, y = 0..6
- **Top-right (TR):** x = S−7..S−1, y = 0..6
- **Bottom-left (BL):** x = 0..6, y = S−7..S−1

Finders are strictly black/white so they are findable before any color knowledge exists (Principle 2).

**Separators** (all white, 15 modules per finder, 45 total):

- TL: row y = 7, x = 0..7, plus column x = 7, y = 0..6
- TR: row y = 7, x = S−8..S−1, plus column x = S−8, y = 0..6
- BL: row y = S−8, x = 0..7, plus column x = 7, y = S−7..S−1

**Orientation.** As in QR, the corner *lacking* a finder defines orientation. In our case that corner isn't empty — it hosts the calibration patch, whose black ring is recognizable from luminance alone and whose known internal color order acts as an orientation checksum on top (5.3.4).

#### 5.3.2 Timing lines

- **Horizontal:** row y = 6, x = 8..S−9 (S−16 modules)
- **Vertical:** column x = 6, y = 8..S−9 (S−16 modules)

**Phase:** the module at index 8 is **black**, then strictly alternating. Because S−17 = 8v+4 is always even, both end modules (at index 8 and index S−9) are black at every version — each timing line begins and ends dark against the adjacent white separator. The timing lines give the decoder the module pitch, grid-drift correction for the homography, and the version (7, stage 5).

#### 5.3.3 Format strip

The format word is **8 bits**, layout MSB→LSB:

```
b7 b6 b5   b4 b3   b2 b1   b0
version    ecc     mask    parity
```

| Field | Bits | Values |
|-------|------|--------|
| version | b7..b5 | the version number v itself: 1=V1, 2=V2, 3=V3, 4=V4; values 0 and 5–7 are invalid |
| ecc | b4..b3 | 00=L, 01=M, 10=H, 11 invalid |
| mask | b2..b1 | 00=m0, 01=m1, 10=m2, 11=m3 |
| parity | b0 | set so the full 8-bit word has **even weight** (even parity over b7..b1) |

The word is written in **three complete copies of 8 modules each — 24 modules total** — in three spatially separated locations, so a single localized damage spot (glare, smudge, finger) cannot take out more than one copy. Black = 1. All three copies are black/white only and are readable from luminance alone.

**Copy 1 — below the TL finder,** read left to right, b7 first, **skipping the vertical timing module at (6,8)**:

```
(0,8) (1,8) (2,8) (3,8) (4,8) (5,8) (7,8) (8,8)
 b7    b6    b5    b4    b3    b2    b1    b0
```

**Copy 2 — below the TR finder,** row y = 8, read left to right, b7 first:

```
(S−8,8) (S−7,8) (S−6,8) (S−5,8) (S−4,8) (S−3,8) (S−2,8) (S−1,8)
  b7      b6      b5      b4      b3      b2      b1      b0
```

**Copy 3 — right of the BL finder,** column x = 8, read top to bottom, b7 first:

```
(8,S−8) (8,S−7) (8,S−6) (8,S−5) (8,S−4) (8,S−3) (8,S−2) (8,S−1)
  b7      b6      b5      b4      b3      b2      b1      b0
```

(All cell lists above are (x,y). None of these cells collides with a finder, separator, timing line, or the calibration patch at any version; see 5.3.5.)

**Decoding and vote semantics:** sample all 24 modules; for each bit position take the **majority of the three copies** (3 is odd — a tie is impossible). Then check: (a) even parity over the voted word — failure is the structured error `format parity fail`; (b) field validity (version ∈ 1..4, ecc ≠ 11) — failure is `format invalid`. Copy 1 occupies version-independent coordinates and MAY be read alone as a bootstrap hint before S is known (see stage 5 of §7); the normative format value is always the 3-copy vote.

#### 5.3.4 Calibration patch

The patch sits **flush in the bottom-right corner** of the symbol and consists of three nested layers, outside in:

1. **Black ring**, 1 module thick: the perimeter of the rectangle x = S−8..S−1, y = S−6..S−1 (8×6 modules, 24 ring modules).
2. **White ring**, 1 module thick: the perimeter of x = S−7..S−2, y = S−5..S−2 (6×4 modules, 16 ring modules).
3. **Color cells**, 4×2: x = S−6..S−3, y = S−4..S−3, holding all 8 palette colors in index order **in the canonical (un-rotated) frame**: top row y = S−4 is 0,1,2,3 left to right; bottom row y = S−3 is 4,5,6,7.

Total footprint: 8×6 = **48 modules**.

The black ring earns its 24 modules three times over:

- **It gives the fourth corner a real landmark.** The symbol's bottom-right corner (S−1, S−1) is the corner of a black ring against the white quiet zone — a high-contrast luminance edge in both directions, findable and sub-pixel-refinable before any color knowledge exists (Principle 2).
- **It is an alignment-pattern surrogate**: a dark rectangular ring of known size at a known module position, in the quadrant farthest from all three finders — exactly where homography extrapolation error is largest.
- **It is an orientation checksum from luminance alone**: the corner that has a ring instead of a 1:1:3:1:1 bullseye is the bottom-right corner, before a single color is trusted. The asymmetric color order inside remains a second, color-domain orientation check.

The patch's other two duties are unchanged from the original concept — it is the difference between a demo and a product:

1. **White balance reference** — the decoder learns what *this camera under this lighting* renders each palette color as,
2. **Per-channel threshold source** — R/G/B high–low midpoints are derived from the patch, not from hardcoded constants.

The known structure adds a normative **integrity check**: among the 8 color cells, each channel must classify high in **exactly 4 cells, in the known positions** (R high in cells 4–7; G high in 2,3,6,7; B high in 1,3,5,7). If the check fails, the decoder MUST NOT proceed on the raw patch thresholds; it MAY attempt the fallback defined in stage 8 of §7, and emits the structured failure `calibration invalid` only if the fallback is not attempted or does not separate cleanly (stage 8 defines both the criterion and the success semantics).

#### 5.3.5 Function-region map and module budget

The **function region** is the union of: finders, separators, timing lines, the three format-strip copies, and the full 48-module calibration patch footprint (both rings and the cells). Every module not in the function region is a **data module**. Both implementations MUST derive the region from the coordinate definitions above (a generated region bitmap per version belongs in `spec/constants.json` as a cross-check, not as the source of truth).

| Component | Modules |
|---|---|
| Finders (3 × 49) | 147 |
| Separators (3 × 15) | 45 |
| Timing (2 × (S−16)) | 2S−32 |
| Format strip (3 × 8) | 24 |
| Calibration patch (8 × 6) | 48 |
| **Total function** | **264 + 2(S−16)** |

| Version | S | Total modules | Function | **Data modules** |
|--------:|:--:|-----:|-----:|-----:|
| V1 | 29 | 841 | 290 | **551** |
| V2 | 37 | 1369 | 306 | **1063** |
| V3 | 45 | 2025 | 322 | **1703** |
| V4 | 53 | 2809 | 338 | **2471** |

**Quiet zone:** minimum 2 modules of white around the entire symbol. Not decorative. Renderers include it; documentation shouts about it; cropping it is the classic self-inflicted wound.

### 5.4 Data placement, masking, interleaving

#### 5.4.1 Placement path

Normative, and deliberately a pure function of the region map with no per-row state:

> For y = 0, 1, …, S−1: if **y is even**, visit x = 0, 1, …, S−1 ascending; if **y is odd**, visit x = S−1, …, 1, 0 descending. Emit the cell **iff it is not in the function region** (5.3.5).

The k-th emitted cell carries the k-th 3-bit symbol of the module bitstream. Note the direction is tied to the **physical row parity**, not to a count of previously visited rows: a row containing zero data cells (row 6 at every version is entirely finder/separator/timing) consumes no symbols and does **not** flip the direction state, because there is no direction state.

#### 5.4.2 Bit packing and padding

Let D be the number of data modules and C = ⌊3D/8⌋ the codeword count. At every version D mod 8 = 7, so **3D − 8C = 5**: there are always exactly **5 slack bits** after the last codeword bit, and the last codeword bit always lands in a module that also carries pad bits. Padding is therefore defined at the **bit level**:

> The module bitstream is the 8C codeword bits (MSB-first, per 5.0) followed by the first 5 bits of the repeating pattern `000111000111…` starting at phase 0 — that is, the pad bits are **0 0 0 1 1**.

Encoder and decoder both treat the 5 pad bits as fixed and meaningless: the encoder MUST emit exactly these bits (they are then masked like any data-region bits, per 5.4.3), and the decoder MUST ignore them. Their content is pinned only so that two encoders produce bit-identical symbols.

#### 5.4.3 Masking

Masks are XOR patterns applied to the 3-bit value of **every data-region module** — data, RS parity, and the 5 pad bits alike; function-region modules are never masked. Their purpose is unchanged: break up large same-color regions and accidental finder-lookalikes. Conditions use the (x, y) convention of 5.0 (x = column, y = row, absolute symbol coordinates):

| Mask | Condition (apply XOR when true) | XOR value |
|-----:|--------------------------------|-----------|
| m0 | never | `000` |
| m1 | (x + y) mod 2 = 0 | `111` |
| m2 | y mod 2 = 0 | `111` |
| m3 | x mod 2 = 0 | `101` |

**Scoring (normative):** for each of the four masks, paint the **complete candidate symbol** — all function patterns, the format word carrying *that candidate's* mask ID and recomputed parity bit, and the masked data region — so that every module of every candidate is defined at scoring time. (This ordering matters: the format word's low bits differ per candidate, and scoring an incomplete symbol lets two conforming encoders pick different masks.) Score each candidate:

> **Amended by A11 — `spec/SPEC.md` §5.3 (v1.1) is normative for scoring.** The rule below is the
> superseded v0.2 text, kept because the amendment log is only legible next to what it replaced.

Scoring is now computed over the **data region only**, with three terms: cumulative same-colour runs of length ≥ 3 (weight L − 2), uniform **2×2** data blocks (weight 3), and a per-channel skew term with a ⌊D/8⌋ tolerance. See SPEC §5.3 for the normative statement and the reasoning.

*Superseded v0.2 rule:*

- ~~**penalty₁** = the length of the longest run of same-colored consecutive modules, scanning every row and every column of the **entire symbol** (function region included — finder-lookalike suppression is the point);~~
- ~~**penalty₂** = the number of positions (x, y) with 0 ≤ x, y ≤ S−3 whose 3×3 block is entirely one color (overlapping blocks all count);~~
- ~~**score = penalty₁ + penalty₂.**~~

The encoder selects the **lowest score; ties break to the lowest mask index.** The chosen mask ID goes in the format word. The decoder never scores anything — it reads the mask ID and XORs it back out.

Note what went wrong, because it is a general lesson and not a typo: both v0.2 penalties were *correct as written* and *inert as specified*. Scoring the function region added an identical constant to every candidate — the calibration ring's 8-run and the finder cores' three 3×3 blocks — which pinned all four scores at 11–12 and let the tie-break silently choose m0, the mask whose condition is *never*. The machinery ran on every encode, cost four full symbol paints, and did nothing. It was caught by reading the `mask_scores` array in the golden vectors, which the encoder had been recording all along under the comment "for the curious."

#### 5.4.4 Interleaving

Interleaving operates on whole codewords and is specified with the block structure in 5.5.3.

### 5.5 Error correction

#### 5.5.1 The code

Reed-Solomon over GF(256) — the same field as QR, chosen deliberately so that reference implementations, tutorials, and test vectors are abundant. Pinned parameters:

| Parameter | Value |
|---|---|
| Field polynomial (primitive polynomial defining GF(256)) | `0x11D` = x⁸+x⁴+x³+x²+1 |
| Primitive element α | 2 (`0x02`) |
| Generator polynomial for p parity codewords | g(x) = ∏ᵢ₌₀^(p−1) (x − αⁱ), i.e. **fcr = 0** |
| Codeword structure per block | **systematic: data codewords first, parity appended** |

(These are `reedsolo`'s defaults — `RSCodec(p, fcr=0, prim=0x11D, generator=2)` — and QR-compatible, on purpose.) A worked test vector MUST live in `spec/constants.json` (data bytes → parity bytes for one small block) so a from-scratch port can verify fcr/α before anything else exists.

**Belt and braces:** the payload carries a CRC-16 (5.6.1). At extreme corruption, RS can occasionally "correct" its way to a confidently wrong answer; the CRC is the tripwire that turns a silent wrong decode into a clean failure.

#### 5.5.2 Parity budget and block structure

The parity fractions in 5.2 are targets; the exact counts are pinned by rule and by table. For total codewords C and level fraction f ∈ {0.125, 0.25, 0.40}:

> **Total parity P = 2 · round(f·C / 2)** (round half up), i.e. the nearest **even** integer to f·C. **Gross payload D_total = C − P.** (The even rounding is tidiness, not necessity: with n > 1 the per-block parity counts may still be odd — see the table — and a block with odd parity p corrects ⌊p/2⌋ errors, with the odd symbol contributing detection and erasure headroom instead. The tables below are the law; the formula records how they were derived.)
>
> **Block count n = ⌈C / 255⌉** (GF(256) block cap). Data codewords are split across the n blocks as evenly as possible, smaller blocks first; parity codewords likewise. Block b consists of its data codewords followed by its parity codewords.

The resulting frozen tables:

| Version | Data modules | C | Slack bits | n |
|--------:|---:|---:|---:|---:|
| V1 | 551 | 206 | 5 | 1 |
| V2 | 1063 | 398 | 5 | 2 |
| V3 | 1703 | 638 | 5 | 3 |
| V4 | 2471 | 926 | 5 | 4 |

| Version | Level | P | **Gross payload (bytes)** | Data per block | Parity per block |
|--------:|:--:|---:|---:|---|---|
| V1 | L | 26 | **180** | 180 | 26 |
| V1 | M | 52 | **154** | 154 | 52 |
| V1 | H | 82 | **124** | 124 | 82 |
| V2 | L | 50 | **348** | 174, 174 | 25, 25 |
| V2 | M | 100 | **298** | 149, 149 | 50, 50 |
| V2 | H | 160 | **238** | 119, 119 | 80, 80 |
| V3 | L | 80 | **558** | 186, 186, 186 | 26, 27, 27 |
| V3 | M | 160 | **478** | 159, 159, 160 | 53, 53, 54 |
| V3 | H | 256 | **382** | 127, 127, 128 | 85, 85, 86 |
| V4 | L | 116 | **810** | 202, 202, 203, 203 | 29, 29, 29, 29 |
| V4 | M | 232 | **694** | 173, 173, 174, 174 | 58, 58, 58, 58 |
| V4 | H | 370 | **556** | 139, 139, 139, 139 | 92, 92, 93, 93 |

Every per-block total is ≤ 255. **Payload is gross** — subtract the 8-byte envelope (5.6) for net user body.

**Pre-RS fill:** if the payload (envelope included) is shorter than D_total, it is padded up to D_total with the alternating fill codewords **`0xEC`, `0x11`, `0xEC`, …** (QR's pad bytes — arbitrary, proven, and free of color flats) before block splitting.

#### 5.5.3 Interleaving

With blocks B₀…Bₙ₋₁ (in the order defined in 5.5.2):

> Emit data codeword 0 of B₀, B₁, …, Bₙ₋₁; then data codeword 1 of each; and so on, **skipping blocks that have run out** (blocks may differ in length by one); then all parity codewords in the same round-robin order.

The result is the codeword stream serialized to bits per 5.0 and placed per 5.4.1. De-interleaving is the exact inverse; n and the per-block counts are fully determined by (version, ecc) from the format word. Interleaving spreads a localized smudge or glare spot across blocks instead of concentrating its damage in one.

### 5.6 Payload format

```
magic      2 bytes   0x50 0x38  ("P8")
fmt_ver    1 byte    payload-format version (currently 0x01)
type       1 byte    content type (table below)
length     2 bytes   body length, little-endian
body       n bytes
crc16      2 bytes   CRC-16/CCITT-FALSE over fmt_ver..body (5.6.1), little-endian
```

#### 5.6.1 CRC

> **CRC-16/CCITT-FALSE**: polynomial `0x1021`, initial value `0xFFFF`, no input reflection, no output reflection, final XOR `0x0000`. Computed over `fmt_ver`, `type`, `length`, and `body`, in that order (everything after the magic). Stored **little-endian**, like every other multi-byte field.
>
> Test vector: over the ASCII bytes `"123456789"` the CRC is **`0x29B1`** (stored as `B1 29`).

(Plain "CRC-16/CCITT" names at least four incompatible variants — CCITT-FALSE, XModem, Kermit, X-25. This one is CCITT-FALSE.)

#### 5.6.2 Content types

| Type | Meaning                | Body                                        |
|-----:|------------------------|---------------------------------------------|
| 0    | UTF-8 text             | raw text                                    |
| 1    | URL                    | UTF-8 URL (decoder offers "open")           |
| 2    | Wi-Fi credentials      | length-prefixed fields, see below           |
| 3    | Contact                | **reserved — undefined** (see below)        |
| 4    | Raw bytes              | arbitrary binary                            |
| 5    | Encrypted blob         | **reserved — undefined** (stretch, §13)     |

**Types 3 (contact) and 5 (encrypted blob) are reserved but undefined** — v0.1's "minimal key-value fields" was never a wire format. Until a future amendment defines them, encoders MUST NOT emit types 3 or 5, and decoders MUST handle them exactly like unknown types (below).

**Type 2 (Wi-Fi)** — 802.11 SSIDs are 0–32 arbitrary octets and may legally contain `0x00`, so NUL delimiters are unsound. Body:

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

Bit 7 (`0x80`) is the **hidden-network flag**, OR-ed onto the value. Other values 4–127: invalid.

**Unknown or reserved envelope types (3, 5, 6–255):** the decoder MUST NOT fail the whole decode; it reports the structured result `unknown payload type` and SHOULD offer the body as raw bytes (an old decoder meeting a newer code degrades gracefully).

---

## 6. Encoder pipeline

Deliberately boring. In order:

1. Build payload (header + body + CRC-16, per 5.6).
2. Pad the payload to the version/level's gross capacity with fill codewords `0xEC`, `0x11`, … (5.5.2); split into RS blocks; compute parity; interleave codewords (5.5.3).
3. Serialize to a bitstream (MSB-first, 5.0); append the 5 pad bits `0 0 0 1 1` (5.4.2); chop into 3-bit module symbols.
4. Lay out the symbol: paint function patterns, walk the placement path (5.4.1) painting data modules.
5. For each mask m0–m3: paint the complete candidate symbol — function patterns, the format word carrying that mask's ID and parity bit, and the masked data region — score per 5.4.3; keep the lowest score, ties to the lowest mask index.
6. Emit **PNG** (integer module scale, e.g. 12–16 px/module, plus quiet zone) and **SVG** (for crisp printing at any size). Determinism is defined at the module-matrix level (§11, M1) — PNG bytes may differ across zlib versions.

The encoder should be finishable in one to two evenings, and it will feel like the project is nearly done. It is not. See section 7.

---

## 7. Decoder pipeline

The project. Identical algorithm in the Python lab and the Kotlin port (§9.1 pins which numerics are shared); stages:

1. **Acquire** a frame; downscale to ≤ ~1080p on the long edge for speed.
2. **Luminance + adaptive threshold** (color is not yet trusted — Principle 2).
3. **Finder scan:** run-length scan rows and columns for the 1:1:3:1:1 ratio; cluster candidate centers; select triads forming a plausible right-angle geometry; reject impostors by size consistency.
4. **Provisional geometry (version-free).** Sub-pixel refine the three finder centers. Provisional module pitch = mean finder outer width / 7. Build a **provisional homography** from the three finder centers mapped to the *unit frame* — TL→(0,0), TR→(1,0), BL→(0,1) — plus the affine-parallelogram fourth point TR+BL−TL→(1,1). This frame needs no version knowledge.
5. **Version detection.** Walk the horizontal and vertical timing lines in the provisional frame, counting modules between the separators; each line yields S_candidate = count + 16. Also read **format copy 1** (its coordinates are version-independent; 5.3.3) as a hint. Resolution rule: if the two timing counts agree and yield a defined version (V1–V4), that is the candidate. If they disagree, and the copy-1 format word passes parity and names a defined version consistent with one of them, use it. Otherwise: structured failure **`version mismatch`**.
6. **Fourth corner and final homography.** With S known, the calibration patch's black ring (5.3.4) is at known module coordinates. Seed a local search with the parallelogram estimate — the seed can be off by multiple modules at 35°, since the parallelogram is exact only for affine maps — and refine the symbol's bottom-right corner against the ring's outer black-to-quiet-zone edges. Re-solve the DLT homography with all four corners in **module coordinates** (a small 8×8 linear solve — ~60 lines hand-rolled, no library required), then optionally refine against timing-line crossings.
7. **Format read (luminance only).** Sample all three format copies, take the per-bit 3-copy majority, check parity and field validity (5.3.3). The format version MUST equal the stage-5 version; mismatch is `version mismatch`. Failures: `format parity fail`, `format invalid`.
8. **Calibration.** Sample the 8 patch cells; derive per-channel high/low references and midpoint thresholds. Two checks gate them:

   - **Integrity check** (5.3.4): each channel classifies high in exactly its 4 known cells.
   - **Saturation check:** auto-exposure on a bright emissive display routinely clips white/yellow/cyan patch cells to the sensor ceiling while leaving channel *order* intact — so clipping can pass the integrity check while silently destroying the high references. A patch is treated as clipped when a channel's high–low separation is compressed against the sensor ceiling (its *low* references also reading near the ceiling) — a true high legitimately reading 255 by itself is fine. The ceiling value and exact trigger are lab-tunable constants in `constants.json`; this is decoder behavior, not symbology. (The Android app SHOULD also lock exposure via CameraX `Camera2Interop` / `CameraControl` where the device allows; the desktop lab logs clipped patch cells as a structured warning.)

   If either check fails, the decoder MAY attempt the **fallback**: per-channel 2-means clustering over all sampled data-module values, with the B/W function patterns as luminance anchors. The fallback **separates cleanly** iff, for every channel, the two cluster means differ by more than 2× the pooled within-cluster standard deviation (the factor 2 is a lab-tunable constant in `constants.json`). If it separates cleanly, decoding proceeds, and a successful decode is reported as **success with a `calibration fallback` flag**; otherwise — or if no fallback is attempted — the structured failure is **`calibration invalid`**. (The near-50/50 channel balance the fallback leans on is statistical, not guaranteed: m1/m2 force exact balance, but m0 masks nothing and m3 leaves G untouched — the RS-coded interleaved stream is pseudorandom in practice, which is precisely what the clean-separation criterion tests.)

   **Illumination gradients (SHOULD):** the patch samples the lighting at exactly one corner. Module thresholds SHOULD be gain-normalized against *local* luminance references taken along the timing lines (which cross the full symbol in both axes) and the finder/separator edges, rather than applied frame-globally — a desk-lamp gradient, off-axis screen falloff, or LCD viewing-angle shift makes bottom-right thresholds wrong at top-left. The exact normalization scheme is decoder-internal (tuned in the Phase A lab), not symbology.
9. **Module sampling:** for each grid cell, average a 3×3 pixel neighborhood at the cell **center** (never the edges — this is the chroma-subsampling defense); classify each channel against its threshold → 3 bits. Record per-module **confidence** = distance from threshold, per channel.
10. **Un-mask → de-interleave → RS decode per block → CRC check → parse payload.**
11. **Emit** result + the confidence map (feeds the debug heatmap and an auto-quality score).

Failure at any stage returns a structured reason ("no finder triad", "format parity fail", "RS block 2 unrecoverable"), never a bare false. The full taxonomy adds five reasons in v0.2: `format parity fail`, `format invalid`, `version mismatch`, `calibration invalid`, `unknown payload type` — and retires v0.1's `format vote split`, which is now unreachable (a per-bit majority over three copies cannot split). Structured failures are what make the debug suite useful and the field reports actionable.

*Non-normative, recorded for M4/M5: (a) per-module confidence from stage 9 SHOULD eventually feed the RS decoder as **erasures** — erasure correction is twice as strong as error correction and targets exactly the localized-glare case interleaving spreads out; (b) the pipeline is per-frame — the scan loop retries on the next frame, and cross-frame per-module confidence voting is the cheap unifying answer to OLED PWM banding, auto-exposure hunting, and moving glare. Neither changes the symbology.*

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
- `opencv-python` (capture, debug rendering, photo I/O), `numpy` (the spec-path numerics), `reedsolo` (RS in ~zero effort), `pillow` (PNG emit), `click` (CLI), `pytest`. SVG emission is ~30 lines of templated `<rect>` strings — Pillow has no SVG writer.
- CLI: `prism8 encode "text" -v 2 -e M -o out.png` · `prism8 decode photo.jpg --debug`
- `live_debug.py`: webcam harness with the numbered debug views

**Reference numerics.** cv2 is confined to capture, debug rendering (`imshow`, the flattened `warpPerspective` view), and photo I/O. The spec-path numerics — adaptive threshold, finder scan, DLT solve, center-point bilinear sampling — are hand-rolled in plain **float64 numpy**, mirroring the port target line-for-line, so M6 is a port rather than a reimplementation with different numerics. Float-determinism rules for that shared path: no `np.sum`/`np.mean` over non-integer arrays (numpy's pairwise summation orders operations differently from a naive scalar loop), no transcendentals (libm-dependent), only +, −, ×, ÷, √ in fixed evaluation order, doubles on both sides. *(This discipline is what let the port target change from TypeScript to Kotlin without touching the algorithm — Kotlin `Double` is IEEE-754 binary64, same as numpy float64 and JS numbers.)*

Iteration speed here is ~10× a device build. All algorithm development happens in the lab; the app only receives finished, tested logic.

### 9.2 Single source of truth

All spec constants live in **one `spec/constants.json`**, consumed by both the Python and Kotlin implementations: palette hex values; version/size tables; the 5.5.2 parity/block tables; format-word field encodings; mask XOR values; the RS test vector (data → parity for one small block); the CRC test vector; the calibration-fallback separation factor and saturation ceiling; per-version function-region bitmaps (generated cross-check data — the coordinate formulas in 5.3 remain the source of truth). Two hand-maintained copies of the same magic numbers is how ports rot.

Beyond constants: **`spec/test-vectors/`** holds golden files at every encode-path stage boundary (payload bytes → filled codewords → post-interleave stream → module-index stream → masked symbol matrix), generated by core-py and asserted by core-kt, so an interop mismatch localizes to a stage instead of presenting as "RS block unrecoverable" on every image.

### 9.3 Phase B — Android app (the shipping product)

Delivered. The codec is a plain JVM library; the app is a thin camera shell over it.

- **`core-kt/`** — the encoder/decoder as a **dependency-free Kotlin library**, mirroring `core-py/prism8` module-for-module: `Palette`, `Layout`, `Payload`, `Encode`, `Rs`, `Binarize`, `Finder`, `Homography`, `DecodeMatrix`, `Photo`. No Android imports, so it tests on the JVM without a device or emulator.
- **`android/`** — Gradle project `prism8-android`, `applicationId app.prism8`, `compileSdk`/`targetSdk` 34, `minSdk` 24, Kotlin `jvmTarget` 17. Screens: `MainActivity`, `ScanActivity` (camera + AR debug overlay), `CreateActivity` (encode on the phone). Wired to the codec by `include(":core")` with `projectDir = ../core-kt`, so there is exactly one copy of the codec.
- **Camera: CameraX 1.3.4** (`camera-core`, `camera-camera2`, `camera-lifecycle`, `camera-view`). CameraX absorbs the device-fragmentation problems that made the browser path expensive — lifecycle binding, rotation, and analysis-frame delivery are handled by the library rather than by us.
- **No third-party CV**, exactly as in the web plan: the same four primitives (adaptive threshold, run-length scan, DLT homography, bilinear sampling) are hand-rolled in Kotlin. The doctrine survived the pivot intact; only the host changed.
- **Build:** Gradle 8.10.2 via the committed wrapper (`.\gradlew :app:assembleDebug`), JDK 17. Kotlin core tests: `.\gradlew :core:test`.
- **Parity gate (§10.4):** `ParityScenesTest` decodes a committed 17-scene corpus and asserts bit-identical results against Python, alongside a 72-case RS differential against `reedsolo`. This is what makes two implementations a port rather than a rewrite.

**Why the pivot:** every hard problem in the subsection below is a *browser* problem, not a decoding problem — `getUserMedia` blocked inside in-app browsers, iOS standalone-PWA stream reacquisition, torch effectively Android-Chrome-only, HTTPS hosting required just to open a camera. None of it made a single symbol decode better. CameraX deletes the category. The Python lab, the spec, the golden vectors, and the reference-numerics determinism rules (§9.1) were all built to make the port target swappable, and that investment is precisely what made this a retarget rather than a restart.

#### 9.3-A Superseded — the pre-pivot web/PWA plan (kept for reference)

> **Cut 2026-08-19.** `web/` is parked in the tree, not deleted; `core-ts/` was never started and
> was superseded by `core-kt`. Retained because the analysis is sound and would be the starting
> point if a browser target is ever revived — and because the iOS notes below are the specific
> reasons it was cut.

- **Vite + TypeScript**; **Preact** (or plain TS) for the thin UI shell
- `core-ts/`: the encoder/decoder as a **dependency-free** TypeScript package — portable, testable, no framework contamination
- Camera: `getUserMedia({ video: { facingMode: "environment" } })` → hidden canvas (created with `{ willReadFrequently: true }`) → `getImageData` → decode loop in a **Web Worker** (UI stays at 60 fps). Frames are **transferred** to the worker (transferables or ImageBitmap), never structured-cloned — a plain `postMessage` clones ~8 MB per 1080p frame.
- **iOS realities — these decide M7's "first try" criterion:** in-app browsers (WhatsApp/Instagram/Facebook open links in WKWebView) block or break `getUserMedia` — detect the context and show an "open in Safari/Chrome" interstitial; the `<video>` element needs `playsinline muted autoplay`; installed (standalone) PWAs must re-acquire the stream on `visibilitychange`; torch via `applyConstraints` is effectively Android-Chrome-only.
- **No OpenCV.js.** It's ~8 MB and we need four primitives: adaptive threshold, run-length scan, DLT homography, bilinear sampling. All hand-rollable in a few hundred lines of typed-array TS, all educational. WASM remains an escape hatch if profiling ever demands it. The perf budget is stated **per frame-megapixel** (threshold and finder scan scale with frame pixels, not symbol size); dropping capture to 720p is the first lever, not WASM.
- Reed-Solomon: a small GF(256) implementation (~200 lines) — port it from the Python side; writing the tables yourself is half the fun
- **PWA** via `vite-plugin-pwa`: installable to home screen, offline-capable. Encoder included in the web app too, so codes can be *made* on a phone — screen-to-screen needs nothing else.
- Hosting: GitHub Pages / Cloudflare Pages (free, static). **HTTPS is mandatory for camera access**; `localhost` is exempt during dev.
- Nice-to-haves where supported: torch and zoom via `MediaStreamTrack` capabilities (see the iOS note above); Web Share API for decoded payloads.

### 9.4 Repository layout

```
Project H.C.C.B/
├── README.md                # LIVE STATUS — read before this document
├── Master-PRISM-8_Project_Description.md
├── PRISM-8_*-Archive-Obsolete.md   # superseded drafts, kept for history
├── spec/
│   ├── SPEC.md              # the law, v1.0 frozen
│   ├── constants.json       # single source of truth
│   └── test-vectors/        # v1-M, v2-H, v4-L — golden files per encode stage
├── core-py/                 # Phase A reference lab
│   ├── prism8/              # palette, layout, rs, payload, encode, decode, render,
│   │                        #   cli, binarize, finder, homography, photo, debugviz
│   ├── tools/               # gen_constants, gen_vectors, gen_parity, live_debug,
│   │                        #   photo_battery, screenshot_battery, grayscale_probe
│   └── tests/               # pytest: round-trip, failure taxonomy, spec-sync guards
├── core-kt/                 # SHIPPING CODEC — Kotlin port, :core module
│   └── src/test/resources/  # 17-scene parity corpus + rs_differential fixtures
├── android/                 # SHIPPING APP — CameraX, :app, v0.2.1
├── core-ts/                 # SUPERSEDED by core-kt — stub kept as a marker
├── web/                     # PARKED — pre-pivot browser skeleton
└── assets/                  # samples, debug-view captures, real-photo corpus
```

---

## 10. Testing strategy

1. **Round-trip matrix:** every version × ECC level × randomized payloads, encode→decode in memory — in **both directions across implementations**: Python↔Python, Kotlin↔Kotlin, Python-encode→Kotlin-decode, and Kotlin-encode→Python-decode (the app encodes too, via `CreateActivity`, and 5.4.2's bit-exact encoding is otherwise untested cross-implementation). Trivial and merciless.
2. **Synthetic distortion battery:** programmatic augmentations of clean renders — rotation (≤ 35°), perspective skew, Gaussian blur, sensor noise, JPEG compression, brightness/contrast shifts, simulated white-balance casts, **PWM banding, clipped highlights, and blue attenuation (Night Shift)**. The augmentation RNG is **seeded per cell** so the gate is deterministic, and the grid includes **combined-distortion cells** (perspective + blur + tungsten cast together — per-axis-only passes CI while failing the kitchen table). CI gate (provisional): ≥ 95% decode at moderate settings, with a published success-matrix per distortion axis so regressions have coordinates — and **wrong decodes tracked as a separate metric required to be zero** (CRC-passing garbage is worse than a clean failure).
3. **Real-photo corpus:** committed to `assets/`, grown continuously via the one-keypress rule (§8). Checklist coverage: steep angles, kitchen tungsten light, direct sunlight, glare on glossy screen, **the scanning phone's own reflection in the displaying phone's screen** (present in essentially every screen-to-screen attempt), crumpled print, distance extremes.
4. **Cross-implementation parity:** the Kotlin port must produce bit-identical decodes on the entire golden corpus before it is considered a port rather than a rewrite. The corpus is stored as **profile-stripped lossless PNG** (or raw RGB dumps), and the parity gate runs on the **plain JVM** (`ParityScenesTest`, no device or emulator), feeding byte-identical RGB buffers to core-py and core-kt — no camera, no JPEG decode, no platform image pipeline inside the gate (JPEG decoders are not bit-exact across libraries, and image stacks apply ICC transforms that cv2 ignores). The live camera path is judged on real-world success rate only. When payloads diverge, the `spec/test-vectors/` stage boundaries (§9.2) localize the divergence.
5. **Print torture sheet:** a generated PDF with codes at multiple physical sizes and ECC levels — print, photograph, feed the corpus.

---

## 11. Roadmap & milestones

Effort in "evenings" — honest estimates, not aspirations.

| Milestone | Deliverable | Acceptance criteria | Effort |
|-----------|-------------|---------------------|--------|
| **M0 — Spec freeze** | `SPEC.md` v1.0: transcribe §5–§7 and freeze | Encoder and decoder can be written from the spec alone, without asking the author anything | 2–4 evenings |
| **M1 — Encoder** | `prism8 encode` → valid PNG/SVG | Renders all versions/ECC levels; masks score & apply per 5.4.3; output is deterministic **at the module-matrix level** | 1–2 evenings |
| **M2 — Perfect-image decode** | Decode our own PNG fed straight back in | 100% round-trip matrix pass | 2–3 evenings |
| **M3 — Screenshot decode** | Decode screen captures (scaled, resampled) | ≥ 99% on screenshot battery | 1–2 evenings |
| ~~**M3½ — Web walking skeleton**~~ | ~~getUserMedia → canvas → worker → overlay rectangle~~ | — | **CUT 2026-08-19** with the browser target |
| **M4 — Angled photo decode** | Homography + calibration + full CV chain | ≥ 90% on real-photo corpus at ≤ 35° angle, indoor light | **the swamp**: 1–3 weeks of evenings |
| **M5 — Print + bad light** | Robustness pass on paper | ≥ 85% on printed corpus, mixed lighting, ECC-H | second swamp, shorter |
| **M6 — Kotlin port** *(was: TS port)* | `core-kt` at parity | Bit-identical decodes on golden corpus vs Python (§10.4) | 3–5 evenings* |
| **M7 — Android ship** *(was: PWA ship)* | Sideloaded Android app | A family member decodes a code unassisted, first try, on their own phone | 2–4 evenings |
| **M8+** | Stretch goals | — | open-ended |

> **This table is the original plan, not the current state.** M6 and M7 were retargeted from
> TypeScript/PWA to Kotlin/Android on 2026-08-19 and both are delivered; M3½ was cut outright.
> The effort column is kept as the honest original estimate, not as a record of what it took.
> **`README.md` carries the live milestone status**, including the M4 battery results, the M6
> parity-gate numbers, and the shipped APK version.

\* M6's estimate is credible only with the reference-numerics split (§9.1) and the stage-boundary vectors (§9.2) in place; without them, plan for 1–2 weeks of parity debugging.

M3½ exists because the platform risks (camera acquisition, worker frame transport, iOS quirks) owe nothing to decoder maturity and everything to the browser — discovering them at M7 converts "2–4 evenings" into a support call. M4 deserves its reputation. It is roughly the size of M1–M3 combined, it will not feel like it should be, and morale management is a legitimate engineering concern. The debug suite exists primarily so M4 is survivable.

---

## 12. Risks & mitigations

| Risk | Effect | Mitigation |
|------|--------|-----------|
| Auto white balance | Camera "corrects" the rainbow into mush | Calibration patch (per-frame reference); lock AWB where the platform allows |
| Chroma subsampling (4:2:0) | Color resolution is half of luma → density win shrinks | Sample module **centers** only; recommend ≥ ~10 px/module at capture; screen-to-screen as primary path |
| Blue ↔ black confusion | Dominant misread pair (blue is dim and noisy) | Calibration thresholds per channel; RS budget; blue in LSB; channel-isolation debug view to monitor |
| Glare (glossy screens/paper) | Localized total loss | Interleaving spreads damage; ECC-H for print; matte paper recommendation; calibration saturation check + fallback (§7 stage 8) if the glare lands on the patch |
| Moiré (screen photographing screen) | Interference patterns over modules | Center sampling tolerates slight defocus; slight distance/defocus actually helps |
| Cheap printer gamut | Cyan/blue and magenta/red drift together | Torture-sheet testing per printer; calibration absorbs uniform shifts; ECC absorbs the rest |
| Non-uniform lighting (desk-lamp gradient, off-axis screen falloff) | Corner-derived thresholds wrong far from the patch | Local gain normalization against timing-line/finder references (§7 stage 8, SHOULD) |
| Night Shift / blue-light filters on the displaying phone | Extreme settings roughly halve blue output, collapsing the blue high–low separation itself | Blue-attenuation axis in the synthetic battery (§10.2); confidence gating; (future) nearest-prototype classification |
| Low light noise | Channel thresholds smear | Confidence gating: refuse + report rather than guess; torch via CameraX (the pivot removed the Android-Chrome-only caveat that applied to the browser target — §9.3) |
| RS miscorrect at extreme damage | Confidently wrong output | Payload CRC-16 tripwire (5.5.1) |
| Scope creep | v0.3 designed before v0.2 decodes | M0 freeze discipline; stretch list (§13) as the official parking lot |

---

## 13. Stretch goals (the official parking lot)

- **Animated mode:** cycle frames on-screen with a fountain code (LT-style) so frames can arrive in any order; camera watches until enough arrive. Multi-KB payloads. Caveats: rolling shutter, frame sync — a real project of its own.
- **Encrypted payload (type 5):** libsodium sealed box; share the keys in person. Family-gossip grade privacy, and a nice excuse to learn NaCl. (Type 5 is reserved-undefined until this is built — 5.6.2.)
- **Contact payload (type 3):** define the vCard-lite wire format. (Reserved-undefined until then — 5.6.2.)
- **Aesthetic themes:** decorative frames and palettes *outside* the data area; possibly a logo hole in the center paid for from ECC headroom (as QR-with-logo does), capped at ~15% area.
- **Sticker sheets:** SVG → print service; physical PRISM-8s on laptops as a conversation starter/liability.
- **UI localization:** DA/EN toggle in the Android app (Android resource qualifiers, `values-da/`).

---

## 14. Glossary

- **Module** — one colored square; the atomic 3-bit unit.
- **Symbology** — a barcode format specification; the rules of the visual language.
- **Finder pattern** — the B/W bullseye used to locate and orient the symbol.
- **Quiet zone** — mandatory blank margin around the symbol.
- **Homography** — the 3×3 transform mapping the photographed quadrilateral back to a square; the perspective un-warp.
- **Codeword** — an 8-bit unit of the RS-protected stream.
- **Mask** — a reversible XOR pattern applied to data modules to prevent problematic visual structures.
- **Erasure** — a codeword position flagged as unreliable before RS decoding; RS corrects twice as many erasures as errors.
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

## 16. v0.2 amendment log

Changes from v0.1, made after an external design review (full delta with rationale in `PRISM-8_Spec_Amendments_v0.2-draft.md`; the v0.1 original is archived alongside it):

| # | Change |
|---|--------|
| A1 | New §5.0: coordinate, color, and bit-order conventions |
| A2 | Format strip redesigned: three spatially separated 8-module copies (24 modules, down from 48 — the v0.1 layout did not physically fit) with exact coordinates, field mappings, odd-majority vote |
| A3 | Calibration patch gains a black outer ring (48 modules, up from 24): fourth-corner landmark, alignment surrogate, luminance-domain orientation |
| A4 | Net module budget unchanged by A2+A3; capacity table now exact (551/1063/1703/2471 data modules) |
| A5 | Mask table fixed (m3 = "x even"; v0.1 duplicated m1's condition), coordinates defined, scoring on complete candidate symbols, tie-break pinned |
| A6 | Placement path made normative and stateless |
| A7 | Bit packing defined at the bit level, including the universal 5-bit tail |
| A8 | RS fully pinned: field poly 0x11D (v0.1 mislabeled it the generator polynomial), α=2, fcr=0, exact parity/block tables, interleave order, 0xEC/0x11 pre-RS fill |
| A9 | CRC pinned as CCITT-FALSE with test vector; Wi-Fi body length-prefixed with enumerated auth values; types 3 and 5 reserved-undefined |
| A10 | Decoder stages 4–8 rewritten as an explicit version-free bootstrap; version precedence rule; calibration integrity/saturation checks and fallback semantics; failure taxonomy updated |

**Post-freeze amendments (against `spec/SPEC.md`):**

| # | Change | Spec version |
|---|--------|--------------|
| A11 | **Mask scoring rebuilt.** Scoring moved to the **data region only**; penalty₁ became a cumulative run sum (L − 2 for maximal same-colour runs L ≥ 3) instead of a single longest-run figure; penalty₂ became a **2×2** uniform-block test at QR's N2 weight of 3, correcting a 3×3 mis-transcription that at 8 colours fired about once in 25,000 symbols; new penalty₃ penalises per-channel skew beyond ⌊D/8⌋, making §7 stage 8's dependency on channel balance explicit. **Effect:** under v1.0 all four candidates scored 11–12 on essentially every symbol and the tie-break handed each one to m0 (condition: *never*), so masking never applied. Post-A11 no candidate set ties, and mask choice spreads across all four. Encoder-side only — the decoder reads the mask ID and never scores, so **v1.0 symbols still decode**. Golden vectors and the parity corpus regenerated; core-py 157 tests and core-kt 15 tests pass, parity gate included. | v1.0 → **v1.1** |

**Frozen (no ≈ remains):** all function-pattern coordinates at every version; format word layout, encodings, placement, vote and parity semantics; mask conditions, coordinates, scoring, tie-break; placement path; bit order at both seams; pad bits; RS parameters, parity counts, block structure, interleave order, pre-RS fill; CRC variant and byte order; Wi-Fi body layout and auth values; reserved status of types 3 and 5; decoder bootstrap order and version precedence; calibration checks and fallback semantics; the failure-reason taxonomy.

**Still open (tracked, deliberately undecided):** alignment anchors for V3/V4 beyond the patch ring — if M5 print testing at 45×45+ shows mid-symbol grid drift from lens distortion or paper curl, the decision (interior anchors vs scoping V3/V4 to screen-to-screen) is made *then*, on evidence; nearest-prototype color classification as an alternative to per-channel thresholds (decoder-internal, no symbology change — evaluate in the lab); the exact illumination-gradient normalization scheme (stage 8 pins the SHOULD, the lab picks the math); wire formats for payload types 3 and 5; multi-frame voting details; erasure decoding details; the provisional ≥95% CI gate threshold (§10.2).

---

*PRISM-8 spec v0.2 draft — next action: M0 = transcribe §5–§7 into `SPEC.md` v1.0 and freeze (2–4 evenings).*
