// SPEC 7 — encoder pipeline. Mirrors core-py/prism8/encode.py.
package prism8

data class EncodeResult(
    val matrix: ByteArray,   // S*S palette indices [y * S + x]
    val side: Int,
    val version: Int,
    val ecc: Ecc,
    val mask: Int,
    val scores: IntArray,
)

object Encode {
    val PAD_BITS = intArrayOf(0, 0, 0, 1, 1) // SPEC 5.2 — always exactly these

    fun pickVersion(payloadLen: Int, ecc: Ecc): Int {
        for (v in Layout.VERSIONS) {
            if (payloadLen <= Rs.grossPayload(v, ecc)) return v
        }
        throw IllegalArgumentException(
            "payload of $payloadLen bytes (envelope included) exceeds V4@$ecc " +
                "capacity ${Rs.grossPayload(4, ecc)}"
        )
    }

    /** Serialize codewords MSB-first, append pad bits 0 0 0 1 1, chop into 3-bit symbols. */
    fun codewordsToSymbols(codewords: ByteArray, dataModules: Int): IntArray {
        val bits = IntArray(codewords.size * 8 + 5)
        var k = 0
        for (byte in codewords) {
            val b = byte.toInt() and 0xFF
            for (i in 7 downTo 0) bits[k++] = (b shr i) and 1
        }
        for (p in PAD_BITS) bits[k++] = p
        check(bits.size == 3 * dataModules)
        return IntArray(dataModules) { m ->
            (bits[3 * m] shl 2) or (bits[3 * m + 1] shl 1) or bits[3 * m + 2]
        }
    }

    private fun paintCandidate(version: Int, ecc: Ecc, mask: Int,
                               path: IntArray, symbols: IntArray): ByteArray {
        val s = Layout.side(version)
        val word = Layout.buildFormatWord(version, ecc, mask)
        val m = Layout.paintFunctionPatterns(version, word)
        val xor = Layout.MASK_XOR[mask]
        for (k in symbols.indices) {
            val x = path[2 * k]
            val y = path[2 * k + 1]
            var value = symbols[k]
            if (Layout.maskCondition(mask, x, y)) value = value xor xor
            m[y * s + x] = value.toByte()
        }
        return m
    }

    fun encode(body: ByteArray, ptype: Int = Payload.TYPE_TEXT,
               version: Int? = null, ecc: Ecc = Ecc.M): EncodeResult {
        val envelope = Payload.buildEnvelope(ptype, body)
        val v = version ?: pickVersion(envelope.size, ecc)
        val filled = Rs.fillPayload(envelope, v, ecc)
        val stream = Rs.encodeCodewords(filled, v, ecc)
        val symbols = codewordsToSymbols(stream, Layout.dataModuleCount(v))
        val path = Layout.placementPath(v)
        val s = Layout.side(v)

        var bestMask = -1
        var bestScore = Int.MAX_VALUE
        var bestMatrix: ByteArray? = null
        val scores = IntArray(4)
        for (mask in 0 until 4) {
            val candidate = paintCandidate(v, ecc, mask, path, symbols)
            val score = Layout.scoreSymbol(candidate, v)
            scores[mask] = score
            if (score < bestScore) { // ties break to the lowest mask index
                bestMask = mask
                bestScore = score
                bestMatrix = candidate
            }
        }
        return EncodeResult(bestMatrix!!, s, v, ecc, bestMask, scores)
    }
}
