# PRISM-8 — Spec amendments, v0.2 draft

**Replacement text for sections 5.3–5.6 and 7 of the project description, plus one new section (5.0).**

Status: draft for M0. Each amendment below is marked with the finding it resolves. Where this document and the v0.1 project description disagree, this document wins. Numbers in this document carry **no ≈**: they are computed, not estimated, and are intended to be frozen as-is at M0.

**Summary of what changed and why:**

| # | Change | Resolves |
|---|--------|----------|
| A1 | New section 5.0: coordinate, color, and bit-order conventions | undefined (x,y), undefined bit order at both seams |
| A2 | Format strip redesigned: three spatially separated 8-module copies (24 modules total, down from 48) with exact cell coordinates, field mappings, and vote semantics | format strip did not physically fit; layout, parity, mappings, tie-break all undefined |
| A3 | Calibration patch gains a black outer ring (48 modules, up from 24) with exact coordinates | fourth corner was white-on-white; patch coordinates unspecified; no interior luminance landmark |
| A4 | **Net module budget unchanged**: A2 frees 24 modules, A3 spends 24 — v0.1's data-module counts survive exactly; payload capacities land within ±1 of the old ≈ values and are now exact (5.5.2) | — |
| A5 | Mask table fixed (m3 condition corrected), coordinates defined, scoring and tie-break pinned | m1/m3 duplicate condition; (x,y) undefined; penalty rule unimplementable |
| A6 | Placement path made normative (one-line rule, direction tied to physical row parity) | serpentine underdetermined (row 6 has zero data cells) |
| A7 | Bit packing defined at the bit level, including the 5-bit tail every version has | pad rule could not describe a slack that straddles a module |
| A8 | RS fully pinned: field poly vs generator poly terminology, α, fcr, parity rounding rule, exact per-version block tables, interleave order, pre-RS fill | 0x11D mislabeled; fcr/α/block-split/interleave unspecified; non-integer parity counts |
| A9 | CRC-16 variant pinned with test vector; Wi-Fi payload made length-prefixed; auth_byte enumerated; unknown-type behavior defined | CRC-16/CCITT ambiguity; NUL-delimiter breakage on legal SSIDs |
| A10 | Decoder stages 4–8 rewritten as an explicit bootstrap; version precedence rule; patch integrity check; new failure reasons | pipeline circularity (5.3 vs stage 4); three version sources with no precedence |

---

## 5.0 Conventions (new section)

These conventions are normative for every other section.

**Coordinates.** A module is addressed as **(x, y)** where **x is the column index** and **y is the row index**, both **0-indexed from the top-left module** of the symbol, in absolute symbol coordinates (the quiet zone has no coordinates; it lies outside the symbol). The symbol spans x = 0..S−1, y = 0..S−1 with S = 21 + 8·v.

**Luminance encoding.** In all black/white function patterns, **black = 1, white = 0**.

**Bit order.** All bit streams are **MSB-first** everywhere:

- Each data module contributes 3 bits appended to the stream in the order **R, G, B** (R first). This matches 5.1: R is the MSB of the module's palette index, B the LSB.
- When the module bitstream is chopped into 8-bit codewords, the first bit of the stream is the **most significant bit** of the first codeword.
- When the codeword stream is serialized back into 3-bit module symbols (encoder direction), the most significant bit of each codeword is emitted first.

**Multi-byte integers** in the payload envelope are little-endian (as in v0.1 §5.6); this now explicitly includes the `crc16` field.

---

## 5.3 Symbol anatomy (replacement)

### 5.3.1 Finder patterns

Three 7×7 concentric black/white bullseyes (outer ring black, then white, then a 3×3 black core), producing the 1:1:3:1:1 scanline ratio, at:

- **Top-left (TL):** x = 0..6, y = 0..6
- **Top-right (TR):** x = S−7..S−1, y = 0..6
- **Bottom-left (BL):** x = 0..6, y = S−7..S−1

