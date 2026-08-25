// SPEC 3-5 — symbol geometry: versions, function region, placement path,
// masks, format word. Mirrors core-py/prism8/layout.py.
// Coordinates are (x, y): x = column, y = row, 0-indexed from top-left.
// Matrices are ByteArray indexed [y * S + x] holding palette indices 0..7.
package prism8

enum class Ecc(val bits: Int) { L(0b00), M(0b01), H(0b10);
    companion object {
        fun fromBits(bits: Int): Ecc? = entries.firstOrNull { it.bits == bits }
    }
}

object Layout {
    val VERSIONS = intArrayOf(1, 2, 3, 4)

    // SPEC 5.3 mask table: XOR value applied when the condition holds.
    val MASK_XOR = intArrayOf(0b000, 0b111, 0b111, 0b101)

    fun maskCondition(mask: Int, x: Int, y: Int): Boolean = when (mask) {
        0 -> false
        1 -> (x + y) % 2 == 0
        2 -> y % 2 == 0
        3 -> x % 2 == 0
        else -> throw IllegalArgumentException("invalid mask $mask")
    }

    fun side(version: Int): Int {
        require(version in 1..4) { "invalid version $version" }
        return 21 + 8 * version
    }

    fun versionFromSide(s: Int): Int? {
        val v = (s - 21) / 8
        return if ((s - 21) % 8 == 0 && v in 1..4) v else null
    }

    // -----------------------------------------------------------------------
    // Function-region membership (SPEC 4)
    // -----------------------------------------------------------------------

    fun inFinder(x: Int, y: Int, s: Int): Boolean =
        (x <= 6 && y <= 6) || (x >= s - 7 && y <= 6) || (x <= 6 && y >= s - 7)

    fun inSeparator(x: Int, y: Int, s: Int): Boolean {
        if ((y == 7 && x <= 7) || (x == 7 && y <= 6)) return true
        if ((y == 7 && x >= s - 8) || (x == s - 8 && y <= 6)) return true
        if ((y == s - 8 && x <= 7) || (x == 7 && y >= s - 7)) return true
        return false
    }

    fun inTiming(x: Int, y: Int, s: Int): Boolean =
        (y == 6 && x in 8..s - 9) || (x == 6 && y in 8..s - 9)

    /** Three format-word copies, each 8 cells in b7..b0 order (SPEC 4.3), as (x, y). */
    fun formatCopyCoords(s: Int): Array<Array<IntArray>> {
        val copy1 = arrayOf(
            intArrayOf(0, 8), intArrayOf(1, 8), intArrayOf(2, 8), intArrayOf(3, 8),
            intArrayOf(4, 8), intArrayOf(5, 8), intArrayOf(7, 8), intArrayOf(8, 8),
        )
        val copy2 = Array(8) { intArrayOf(s - 8 + it, 8) }
        val copy3 = Array(8) { intArrayOf(8, s - 8 + it) }
        return arrayOf(copy1, copy2, copy3)
    }

    fun inFormatStrip(x: Int, y: Int, s: Int): Boolean =
        formatCopyCoords(s).any { copy -> copy.any { it[0] == x && it[1] == y } }

    /** Full 8x6 calibration patch footprint (SPEC 4.4). */
    fun inCalibration(x: Int, y: Int, s: Int): Boolean =
        x in s - 8..s - 1 && y in s - 6..s - 1

    fun inFunctionRegion(x: Int, y: Int, s: Int): Boolean =
        inFinder(x, y, s) || inSeparator(x, y, s) || inTiming(x, y, s) ||
            inFormatStrip(x, y, s) || inCalibration(x, y, s)

    private val regionCache = HashMap<Int, BooleanArray>()

    /** Boolean S*S array [y * S + x]: true = function region. */
    fun functionRegion(version: Int): BooleanArray = regionCache.getOrPut(version) {
        val s = side(version)
        BooleanArray(s * s) { i -> inFunctionRegion(i % s, i / s, s) }
    }

    fun dataModuleCount(version: Int): Int = functionRegion(version).count { !it }

    // -----------------------------------------------------------------------
    // Placement path (SPEC 5.1) — boustrophedon by physical row parity.
    // -----------------------------------------------------------------------

