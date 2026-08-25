// SPEC 8 stages 7 + 10 — matrix-level decode and the stage-8 calibration
// helpers. Mirrors core-py/prism8/decode.py (the photo-chain half; the
// axis-aligned screenshot fast path stays lab-only).
package prism8

import kotlin.math.sqrt

data class DecodeResult(
    val ok: Boolean,
    val reason: String? = null,     // structured failure, or warning on ok=true
    val version: Int? = null,
    val ecc: Ecc? = null,
    val mask: Int? = null,
    val ptype: Int? = null,
    val body: ByteArray? = null,
    val text: String? = null,
    val wifi: WifiCredentials? = null,
    val flags: List<String> = emptyList(),
)

private class DecodeFail(val reason: String) : Exception(reason)

object DecodeMatrix {
    // Lab-tunables (spec/constants.json decoder_tunables).
    const val FALLBACK_SEPARATION_FACTOR = 2.0
    const val CAL_MIN_SEPARATION = 30.0
    const val SATURATION_CEILING = 250
    const val SATURATION_LOW_MARGIN = 30

    // Calibration cell expectations (SPEC 4.4): channel index (R,G,B) -> high cells.
    val CAL_HIGH = arrayOf(setOf(4, 5, 6, 7), setOf(2, 3, 6, 7), setOf(1, 3, 5, 7))

    /** Explicit fixed-order mean (9.1 doctrine). */
    fun meanSeq(values: DoubleArray): Double {
        var total = 0.0
        for (v in values) total += v
        return total / values.size
    }

    private fun readFormat(matrix: ByteArray, s: Int): Triple<Int, Ecc, Int> {
        val copies = Layout.formatCopyCoords(s)
        var word = 0
        for (bitPos in 0 until 8) {
            var votes = 0
            for (copy in copies) {
                val x = copy[bitPos][0]
                val y = copy[bitPos][1]
                if (Palette.isDark(matrix[y * s + x].toInt())) votes++
            }
            word = (word shl 1) or (if (votes >= 2) 1 else 0)
        }
        if (!Layout.formatParityOk(word)) throw DecodeFail("format parity fail")
        if (!Layout.formatFieldsValid(word)) throw DecodeFail("format invalid")
        return Layout.parseFormatWord(word)!!
    }

    /**
     * Decode an S*S palette-index matrix. formatOverride: the stage-7
     * luminance-domain (version, ecc, mask) — when present, the color matrix
     * is never consulted for format bits (SPEC 8 stage 7).
     */
    fun decode(matrix: ByteArray, s: Int,
               formatOverride: Triple<Int, Ecc, Int>? = null): DecodeResult {
        try {
            val versionFromSize = Layout.versionFromSide(s)
                ?: throw DecodeFail("version mismatch")
            val (version, ecc, mask) = formatOverride ?: readFormat(matrix, s)
            if (version != versionFromSize) throw DecodeFail("version mismatch")

            // Un-mask and collect the module bitstream along the placement path.
            val path = Layout.placementPath(version)
            val xor = Layout.MASK_XOR[mask]
            val d = path.size / 2
            val bits = IntArray(3 * d)
            for (k in 0 until d) {
                val x = path[2 * k]
                val y = path[2 * k + 1]
                var value = matrix[y * s + x].toInt()
                if (Layout.maskCondition(mask, x, y)) value = value xor xor
                bits[3 * k] = (value shr 2) and 1
                bits[3 * k + 1] = (value shr 1) and 1
                bits[3 * k + 2] = value and 1
            }

            // First 8C bits are codewords; the 5 pad bits are ignored (SPEC 5.2).
            val c = Rs.CODEWORDS[version]!!
            val stream = ByteArray(c)
            for (k in 0 until c) {
                var byte = 0
                for (b in 0 until 8) byte = (byte shl 1) or bits[8 * k + b]
                stream[k] = byte.toByte()
            }

            val filled = try {
                Rs.decodeCodewords(stream, version, ecc)
            } catch (e: RsBlockException) {
                throw DecodeFail(e.message!!)
            }
            val (ptype, body, warning) = try {
                Payload.parseEnvelope(filled)
            } catch (e: EnvelopeException) {
                throw DecodeFail(e.message!!)
            }

            var text: String? = null
            var wifi: WifiCredentials? = null
            var reason = warning
            when (ptype) {
                Payload.TYPE_TEXT, Payload.TYPE_URL -> {
                    text = try {
                        val decoded = body.toString(Charsets.UTF_8)
                        // Kotlin replaces invalid sequences; detect via re-encode.
                        if (!decoded.toByteArray(Charsets.UTF_8).contentEquals(body)) {
                            reason = "invalid utf-8 body"
                            null
                        } else decoded
                    } catch (e: Exception) {
                        reason = "invalid utf-8 body"
                        null
                    }
                }
                Payload.TYPE_WIFI -> {
                    try {
                        wifi = Payload.parseWifiBody(body)
                    } catch (e: EnvelopeException) {
                        reason = e.message
                    }
                }
            }
            return DecodeResult(true, reason, version, ecc, mask, ptype, body, text, wifi)
        } catch (e: DecodeFail) {
            return DecodeResult(false, e.reason)
        }
    }