**Separators** (all white, 15 modules per finder, 45 total):

- TL: row y = 7, x = 0..7, plus column x = 7, y = 0..6
- TR: row y = 7, x = S−8..S−1, plus column x = S−8, y = 0..6
- BL: row y = S−8, x = 0..7, plus column x = 7, y = S−7..S−1

### 5.3.2 Timing lines

- **Horizontal:** row y = 6, x = 8..S−9 (S−16 modules)
- **Vertical:** column x = 6, y = 8..S−9 (S−16 modules)

**Phase:** the module at index 8 is **black**, then strictly alternating. Because S−17 = 8v+4 is always even, both end modules (at index 8 and index S−9) are black at every version — each timing line begins and ends dark against the adjacent white separator.

### 5.3.3 Format strip *(amended — A2)*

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

(All cell lists above are (x,y). None of these cells collides with a finder, separator, timing line, or the calibration patch at any version; see the function-region map in 5.3.5.)

**Decoding and vote semantics:** sample all 24 modules; for each bit position take the **majority of the three copies** (3 is odd — a tie is impossible). Then check: (a) even parity over the voted word — failure is the structured error `format parity fail`; (b) field validity (version ∈ 1..4, ecc ≠ 11) — failure is `format invalid`. Copy 1 occupies version-independent coordinates and MAY be read alone as a bootstrap hint before S is known (see stage 5 of §7); the normative format value is always the 3-copy vote.

*Design note: v0.1's "8 bits × 3 repetitions × 2 copies = 48 modules along the TL separator edges" did not fit — those edges hold exactly 15 usable modules. Three separated copies restore the redundancy rationale (localized damage kills at most one copy), make the vote count odd, and halve the cost.*

### 5.3.4 Calibration patch *(amended — A3)*

The patch sits **flush in the bottom-right corner** of the symbol and now consists of three nested layers, outside in:

1. **Black ring**, 1 module thick: the perimeter of the rectangle x = S−8..S−1, y = S−6..S−1 (8×6 modules, 24 ring modules).
2. **White ring**, 1 module thick: the perimeter of x = S−7..S−2, y = S−5..S−2 (6×4 modules, 16 ring modules).
3. **Color cells**, 4×2: x = S−6..S−3, y = S−4..S−3, holding all 8 palette colors in index order **in the canonical (un-rotated) frame**: top row y = S−4 is 0,1,2,3 left to right; bottom row y = S−3 is 4,5,6,7.

Total footprint: 8×6 = **48 modules**.

The black ring is new, and it earns its 24 modules three times over:

- **It gives the fourth corner a real landmark.** The symbol's bottom-right corner (S−1, S−1) is now the corner of a black ring against the white quiet zone — a high-contrast luminance edge in both directions, findable and sub-pixel-refinable before any color knowledge exists (Principle 2). In v0.1 the corner was the patch's white border dissolving into the white quiet zone: a non-edge that could not be localized at all.
- **It is an alignment-pattern surrogate**: a dark rectangular ring of known size at a known module position, in the quadrant farthest from all three finders — exactly where homography extrapolation error is largest.
- **It is an orientation checksum from luminance alone**: the corner that has a ring instead of a 1:1:3:1:1 bullseye is the bottom-right corner, before a single color is trusted. The asymmetric color order inside remains a second, color-domain orientation check.

The patch's other two duties (white-balance reference, per-channel threshold source) are unchanged. The known structure adds a normative **integrity check**: among the 8 color cells, each channel must classify high in **exactly 4 cells, in the known positions** (R high in cells 4–7; G high in 2,3,6,7; B high in 1,3,5,7). If the check fails, the decoder MUST NOT proceed on the raw patch thresholds; it MAY attempt the fallback defined in stage 8 of §7, and emits the structured failure `calibration invalid` only if the fallback is not attempted or does not separate cleanly (stage 8 defines both the criterion and the success semantics).