    /** Flat array of (x, y) pairs: [x0, y0, x1, y1, ...]. */
    fun placementPath(version: Int): IntArray {
        val s = side(version)
        val region = functionRegion(version)
        val out = ArrayList<Int>(2 * dataModuleCount(version))
        for (y in 0 until s) {
            val xs = if (y % 2 == 0) 0 until s else s - 1 downTo 0
            for (x in xs) {
                if (!region[y * s + x]) {
                    out.add(x)
                    out.add(y)
                }
            }
        }
        return out.toIntArray()
    }

    // -----------------------------------------------------------------------
    // Format word (SPEC 4.3)
    // -----------------------------------------------------------------------

    fun buildFormatWord(version: Int, ecc: Ecc, mask: Int): Int {
        require(version in 1..4 && mask in 0..3)
        var word = (version shl 5) or (ecc.bits shl 3) or (mask shl 1)
        word = word or (Integer.bitCount(word) and 1) // even total weight
        return word
    }

    fun formatParityOk(word: Int): Boolean = Integer.bitCount(word and 0xFF) % 2 == 0

    fun formatFieldsValid(word: Int): Boolean {
        val version = (word shr 5) and 0b111
        val eccBits = (word shr 3) and 0b11
        return version in 1..4 && eccBits != 0b11
    }

    /** (version, ecc, mask) or null if parity/fields invalid. */
    fun parseFormatWord(word: Int): Triple<Int, Ecc, Int>? {
        if (!formatParityOk(word)) return null
        if (!formatFieldsValid(word)) return null
        val version = (word shr 5) and 0b111
        val ecc = Ecc.fromBits((word shr 3) and 0b11)!!
        val mask = (word shr 1) and 0b11
        return Triple(version, ecc, mask)
    }

    // -----------------------------------------------------------------------
    // Painting function patterns (SPEC 4)
    // -----------------------------------------------------------------------

    private fun paintFinder(m: ByteArray, s: Int, x0: Int, y0: Int) {
        for (j in 0 until 7) for (i in 0 until 7) {
            val ring = i == 0 || i == 6 || j == 0 || j == 6
            val core = i in 2..4 && j in 2..4
            m[(y0 + j) * s + (x0 + i)] =
                (if (ring || core) Palette.BLACK else Palette.WHITE).toByte()
        }
    }

    /** S*S palette-index matrix with all function patterns painted; data cells WHITE. */
    fun paintFunctionPatterns(version: Int, formatWord: Int): ByteArray {
        val s = side(version)
        val m = ByteArray(s * s) { Palette.WHITE.toByte() }

        paintFinder(m, s, 0, 0)
        paintFinder(m, s, s - 7, 0)
        paintFinder(m, s, 0, s - 7)
        // Separators are white — already the fill value.

        // Timing lines: module at index 8 black, alternating -> black iff index even.
        for (x in 8 until s - 8) m[6 * s + x] =
            (if (x % 2 == 0) Palette.BLACK else Palette.WHITE).toByte()
        for (y in 8 until s - 8) m[y * s + 6] =
            (if (y % 2 == 0) Palette.BLACK else Palette.WHITE).toByte()

        // Format strip: three copies, b7 first, black = 1.
        for (copy in formatCopyCoords(s)) {
            for (bitPos in 0 until 8) {
                val (x, y) = copy[bitPos].let { it[0] to it[1] }
                val bit = (formatWord shr (7 - bitPos)) and 1
                m[y * s + x] = (if (bit == 1) Palette.BLACK else Palette.WHITE).toByte()
            }
        }

        // Calibration patch: black ring, white ring, 8 color cells in index order.
        for (x in s - 8 until s) {
            m[(s - 6) * s + x] = Palette.BLACK.toByte()
            m[(s - 1) * s + x] = Palette.BLACK.toByte()
        }
        for (y in s - 6 until s) {
            m[y * s + (s - 8)] = Palette.BLACK.toByte()
            m[y * s + (s - 1)] = Palette.BLACK.toByte()
        }
        for (x in s - 7 until s - 1) {
            m[(s - 5) * s + x] = Palette.WHITE.toByte()
            m[(s - 2) * s + x] = Palette.WHITE.toByte()
        }
        for (y in s - 5 until s - 1) {
            m[y * s + (s - 7)] = Palette.WHITE.toByte()
            m[y * s + (s - 2)] = Palette.WHITE.toByte()
        }
        for (i in 0 until 4) {
            m[(s - 4) * s + (s - 6 + i)] = i.toByte()          // top row: 0 1 2 3
            m[(s - 3) * s + (s - 6 + i)] = (4 + i).toByte()    // bottom row: 4 5 6 7
        }
        return m
    }