    // -----------------------------------------------------------------------
    // Stage-8 calibration helpers on a sampled grid (S*S*3 doubles, [(y*S+x)*3+ch]).
    // -----------------------------------------------------------------------

    private fun calCells(grid: DoubleArray, s: Int): Array<DoubleArray> {
        val coords = Layout.calibrationCellCoords(s)
        return Array(8) { i ->
            val x = coords[i][0]
            val y = coords[i][1]
            DoubleArray(3) { ch -> grid[(y * s + x) * 3 + ch] }
        }
    }

    /** (thresholds[3], integrityOk) — SPEC 8 stage 8, explicit-order reductions. */
    fun calibrationThresholds(grid: DoubleArray, s: Int): Pair<DoubleArray, Boolean> {
        val cells = calCells(grid, s)
        val thresholds = DoubleArray(3)
        var ok = true
        for (ch in 0 until 3) {
            val highIdx = CAL_HIGH[ch].sorted()
            val lowIdx = (0 until 8).filter { it !in CAL_HIGH[ch] }.sorted()
            val high = meanSeq(DoubleArray(highIdx.size) { cells[highIdx[it]][ch] })
            val low = meanSeq(DoubleArray(lowIdx.size) { cells[lowIdx[it]][ch] })
            val t = (high + low) / 2.0
            thresholds[ch] = t
            val classifiedHigh = (0 until 8).filter { cells[it][ch] >= t }.toSet()
            if (classifiedHigh != CAL_HIGH[ch] || high - low < CAL_MIN_SEPARATION) ok = false
        }
        return Pair(thresholds, ok)
    }

    /** RAW-domain saturation check: lows compressed against the sensor ceiling. */
    fun saturationClipped(grid: DoubleArray, s: Int): Boolean {
        val cells = calCells(grid, s)
        for (ch in 0 until 3) {
            val lowIdx = (0 until 8).filter { it !in CAL_HIGH[ch] }.sorted()
            val low = meanSeq(DoubleArray(lowIdx.size) { cells[lowIdx[it]][ch] })
            if (low > SATURATION_CEILING - SATURATION_LOW_MARGIN) return true
        }
        return false
    }

    /** Known-B/W function cells (finders, separators, timing, calibration rings). */
    private val bwTemplateCache = HashMap<Int, Pair<BooleanArray, BooleanArray>>()

    fun bwTemplate(version: Int): Pair<BooleanArray, BooleanArray> =
        bwTemplateCache.getOrPut(version) {
            val s = Layout.side(version)
            val m = Layout.paintFunctionPatterns(version, 0)
            val calCellSet = Layout.calibrationCellCoords(s).map { it[0] to it[1] }.toSet()
            val black = BooleanArray(s * s)
            val white = BooleanArray(s * s)
            for (y in 0 until s) for (x in 0 until s) {
                val known = Layout.inFinder(x, y, s) || Layout.inSeparator(x, y, s) ||
                    Layout.inTiming(x, y, s) ||
                    (Layout.inCalibration(x, y, s) && (x to y) !in calCellSet)
                if (known) {
                    if (m[y * s + x].toInt() == 0) black[y * s + x] = true
                    if (m[y * s + x].toInt() == 7) white[y * s + x] = true
                }
            }
            Pair(black, white)
        }

    /**
     * SPEC 8 stage 8 fallback: per-channel 2-means over data-module samples,
     * B/W function patterns as anchors; null if separation is not clean.
     * All reductions sequential (must match core-py bit for bit).
     */
    fun fallbackThresholds(grid: DoubleArray, version: Int): DoubleArray? {
        val s = Layout.side(version)
        val region = Layout.functionRegion(version)
        val (blackMask, whiteMask) = bwTemplate(version)
        val thresholds = DoubleArray(3)
        for (ch in 0 until 3) {
            // Row-major extraction, matching numpy's boolean-mask order.
            val samples = ArrayList<Double>()
            var loSum = 0.0
            var loN = 0
            var hiSum = 0.0
            var hiN = 0
            for (i in 0 until s * s) {
                val v = grid[i * 3 + ch]
                if (!region[i]) samples.add(v)
                if (blackMask[i]) { loSum += v; loN++ }
                if (whiteMask[i]) { hiSum += v; hiN++ }
            }
            var lo = loSum / loN
            var hi = hiSum / hiN
            var mid = (lo + hi) / 2.0
            repeat(12) {
                mid = (lo + hi) / 2.0
                var ls = 0.0
                var ln = 0
                var hs = 0.0
                var hn = 0
                for (v in samples) {
                    if (v < mid) { ls += v; ln++ } else { hs += v; hn++ }
                }
                if (ln == 0 || hn == 0) return null
                lo = ls / ln
                hi = hs / hn
            }
            var sq = 0.0
            for (v in samples) {
                val d = if (v < mid) v - lo else v - hi
                sq += d * d
            }
            val pooledVar = sq / samples.size
            if (hi - lo <= FALLBACK_SEPARATION_FACTOR * sqrt(pooledVar)) return null
            thresholds[ch] = (lo + hi) / 2.0
        }
        return thresholds
    }
}