### 5.3.5 Function-region map and module budget *(amended — A4)*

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

*These are the exact values behind v0.1's ≈550/1060/1700/2470. The format strip shrank by 24 modules and the calibration patch grew by 24: the totals are unchanged, so v0.1's data-module counts are preserved exactly (payload capacities land within ±1 of the old ≈ values; 5.5.2 has the exact numbers).*

**Quiet zone:** unchanged — minimum 2 modules of white on all four sides. Still non-negotiable.

---

## 5.4 Data placement, masking, interleaving (replacement)

### 5.4.1 Placement path *(amended — A6)*

Normative, and deliberately a pure function of the region map with no per-row state:

> For y = 0, 1, …, S−1: if **y is even**, visit x = 0, 1, …, S−1 ascending; if **y is odd**, visit x = S−1, …, 1, 0 descending. Emit the cell **iff it is not in the function region** (5.3.5).

The k-th emitted cell carries the k-th 3-bit symbol of the module bitstream. Note the direction is tied to the **physical row parity**, not to a count of previously visited rows: a row containing zero data cells (row 6 at every version is entirely finder/separator/timing) consumes no symbols and does **not** flip the direction state, because there is no direction state.

### 5.4.2 Bit packing and padding *(amended — A7)*

Let D be the number of data modules and C = ⌊3D/8⌋ the codeword count. At every version D mod 8 = 7, so **3D − 8C = 5**: there are always exactly **5 slack bits** after the last codeword bit, and the last codeword bit always lands in a module that also carries pad bits. Padding is therefore defined at the **bit level**:

> The module bitstream is the 8C codeword bits (MSB-first, per 5.0) followed by the first 5 bits of the repeating pattern `000111000111…` starting at phase 0 — that is, the pad bits are **0 0 0 1 1**.

Encoder and decoder both treat the 5 pad bits as fixed and meaningless: the encoder MUST emit exactly these bits (they are then masked like any data-region bits, per 5.4.3), and the decoder MUST ignore them. Their content is pinned only so that two encoders produce bit-identical symbols.

### 5.4.3 Masking *(amended — A5)*

Masks are XOR patterns applied to the 3-bit value of **every data-region module** — data, RS parity, and the 5 pad bits alike; function-region modules are never masked. Conditions use the (x, y) convention of 5.0 (x = column, y = row, absolute symbol coordinates):

| Mask | Condition (apply XOR when true) | XOR value |
|-----:|--------------------------------|-----------|
| m0 | never | `000` |
| m1 | (x + y) mod 2 = 0 | `111` |
| m2 | y mod 2 = 0 | `111` |
| m3 | **x mod 2 = 0** | `101` |

*(v0.1 gave m3 the same condition as m1 — a copy-paste error. m3 is the column-stripe complement of m2's row stripes, with a channel mix that flips R and B but not G.)*

**Scoring (normative):** for each of the four masks, paint the **complete candidate symbol** — all function patterns, the format word carrying *that candidate's* mask ID and recomputed parity bit, and the masked data region — so that every module of every candidate is defined at scoring time. (This ordering matters: the format word's low bits differ per candidate, and scoring an incomplete symbol lets two conforming encoders pick different masks.) Score each candidate:

- **penalty₁** = the length of the longest run of same-colored consecutive modules, scanning every row and every column of the **entire symbol** (function region included — finder-lookalike suppression is the point);
- **penalty₂** = the number of positions (x, y) with 0 ≤ x, y ≤ S−3 whose 3×3 block is entirely one color (overlapping blocks all count);
- **score = penalty₁ + penalty₂.**

The encoder selects the **lowest score; ties break to the lowest mask index.** The chosen mask ID goes in the format word. The decoder never scores anything — it reads the mask ID and XORs it back out.

### 5.4.4 Interleaving *(amended — A8)*

See 5.5.3. (Interleaving operates on whole codewords and is specified with the block structure.)

---

## 5.5 Error correction (replacement)