    /** The 8 color cells in palette-index order (canonical frame), as (x, y). */
    fun calibrationCellCoords(s: Int): Array<IntArray> =
        Array(8) { i ->
            if (i < 4) intArrayOf(s - 6 + i, s - 4) else intArrayOf(s - 6 + (i - 4), s - 3)
        }

    // -----------------------------------------------------------------------
    // Mask scoring (SPEC 5.3) — encoder side.
    // -----------------------------------------------------------------------

    // SPEC 5.3 scoring constants (mirrored in spec/constants.json and core-py).
    const val RUN_MIN = 3            // a run this long is already a flat at 8 colours
    const val BLOCK_WEIGHT = 3       // per uniform 2x2 data block (QR's N2 weight)
    const val SKEW_TOLERANCE_DIV = 8 // channel skew is free up to D / 8

    /**
     * SPEC 5.3 mask score, computed over DATA MODULES ONLY.
     *
     *   penalty1  1-D flats      sum(L - 2) over maximal same-colour runs L >= RUN_MIN
     *   penalty2  2-D flats      BLOCK_WEIGHT per uniform 2x2 block of data modules
     *   penalty3  channel skew   sum over R,G,B of max(0, |2*high - D| - D / SKEW_TOLERANCE_DIV)
     *
     * Scoring the whole symbol (v0.2) was the A11 defect: function patterns are
     * byte-identical across all four candidates and contributed a constant floor
     * that swamped the data-region signal, tying every candidate at 11-12 and
     * handing every symbol to mask 0 via the tie-break.
     *
     * Integer arithmetic only — this must agree exactly with core-py.
     */
    fun scoreSymbol(m: ByteArray, version: Int): Int {
        val s = side(version)
        val region = functionRegion(version)

        var penalty1 = 0
        // Rows, then columns. A function module terminates the current run.
        for (y in 0 until s) {
            var run = 0
            var prev = -1
            for (x in 0 until s) {
                val i = y * s + x
                if (region[i]) {
                    if (run >= RUN_MIN) penalty1 += run - 2
                    run = 0; prev = -1
                } else if (m[i].toInt() == prev) {
                    run++
                } else {
                    if (run >= RUN_MIN) penalty1 += run - 2
                    run = 1; prev = m[i].toInt()
                }
            }
            if (run >= RUN_MIN) penalty1 += run - 2
        }
        for (x in 0 until s) {
            var run = 0
            var prev = -1
            for (y in 0 until s) {
                val i = y * s + x
                if (region[i]) {
                    if (run >= RUN_MIN) penalty1 += run - 2
                    run = 0; prev = -1
                } else if (m[i].toInt() == prev) {
                    run++
                } else {
                    if (run >= RUN_MIN) penalty1 += run - 2
                    run = 1; prev = m[i].toInt()
                }
            }
            if (run >= RUN_MIN) penalty1 += run - 2
        }

        // 2x2 blocks lying entirely in the data region and entirely one colour.
        var penalty2 = 0
        for (y in 0 until s - 1) for (x in 0 until s - 1) {
            val i = y * s + x
            if (region[i] || region[i + 1] || region[i + s] || region[i + s + 1]) continue
            val c = m[i]
            if (m[i + 1] == c && m[i + s] == c && m[i + s + 1] == c) penalty2 += BLOCK_WEIGHT
        }

        // Per-channel balance — what the stage-8 2-means fallback actually leans on.
        var d = 0
        val high = IntArray(3)
        for (i in 0 until s * s) {
            if (region[i]) continue
            d++
            val v = m[i].toInt()
            if ((v shr 2) and 1 == 1) high[0]++
            if ((v shr 1) and 1 == 1) high[1]++
            if (v and 1 == 1) high[2]++
        }
        val tol = d / SKEW_TOLERANCE_DIV
        var penalty3 = 0
        for (c in 0 until 3) {
            val skew = (if (2 * high[c] - d < 0) d - 2 * high[c] else 2 * high[c] - d) - tol
            if (skew > 0) penalty3 += skew
        }

        return penalty1 + penalty2 + penalty3
    }
}