### 5.5.1 The code *(amended — A8)*

Reed-Solomon over GF(256). Pinned parameters:

| Parameter | Value |
|---|---|
| Field polynomial (primitive polynomial defining GF(256)) | `0x11D` = x⁸+x⁴+x³+x²+1 |
| Primitive element α | 2 (`0x02`) |
| Generator polynomial for p parity codewords | g(x) = ∏ᵢ₌₀^(p−1) (x − αⁱ), i.e. **fcr = 0** |
| Codeword structure per block | **systematic: data codewords first, parity appended** |

*(v0.1 called 0x11D the "generator polynomial" — it is the field polynomial; the generator polynomial is the g(x) above. These parameters are `reedsolo`'s defaults (`RSCodec(p, fcr=0, prim=0x11D, generator=2)`) and QR's field, on purpose.)*

A worked test vector MUST live in `spec/constants.json` (data bytes → parity bytes for one small block) so a from-scratch port can verify fcr/α before anything else exists.

### 5.5.2 Parity budget and block structure *(amended — A8)*

The parity fractions are targets; the exact counts are pinned by rule and by table. For total codewords C and level fraction f ∈ {0.125, 0.25, 0.40}:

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

Every per-block total is ≤ 255. These values match v0.1's ≈-table within ±1 everywhere; they are now exact and frozen. **Note:** the payload column is gross capacity — subtract the 8-byte envelope (5.6) for net user body (e.g. V1@M carries 146 net bytes).

**Pre-RS fill:** if the payload (envelope included) is shorter than D_total, it is padded up to D_total with the alternating fill codewords **`0xEC`, `0x11`, `0xEC`, …** (QR's pad bytes — arbitrary, proven, and free of color flats) before block splitting.

### 5.5.3 Interleaving *(amended — A8)*

With blocks B₀…Bₙ₋₁ (in the order defined in 5.5.2):

> Emit data codeword 0 of B₀, B₁, …, Bₙ₋₁; then data codeword 1 of each; and so on, **skipping blocks that have run out** (blocks may differ in length by one); then all parity codewords in the same round-robin order.

The result is the codeword stream serialized to bits per 5.0 and placed per 5.4.1. De-interleaving is the exact inverse; n and the per-block counts are fully determined by (version, ecc) from the format word.

The CRC-16 tripwire rationale is unchanged from v0.1.

---

## 5.6 Payload format (replacement)

Envelope unchanged from v0.1 (magic `0x50 0x38`, fmt_ver `0x01`, type, length little-endian, body, crc16) — with these pins:

### 5.6.1 CRC *(amended — A9)*

> **CRC-16/CCITT-FALSE**: polynomial `0x1021`, initial value `0xFFFF`, no input reflection, no output reflection, final XOR `0x0000`. Computed over `fmt_ver`, `type`, `length`, and `body`, in that order (everything after the magic). Stored **little-endian**, like every other multi-byte field.
>
> Test vector: over the ASCII bytes `"123456789"` the CRC is **`0x29B1`** (stored as `B1 29`).

*(Plain "CRC-16/CCITT" names at least four incompatible variants — CCITT-FALSE, XModem, Kermit, X-25. This one is CCITT-FALSE.)*

### 5.6.2 Content types *(amended — A9)*

Types 0 (UTF-8 text), 1 (URL), and 4 (raw bytes) are unchanged. **Types 3 (contact) and 5 (encrypted blob) are reserved but undefined** — v0.1 never specified their bodies ("minimal key-value fields" is not a wire format). Until a future amendment defines them, encoders MUST NOT emit types 3 or 5, and decoders MUST handle them exactly like unknown types (below). **Type 2 (Wi-Fi) is respecified** — 802.11 SSIDs are 0–32 arbitrary octets and may legally contain `0x00`, so NUL delimiters are unsound. New body:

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

**Unknown or reserved envelope types (3, 5, 6–255):** the decoder MUST NOT fail the whole decode; it reports the structured result `unknown payload type` and SHOULD offer the body as raw bytes (a v0.1 decoder meeting a v0.2 code degrades gracefully).

---

## 7. Decoder pipeline, stages 4–8 (replacement) *(amended — A10)*

Stages 1–3 (acquire, luminance + adaptive threshold, finder scan) are unchanged. The v0.1 ordering hid a circular dependency: stage 4 refined the fourth corner against the calibration patch, whose module coordinates depend on the version, which was not determined until stage 6. (The v0.1 §5.3 sentence "the decoder must know the version and mask before it can even locate the calibration patch" was also half wrong: the mask is irrelevant — function regions are never masked.) The stages below make the bootstrap explicit; each learns exactly what the next one needs:

**4. Provisional geometry (version-free).** Sub-pixel refine the three finder centers. Provisional module pitch = mean finder outer width / 7. Build a **provisional homography** from the three finder centers mapped to the *unit frame* — TL→(0,0), TR→(1,0), BL→(0,1) — plus the affine-parallelogram fourth point TR+BL−TL→(1,1). This frame needs no version knowledge.

**5. Version detection.** Walk the horizontal and vertical timing lines in the provisional frame, counting modules between the separators; each line yields S_candidate = count + 16. Also read **format copy 1** (its coordinates are version-independent; 5.3.3) as a hint. Resolution rule:

> If the two timing counts agree and yield a defined version (V1–V4), that is the candidate. If they disagree, and the copy-1 format word passes parity and names a defined version consistent with one of them, use it. Otherwise: structured failure **`version mismatch`**.

**6. Fourth corner and final homography.** With S known, the calibration patch's black ring (5.3.4) is at known module coordinates. Seed a local search with the parallelogram estimate — the seed can be off by multiple modules at 35°, since the parallelogram is exact only for affine maps — and refine the symbol's bottom-right corner against the ring's outer black-to-quiet-zone edges. Re-solve the DLT homography with all four corners in **module coordinates**, then optionally refine against timing-line crossings.

**7. Format read (luminance only).** Sample all three format copies, take the per-bit 3-copy majority, check parity and field validity (5.3.3). The format version MUST equal the stage-5 version; mismatch is `version mismatch`. Failures: `format parity fail`, `format invalid`.

**8. Calibration.** Sample the 8 patch cells; derive per-channel high/low references and midpoint thresholds. Two checks gate them:

- **Integrity check** (5.3.4): each channel classifies high in exactly its 4 known cells.
- **Saturation check:** auto-exposure on a bright emissive display routinely clips white/yellow/cyan patch cells to the sensor ceiling while leaving channel *order* intact — so clipping can pass the integrity check while silently destroying the high references. A patch is treated as clipped when a channel's high–low separation is compressed against the sensor ceiling (its *low* references also reading near the ceiling) — a true high legitimately reading 255 by itself is fine. The ceiling value and exact trigger are lab-tunable constants in `constants.json`; this is decoder behavior, not symbology. (The web app SHOULD also request locked/manual exposure via `getUserMedia` constraints where the platform allows; the desktop lab logs clipped patch cells as a structured warning.)

If either check fails, the decoder MAY attempt the **fallback**: per-channel 2-means clustering over all sampled data-module values, with the B/W function patterns as luminance anchors. The fallback **separates cleanly** iff, for every channel, the two cluster means differ by more than 2× the pooled within-cluster standard deviation (the factor 2 is a lab-tunable constant in `constants.json`). If it separates cleanly, decoding proceeds, and a successful decode is reported as **success with a `calibration fallback` flag**; otherwise — or if no fallback is attempted — the structured failure is **`calibration invalid`**. (The near-50/50 channel balance the fallback leans on is statistical, not guaranteed: m1/m2 force exact balance, but m0 masks nothing and m3 leaves G untouched — the RS-coded interleaved stream is pseudorandom in practice, which is precisely what the clean-separation criterion tests.)

**Illumination gradients (SHOULD):** the patch samples the lighting at exactly one corner. Module thresholds SHOULD be gain-normalized against *local* luminance references taken along the timing lines (which cross the full symbol in both axes) and the finder/separator edges, rather than applied frame-globally — a desk-lamp gradient, off-axis screen falloff, or LCD viewing-angle shift makes bottom-right thresholds wrong at top-left. The exact normalization scheme is decoder-internal (tuned in the Phase A lab), not symbology.

Stages 9–11 are unchanged. The failure taxonomy gains five reasons: `format parity fail`, `format invalid`, `version mismatch`, `calibration invalid`, `unknown payload type` — and retires v0.1's example reason `format vote split`, which is now unreachable (a per-bit majority over three copies cannot split).

*Non-normative, recorded for M4/M5: (a) per-module confidence from stage 9 SHOULD eventually feed the RS decoder as **erasures** — erasure correction is twice as strong as error correction and targets exactly the localized-glare case interleaving spreads out; (b) the pipeline is per-frame — the scan loop retries on the next frame, and cross-frame per-module confidence voting is the cheap unifying answer to OLED PWM banding, auto-exposure hunting, and moving glare. Neither changes the symbology.*

---

## Consequential edits elsewhere (not full replacements)

- **§5.2 capacity table:** replace **all three numeric columns** with the exact values now frozen — data modules 551/1063/1703/2471 (5.3.5), raw codewords 206/398/638/926, and the payload columns from the 5.5.2 table — and drop their ≈ marks (leaving the old 550/397/637-style values alongside the frozen ones would put two conflicting numbers in one document). Add the footnote: *payload is gross; net user body = payload − 8 envelope bytes.* The QR comparison sentence should read: *"a 29×29 QR (Version 3) carries 24–53 bytes depending on ECC level"* (the old "50–70" was QR V3's total codeword count, not its capacity).
- **§6 encoder step 5:** rewrite to match 5.4.3: *for each mask m0–m3, paint the complete candidate symbol — function patterns, the format word carrying that mask's ID and parity bit, and the masked data region — score per 5.4.3, keep the lowest score, ties to the lowest mask index.* (v0.1's "score, then write the format strip" ordering left nine mask-dependent modules undefined at scoring time, which could flip the winning mask between two conforming encoders.)
- **§9.1:** SVG emission is not Pillow's job (Pillow has no SVG writer); the SVG emitter is ~30 lines of templated `<rect>` strings. Pillow (or `cv2.imwrite`) covers PNG.
- **§7/§9.1 reference numerics:** cv2 is confined to capture, debug rendering, and photo I/O; the spec-path numerics (threshold, finder scan, DLT, center sampling) are hand-rolled in plain float64 numpy, mirroring the future TS line-for-line. Float-determinism rules for that shared path: no `np.sum`/`np.mean` over non-integer arrays (numpy's pairwise summation orders operations differently from a naive TS loop), no transcendentals (libm-dependent), only +, −, ×, ÷, √ in fixed evaluation order, doubles on both sides.
- **§9.2 `constants.json`:** must carry — palette; version/size table; the 5.5.2 block tables; format-word field encodings; the RS test vector; the CRC test vector; the calibration-fallback separation factor and saturation ceiling; per-version function-region bitmaps (as generated cross-check data). Beyond constants: a **`spec/test-vectors/`** directory with golden files at every encode-path stage boundary (payload bytes → filled codewords → post-interleave stream → module-index stream → masked symbol matrix), generated by core-py and asserted by core-ts, so an interop mismatch localizes to a stage instead of presenting as "RS block unrecoverable" on every image.
- **§9.3 web camera path:** the iOS realities that decide M7's "first try" criterion: in-app browsers (WhatsApp/Instagram/Facebook open links in WKWebView) block or break `getUserMedia` — detect the context and show an "open in Safari/Chrome" interstitial; the `<video>` element needs `playsinline muted autoplay`; installed PWAs must re-acquire the stream on `visibilitychange`; torch via `applyConstraints` is effectively Android-Chrome-only (so §12's torch mitigation does not exist on half the family's phones). Mechanics: create the hidden canvas with `{willReadFrequently: true}`, and transfer frame buffers to the worker (transferables or ImageBitmap) rather than structured-cloning ~8 MB per 1080p frame.
- **§10 testing:** the golden corpus is stored as **profile-stripped lossless PNG** (or raw RGB dumps); the M6 parity gate runs in **Node**, feeding byte-identical RGB buffers to core-py and core-ts — no browser, no JPEG decode, no canvas inside the gate; the browser camera path is judged on live success rate only. The round-trip matrix gains the **TS-encode → Python-decode** direction (the PWA encodes too, and A7's bit-exact encoding is otherwise untested across implementations). The synthetic battery (§10.2): seed the augmentation RNG per cell so the ≥95% gate is deterministic; add combined-distortion cells (perspective + blur + tungsten cast together — per-axis-only passes CI while failing the kitchen table); add PWM-banding, clipped-highlight, and blue-attenuation (Night Shift) axes; and track **wrong decodes as a separate metric required to be zero** (CRC-passing garbage is worse than a clean failure). The real-photo checklist (§10.3) adds: the scanning phone's own reflection in the displaying phone's glossy screen — present in essentially every screen-to-screen attempt.
- **§11 roadmap:** define M1's "output is deterministic" at the **module-matrix level**, not PNG file bytes (zlib settings make byte-identical PNGs across library versions a false promise). Budget M0 at 2–4 evenings, not 1 — its own acceptance bar requires exactly the per-version tables and maps this document pins. Add a 1–2 evening **web walking skeleton** around M2–M3 (getUserMedia → canvas → worker → overlay rectangle, zero decoding, deployed on real HTTPS, opened on the actual family phones) so M7's platform risks surface early. M6's 3–5 evenings is credible only with the numpy reference split and the stage-boundary vectors in place. State the web perf budget per frame-megapixel (threshold and finder scan scale with frame pixels, not symbol size); dropping capture to 720p is the first lever, not WASM.
- **§12 risks:** add a row — *Night Shift / blue-light filters on the displaying phone*: absorbed as a shift by the calibration patch, but extreme settings roughly halve blue output, collapsing the blue high–low separation itself; mitigations: the blue-attenuation synthetic axis above, confidence gating, and (future) nearest-prototype classification. Note on the low-light row that the torch toggle is Android-Chrome-only (§9.3 edit).

---

## What is now frozen vs still open

**Frozen by this draft (no ≈ remains):** all module coordinates of every function pattern at every version; format word layout, encodings, placement, vote and parity semantics; mask conditions, coordinates, scoring on complete candidate symbols, tie-break; placement path; bit order at both seams; pad bits; RS field/generator parameters, parity counts, block structure, interleave order, pre-RS fill; CRC variant and byte order; Wi-Fi body layout and auth values; reserved status of payload types 3 and 5; decoder bootstrap order and version precedence; calibration integrity/saturation checks and fallback semantics; the five failure-reason additions (and the retirement of `format vote split`).

**Still open (tracked for M0/M4, deliberately not decided here):** alignment anchors for V3/V4 beyond the patch ring (the ring helps the corner, not mid-symbol lens distortion — if M5 print testing at 45×45+ shows grid drift, interior anchors or scoping V3/V4 to screen-to-screen is the decision to make *then*, on evidence); nearest-prototype color classification as an alternative to per-channel thresholds (decoder-internal, needs no symbology change — evaluate in the Phase A lab); the exact illumination-gradient normalization scheme (stage 8 pins the SHOULD, the lab picks the math); wire formats for payload types 3 (contact) and 5 (encrypted blob) — reserved, unemittable, decoder-handled as unknown until defined; multi-frame voting details; erasure decoding details.
