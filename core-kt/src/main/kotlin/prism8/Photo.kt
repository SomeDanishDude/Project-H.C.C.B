// SPEC 8 stages 1-11 — the full camera-photo decode chain.
// Mirrors core-py/prism8/photo.py: same stages, same tunables, same rounding
// (floor(x+0.5) half-up snap), same tie rules, same reduction order.
package prism8

import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.sqrt

class PhotoTrace {
    var s: Int? = null
    var failStage: String? = null
    var matrix: ByteArray? = null
    var brCorner: DoubleArray? = null
    var brFromFit: Boolean = false
    var calibrationFallback: Boolean = false
    var grayscale: Boolean = false
    var cornersImage: Array<DoubleArray>? = null  // TL, TR, BL, BR in image px (for overlay)
    var modulePx: Double = 0.0                    // finder-derived module pitch, px
    var imageWidth: Int = 0                       // dims the corners are expressed in
    var imageHeight: Int = 0
}

private class PhotoFail(val reason: String, val stage: String) : Exception(reason)

object Photo {
    // Lab-tunables (spec/constants.json decoder_tunables).
    const val TIMING_SCORE_MIN = 0.80
    const val RING_SCORE_MIN = 0.85
    const val GAIN_MIN_RANGE = 20.0
    const val GRAY_SPREAD_MAX = 20.0
    const val GRAY_MIN_GAP = 10.0

    // B/W print collapses the palette to 8 luma levels in this fixed order
    // (Rec.601 weights): black < blue < red < magenta < green < cyan < yellow < white.
    val GRAY_LUMA_ORDER = intArrayOf(0, 1, 4, 5, 2, 3, 6, 7)

    val CORNER_BANDS = arrayOf(
        doubleArrayOf(0.95, 1.22), doubleArrayOf(1.22, 1.48), doubleArrayOf(1.48, 1.75))

    private val STAGE_RANK = mapOf(
        "finder" to 0, "provisional homography" to 1, "ring corner" to 2,
        "version" to 3, "final homography" to 4)

    private fun unit(vx: Double, vy: Double): DoubleArray {
        val n = sqrt(vx * vx + vy * vy)
        return if (n > 1e-9) doubleArrayOf(vx / n, vy / n) else doubleArrayOf(0.0, 0.0)
    }

    /** Half-up pixel snap: floor(x + 0.5), clipped (matches Kotlin Math.round semantics). */
    private fun snap(v: Double, limit: Int): Int =
        minOf(maxOf(floor(v + 0.5).toInt(), 0), limit - 1)

    private fun sampleSegmentDark(binary: BooleanArray, w: Int, h: Int,
                                  ax: Double, ay: Double, bx: Double, by: Double,
                                  n: Int): BooleanArray {
        val raw = BooleanArray(n)
        for (i in 0 until n) {
            val t = i / (n - 1.0)
            val x = snap(ax + (bx - ax) * t, w)
            val y = snap(ay + (by - ay) * t, h)
            raw[i] = binary[y * w + x]
        }
        // 3-sample majority smoothing (portable elementwise form).
        val sm = raw.copyOf()
        for (i in 1 until n - 1) {
            var c = 0
            if (raw[i - 1]) c++
            if (raw[i]) c++
            if (raw[i + 1]) c++
            sm[i] = c >= 2
        }
        return sm
    }

    // --- Stage 6a: version-free ring corner ---

    private fun coarseRingCorner(binary: BooleanArray, w: Int, h: Int,
                                 tl: DoubleArray, tr: DoubleArray, bl: DoubleArray,
                                 band: DoubleArray): DoubleArray? {
        val fx = tr[0] + bl[0] - tl[0]
        val fy = tr[1] + bl[1] - tl[1]
        val dx = fx - tl[0]
        val dy = fy - tl[1]
        val dLen = sqrt(dx * dx + dy * dy)
        if (dLen < 8) return null
        val gx = dx / dLen
        val gy = dy / dLen
        val px = -gy
        val py = gx
        val loT = band[0] * dLen
        val hiT = band[1] * dLen

        val xa = tl[0] + gx * loT
        val xb = tl[0] + gx * hiT
        val ya = tl[1] + gy * loT
        val yb = tl[1] + gy * hiT
        val xsMin = maxOf(0.0, minOf(xa, xb) - 0.3 * dLen).toInt()
        val xsMax = minOf(w.toDouble(), maxOf(xa, xb) + 0.3 * dLen).toInt()
        val ysMin = maxOf(0.0, minOf(ya, yb) - 0.3 * dLen).toInt()
        val ysMax = minOf(h.toDouble(), maxOf(ya, yb) + 0.3 * dLen).toInt()
        if (xsMax - xsMin < 3 || ysMax - ysMin < 3) return null

        // First maximum in row-major order, strict > — the normative tie rule.
        var bestT = -1e18
        var bestX = -1
        var bestY = -1
        for (y in ysMin until ysMax) {
            for (x in xsMin until xsMax) {
                if (!binary[y * w + x]) continue
                val ax = x - tl[0]
                val ay = y - tl[1]
                val t = ax * gx + ay * gy
                val perp = ax * px + ay * py
                if (t > loT && t < hiT && abs(perp) < 0.25 * dLen && t > bestT) {
                    bestT = t
                    bestX = x
                    bestY = y
                }
            }
        }
        if (bestX < 0) return null
        return doubleArrayOf(bestX.toDouble(), bestY.toDouble())
    }

    // --- Stage 5: version detection through 4-anchor candidate frames ---

    private fun candidateH(s: Int, tl: DoubleArray, tr: DoubleArray, bl: DoubleArray,
                           corner: DoubleArray): DoubleArray? =
        Homography.solveDlt(
            arrayOf(doubleArrayOf(3.5, 3.5), doubleArrayOf(s - 3.5, 3.5),
                    doubleArrayOf(3.5, s - 3.5), doubleArrayOf(s.toDouble(), s.toDouble())),
            arrayOf(tl, tr, bl, corner))

    private fun sampleBinaryModule(binary: BooleanArray, w: Int, h: Int,
                                   hm: DoubleArray, mx: Double, my: Double): Boolean {
        val p = Homography.applyH(hm, mx, my)
        return binary[snap(p[1], h) * w + snap(p[0], w)]
    }

    private fun timingScore(binary: BooleanArray, w: Int, h: Int,
                            hm: DoubleArray, s: Int, horizontal: Boolean): Double {
        var matches = 0
        var total = 0
        for (idx in 8 until s - 8) {
            val center = idx + 0.5
            val dark = if (horizontal) sampleBinaryModule(binary, w, h, hm, center, 6.5)
                       else sampleBinaryModule(binary, w, h, hm, 6.5, center)
            val expected = idx % 2 == 0
            if (dark == expected) matches++
            total++
        }
        return matches.toDouble() / total
    }

    private fun ringScore(binary: BooleanArray, w: Int, h: Int,
                          hm: DoubleArray, s: Int): Double {
        var matches = 0
        var total = 0
        // Black ring: perimeter of x in [S-8, S-1], y in [S-6, S-1].
        for (x in s - 8 until s) {
            if (sampleBinaryModule(binary, w, h, hm, x + 0.5, s - 6 + 0.5)) matches++
            if (sampleBinaryModule(binary, w, h, hm, x + 0.5, s - 1 + 0.5)) matches++
            total += 2
        }
        for (y in s - 5 until s - 1) {
            if (sampleBinaryModule(binary, w, h, hm, s - 8 + 0.5, y + 0.5)) matches++
            if (sampleBinaryModule(binary, w, h, hm, s - 1 + 0.5, y + 0.5)) matches++
            total += 2
        }
        // White ring: perimeter of x in [S-7, S-2], y in [S-5, S-2].
        for (x in s - 7 until s - 1) {
            if (!sampleBinaryModule(binary, w, h, hm, x + 0.5, s - 5 + 0.5)) matches++
            if (!sampleBinaryModule(binary, w, h, hm, x + 0.5, s - 2 + 0.5)) matches++
            total += 2
        }
        for (y in s - 4 until s - 2) {
            if (!sampleBinaryModule(binary, w, h, hm, s - 7 + 0.5, y + 0.5)) matches++
            if (!sampleBinaryModule(binary, w, h, hm, s - 2 + 0.5, y + 0.5)) matches++
            total += 2
        }
        return matches.toDouble() / total
    }

    private fun readFormatCopy1(binary: BooleanArray, w: Int, h: Int,
                                hm: DoubleArray, s: Int): Int {
        var word = 0
        for (coord in Layout.formatCopyCoords(s)[0]) {
            val dark = sampleBinaryModule(binary, w, h, hm, coord[0] + 0.5, coord[1] + 0.5)
            word = (word shl 1) or (if (dark) 1 else 0)
        }
        return word
    }

    private fun detectVersion(binary: BooleanArray, w: Int, h: Int,
                              tl: DoubleArray, tr: DoubleArray, bl: DoubleArray,
                              corner: DoubleArray): Int {
        var bestH: Pair<Double, Int>? = null
        var bestV: Pair<Double, Int>? = null
        val hs = HashMap<Int, DoubleArray>()
        for (v in Layout.VERSIONS) {
            val s = Layout.side(v)
            val hm = candidateH(s, tl, tr, bl, corner) ?: continue
            hs[s] = hm
            val scH = timingScore(binary, w, h, hm, s, true)
            val scV = timingScore(binary, w, h, hm, s, false)
            val scR = ringScore(binary, w, h, hm, s)
            if (scR < RING_SCORE_MIN) continue
            if (scH >= TIMING_SCORE_MIN && (bestH == null || scH > bestH.first)) bestH = Pair(scH, s)
            if (scV >= TIMING_SCORE_MIN && (bestV == null || scV > bestV.first)) bestV = Pair(scV, s)
        }
        if (bestH != null && bestV != null && bestH.second == bestV.second) return bestH.second

        // Hint: copy 1 read through frame s counts only if it names version s.
        val proposals = sortedSetOf<Int>()
        if (bestH != null) proposals.add(bestH.second)
        if (bestV != null) proposals.add(bestV.second)
        for (s in proposals) {
            val word = readFormatCopy1(binary, w, h, hs[s]!!, s)
            val parsed = Layout.parseFormatWord(word)
            if (parsed != null && Layout.side(parsed.first) == s) return s
        }
        throw PhotoFail("version mismatch", "version")
    }

    // --- Stage 6b: fine corner refinement ---

    private fun rayLastDarkToLight(binary: BooleanArray, w: Int, h: Int,
                                   cx: Double, cy: Double, dx: Double, dy: Double,
                                   reach: Double): DoubleArray? {
        val ax = cx - dx * reach
        val ay = cy - dy * reach
        val bx = cx + dx * reach
        val by = cy + dy * reach
        val n = maxOf(24, (reach * 4).toInt())
        val dark = sampleSegmentDark(binary, w, h, ax, ay, bx, by, n)
        var trans = -1
        for (i in 0 until n - 1) if (dark[i] && !dark[i + 1]) trans = i
        if (trans < 0) return null
        val t = (trans + 0.5) / (n - 1)
        return doubleArrayOf(ax + (bx - ax) * t, ay + (by - ay) * t)
    }

    private fun refineBrCorner(binary: BooleanArray, w: Int, h: Int,
                               c0: DoubleArray, s: Int,
                               tl: DoubleArray, tr: DoubleArray, bl: DoubleArray
                               ): Pair<DoubleArray, Boolean> {
        val dmod = sqrt(3.5 * 3.5 + (s - 3.5) * (s - 3.5))
        val dpx = sqrt((c0[0] - tr[0]) * (c0[0] - tr[0]) + (c0[1] - tr[1]) * (c0[1] - tr[1]))
        val m = if (dmod > 0) dpx / dmod else 1.0
        if (m < 1.5) return Pair(c0, false)

        val ev = unit(bl[0] - tl[0], bl[1] - tl[1])
        val eh = unit(tr[0] - tl[0], tr[1] - tl[1])
        val rightPts = ArrayList<DoubleArray>()
        val bottomPts = ArrayList<DoubleArray>()
        for (i in doubleArrayOf(0.8, 1.5, 2.2, 2.9, 3.6)) {
            var hit = rayLastDarkToLight(binary, w, h,
                c0[0] - ev[0] * i * m, c0[1] - ev[1] * i * m, eh[0], eh[1], 1.6 * m)
            if (hit != null) rightPts.add(hit)
            hit = rayLastDarkToLight(binary, w, h,
                c0[0] - eh[0] * i * m, c0[1] - eh[1] * i * m, ev[0], ev[1], 1.6 * m)
            if (hit != null) bottomPts.add(hit)
        }
        if (rightPts.size >= 3 && bottomPts.size >= 3) {
            val lRight = Homography.fitLineTls(rightPts)
            val lBottom = Homography.fitLineTls(bottomPts)
            if (lRight != null && lBottom != null) {
                val corner = Homography.intersectLines(lRight, lBottom)
                if (corner != null) {
                    val ddx = corner[0] - c0[0]
                    val ddy = corner[1] - c0[1]
                    if (sqrt(ddx * ddx + ddy * ddy) <= 2.0 * m) return Pair(corner, true)
                }
            }
        }
        return Pair(c0, false)
    }

    private fun checkHSane(hm: DoubleArray, s: Int, imgW: Int, imgH: Int): Boolean {
        for (corner in arrayOf(doubleArrayOf(0.0, 0.0), doubleArrayOf(s.toDouble(), 0.0),
                               doubleArrayOf(0.0, s.toDouble()),
                               doubleArrayOf(s.toDouble(), s.toDouble()))) {
            val wDen = hm[6] * corner[0] + hm[7] * corner[1] + hm[8]
            if (!(abs(wDen) > 1e-9)) return false
            val px = (hm[0] * corner[0] + hm[1] * corner[1] + hm[2]) / wDen
            val py = (hm[3] * corner[0] + hm[4] * corner[1] + hm[5]) / wDen
            if (!px.isFinite() || !py.isFinite()) return false
            if (px < -0.5 * imgW || px > 1.5 * imgW || py < -0.5 * imgH || py > 1.5 * imgH) {
                return false
            }
        }
        return true
    }

    // --- Stage 8: plane-fit gain normalization ---

    private fun fitPlane(points: List<DoubleArray>): DoubleArray? {
        val n = points.size
        if (n < 3) return null
        var sx = 0.0; var sy = 0.0; var sz = 0.0
        var sxx = 0.0; var sxy = 0.0; var syy = 0.0
        var sxz = 0.0; var syz = 0.0
        for (p in points) {
            sx += p[0]; sy += p[1]; sz += p[2]
            sxx += p[0] * p[0]; sxy += p[0] * p[1]; syy += p[1] * p[1]
            sxz += p[0] * p[2]; syz += p[1] * p[2]
        }
        return Homography.gaussSolve(
            arrayOf(doubleArrayOf(n.toDouble(), sx, sy),
                    doubleArrayOf(sx, sxx, sxy),
                    doubleArrayOf(sy, sxy, syy)),
            doubleArrayOf(sz, sxz, syz))
    }

    private fun gainNormalize(grid: DoubleArray, version: Int): DoubleArray {
        val s = Layout.side(version)
        val (blackMask, whiteMask) = DecodeMatrix.bwTemplate(version)
        val out = grid.copyOf()
        for (ch in 0 until 3) {
            val whitePts = ArrayList<DoubleArray>()
            val blackPts = ArrayList<DoubleArray>()
            // Row-major, matching np.nonzero order.
            for (y in 0 until s) for (x in 0 until s) {
                val i = y * s + x
                if (whiteMask[i]) whitePts.add(doubleArrayOf(x.toDouble(), y.toDouble(), grid[i * 3 + ch]))
                if (blackMask[i]) blackPts.add(doubleArrayOf(x.toDouble(), y.toDouble(), grid[i * 3 + ch]))
            }
            val pw = fitPlane(whitePts) ?: continue
            val pk = fitPlane(blackPts) ?: continue
            val cx = (s - 1) / 2.0
            val wGlobal = pw[0] + pw[1] * cx + pw[2] * cx
            val kGlobal = pk[0] + pk[1] * cx + pk[2] * cx
            if (wGlobal - kGlobal < GAIN_MIN_RANGE) continue
            for (y in 0 until s) for (x in 0 until s) {
                val i = y * s + x
                val wLocal = pw[0] + pw[1] * x + pw[2] * y
                val kLocal = pk[0] + pk[1] * x + pk[2] * y
                val span = maxOf(wLocal - kLocal, GAIN_MIN_RANGE)
                out[i * 3 + ch] = (grid[i * 3 + ch] - kLocal) * ((wGlobal - kGlobal) / span) + kGlobal
            }
        }
        return out
    }

    // --- Stage 9: module sampling (3x3 bilinear average at each center) ---

    private fun sampleGrid(img: RgbImage, hm: DoubleArray, s: Int): DoubleArray {
        val grid = DoubleArray(s * s * 3)
        for (y in 0 until s) for (x in 0 until s) {
            val p = Homography.applyH(hm, x + 0.5, y + 0.5)
            for (ch in 0 until 3) {
                var acc = 0.0
                for (dy in doubleArrayOf(-1.0, 0.0, 1.0)) {
                    for (dx in doubleArrayOf(-1.0, 0.0, 1.0)) {
                        acc += Homography.bilinear(img, p[0] + dx, p[1] + dy, ch)
                    }
                }
                grid[(y * s + x) * 3 + ch] = acc / 9.0
            }
        }
        return grid
    }

    /** Equalize channel whites using known-white function cells: a WB cast must
     * not disguise an achromatic B/W print. Grayscale path only. */
    private fun whiteBalanceForGray(grid: DoubleArray, version: Int): DoubleArray {
        val s = Layout.side(version)
        val (_, whiteMask) = DecodeMatrix.bwTemplate(version)
        val w = DoubleArray(3)
        var n = 0
        for (i in 0 until s * s) {
            if (whiteMask[i]) {
                for (ch in 0 until 3) w[ch] += grid[i * 3 + ch]
                n++
            }
        }
        for (ch in 0 until 3) w[ch] /= n
        val meanW = (w[0] + w[1] + w[2]) / 3.0
        val out = grid.copyOf()
        for (ch in 0 until 3) {
            if (w[ch] > 30.0) {
                val scale = meanW / w[ch]
                for (i in 0 until s * s) out[i * 3 + ch] = grid[i * 3 + ch] * scale
            }
        }
        return out
    }

    /** (refs or null, patchAchromatic): grayscale detection — 8 achromatic,
     * correctly-ordered, cleanly-separated luma references. */
    private fun grayscaleRefs(grid: DoubleArray, s: Int): Pair<DoubleArray?, Boolean> {
        val coords = Layout.calibrationCellCoords(s)
        var spreadSum = 0.0
        val lumas = DoubleArray(8)
        for (i in 0 until 8) {
            val x = coords[i][0]
            val y = coords[i][1]
            val r = grid[(y * s + x) * 3]
            val g = grid[(y * s + x) * 3 + 1]
            val b = grid[(y * s + x) * 3 + 2]
            spreadSum += maxOf(r, g, b) - minOf(r, g, b)
            lumas[i] = (r + g + b) / 3.0
        }
        if (spreadSum / 8.0 > GRAY_SPREAD_MAX) return Pair(null, false)
        var prev = Double.NEGATIVE_INFINITY
        for (idx in GRAY_LUMA_ORDER) {
            if (prev != Double.NEGATIVE_INFINITY && lumas[idx] - prev < GRAY_MIN_GAP) {
                return Pair(null, true)
            }
            prev = lumas[idx]
        }
        return Pair(lumas, true)
    }

    /** Whether the data region is achromatic — decides if the 2-means color
     * fallback could possibly help or would only emit garbage. */
    private fun dataAchromatic(grid: DoubleArray, version: Int): Boolean {
        val s = Layout.side(version)
        val region = Layout.functionRegion(version)
        var total = 0.0
        var n = 0
        for (i in 0 until s * s) {
            if (!region[i]) {
                val r = grid[i * 3]
                val g = grid[i * 3 + 1]
                val b = grid[i * 3 + 2]
                total += maxOf(r, g, b) - minOf(r, g, b)
                n++
            }
        }
        return total / n <= GRAY_SPREAD_MAX
    }

    /** Nearest-reference-luma classification; ties resolve to the lower index. */
    private fun classifyGrayscale(grid: DoubleArray, refs: DoubleArray, s: Int): ByteArray {
        val matrix = ByteArray(s * s)
        for (i in 0 until s * s) {
            val v = (grid[i * 3] + grid[i * 3 + 1] + grid[i * 3 + 2]) / 3.0
            var bestIdx = 0
            var bestD = abs(v - refs[0])
            for (k in 1 until 8) {
                val d = abs(v - refs[k])
                if (d < bestD) {
                    bestD = d
                    bestIdx = k
                }
            }
            matrix[i] = bestIdx.toByte()
        }
        return matrix
    }

    private fun readFormatStage7(binary: BooleanArray, w: Int, h: Int,
                                 hm: DoubleArray, s: Int): Int {
        var word = 0
        val copies = Layout.formatCopyCoords(s)
        for (bitPos in 0 until 8) {
            var votes = 0
            for (copy in copies) {
                val p = Homography.applyH(hm, copy[bitPos][0] + 0.5, copy[bitPos][1] + 0.5)
                val cx = minOf(maxOf(floor(p[0] + 0.5).toInt(), 1), w - 2)
                val cy = minOf(maxOf(floor(p[1] + 0.5).toInt(), 1), h - 2)
                var darkCount = 0
                for (dy in -1..1) for (dx in -1..1) {
                    if (binary[(cy + dy) * w + (cx + dx)]) darkCount++
                }
                if (darkCount >= 5) votes++
            }
            word = (word shl 1) or (if (votes >= 2) 1 else 0)
        }
        return word
    }

    // --- The pipeline ---

    fun decodePhoto(input: RgbImage): Pair<DecodeResult, PhotoTrace> {
        val trace = PhotoTrace()
        var deepest = PhotoFail("no finder triad", "finder")
        fun noteFail(f: PhotoFail) {
            if ((STAGE_RANK[f.stage] ?: 99) >= (STAGE_RANK[deepest.stage] ?: -1)) deepest = f
        }
        try {
            val img = Binarize.downscale(input)
            val w = img.width
            val h = img.height
            val lum = Binarize.luminanceSum(img)
            val binary = Binarize.adaptiveThreshold(lum, w, h)

            val clusters = Finder.clusterCandidates(Finder.scanFinders(binary, w, h))
            val triads = Finder.selectTriads(clusters)
            if (triads.isEmpty()) throw PhotoFail("no finder triad", "finder")

            var chosen: Array<Any>? = null
            for (triad in triads) {
                val tl = Finder.refineCenter(binary, w, h, triad.tl[0], triad.tl[1], triad.module)
                val tr = Finder.refineCenter(binary, w, h, triad.tr[0], triad.tr[1], triad.module)
                val bl = Finder.refineCenter(binary, w, h, triad.bl[0], triad.bl[1], triad.module)
                val hUnit = Homography.solveDlt(
                    arrayOf(doubleArrayOf(0.0, 0.0), doubleArrayOf(1.0, 0.0),
                            doubleArrayOf(0.0, 1.0), doubleArrayOf(1.0, 1.0)),
                    arrayOf(tl, tr, bl,
                            doubleArrayOf(tr[0] + bl[0] - tl[0], tr[1] + bl[1] - tl[1])))
                if (hUnit == null) {
                    noteFail(PhotoFail("no finder triad", "provisional homography"))
                    continue
                }
                var foundCorner = false
                for (band in CORNER_BANDS) {
                    val c0 = coarseRingCorner(binary, w, h, tl, tr, bl, band) ?: continue
                    foundCorner = true
                    val s = try {
                        detectVersion(binary, w, h, tl, tr, bl, c0)
                    } catch (e: PhotoFail) {
                        noteFail(e)
                        continue
                    }
                    chosen = arrayOf(tl, tr, bl, c0, s)
                    break
                }
                if (chosen != null) break
                if (!foundCorner) noteFail(PhotoFail("no finder triad", "ring corner"))
            }
            if (chosen == null) throw deepest
            @Suppress("UNCHECKED_CAST")
            val tl = chosen[0] as DoubleArray
            val tr = chosen[1] as DoubleArray
            val bl = chosen[2] as DoubleArray
            val c0 = chosen[3] as DoubleArray
            val s = chosen[4] as Int
            trace.s = s
            trace.imageWidth = w
            trace.imageHeight = h
            trace.cornersImage = arrayOf(tl, tr, bl, c0)  // BR refined below
            trace.modulePx = sqrt((tr[0] - tl[0]) * (tr[0] - tl[0]) +
                (tr[1] - tl[1]) * (tr[1] - tl[1])) / (s - 7.0)
            val version = Layout.versionFromSide(s)!!

            val (br, fromFit) = refineBrCorner(binary, w, h, c0, s, tl, tr, bl)
            trace.brCorner = br
            trace.brFromFit = fromFit
            var hm = candidateH(s, tl, tr, bl, br)
            if (hm == null || !checkHSane(hm, s, w, h)) {
                hm = candidateH(s, tl, tr, bl, c0)
                trace.brCorner = c0
                trace.brFromFit = false
                if (hm == null || !checkHSane(hm, s, w, h)) {
                    throw PhotoFail("no finder triad", "final homography")
                }
            }
            trace.cornersImage = arrayOf(tl, tr, bl, trace.brCorner!!)

            // Stage 7 — normative luminance-only format read.
            val word = readFormatStage7(binary, w, h, hm, s)
            if (!Layout.formatParityOk(word)) throw PhotoFail("format parity fail", "format")
            if (!Layout.formatFieldsValid(word)) throw PhotoFail("format invalid", "format")
            val fmt = Layout.parseFormatWord(word)!!
            if (fmt.first != version) throw PhotoFail("version mismatch", "format")

            // Stages 8-9.
            val gridRaw = sampleGrid(img, hm, s)
            val clipped = DecodeMatrix.saturationClipped(gridRaw, s)
            val grid = gainNormalize(gridRaw, version)

            var (thresholds, calOk) = DecodeMatrix.calibrationThresholds(grid, s)
            if (clipped) calOk = false
            var grayRefs: DoubleArray? = null
            var grayGrid: DoubleArray? = null
            if (!calOk) {
                // Grayscale detection MUST precede the 2-means fallback (which
                // can half-pass on 8-level achromatic data and emit garbage).
                // Runs on a white-balanced copy so a cast cannot disguise it.
                grayGrid = whiteBalanceForGray(grid, version)
                val (refs, patchAchromatic) = grayscaleRefs(grayGrid, s)
                grayRefs = refs
                if (grayRefs == null) {
                    if (patchAchromatic && dataAchromatic(grayGrid, version)) {
                        // Degraded B/W capture: refuse honestly.
                        throw PhotoFail("calibration invalid", "calibration")
                    }
                    val fallback = DecodeMatrix.fallbackThresholds(grid, version)
                        ?: throw PhotoFail("calibration invalid", "calibration")
                    thresholds = fallback
                    trace.calibrationFallback = true
                }
            }

            val matrix: ByteArray
            if (grayRefs != null) {
                trace.grayscale = true
                matrix = classifyGrayscale(grayGrid!!, grayRefs, s)
            } else {
                matrix = ByteArray(s * s)
                for (i in 0 until s * s) {
                    val rBit = if (grid[i * 3] >= thresholds[0]) 4 else 0
                    val gBit = if (grid[i * 3 + 1] >= thresholds[1]) 2 else 0
                    val bBit = if (grid[i * 3 + 2] >= thresholds[2]) 1 else 0
                    matrix[i] = (rBit or gBit or bBit).toByte()
                }
            }
            trace.matrix = matrix

            // Stage 10 — the shared back half, driven by the stage-7 word.
            var result = DecodeMatrix.decode(matrix, s, formatOverride = fmt)
            if (result.ok && trace.calibrationFallback) {
                result = result.copy(flags = result.flags + "calibration fallback")
            }
            if (result.ok && trace.grayscale) {
                result = result.copy(flags = result.flags + "grayscale")
            }
            if (!result.ok) trace.failStage = "matrix"
            return Pair(result, trace)
        } catch (e: PhotoFail) {
            trace.failStage = e.stage
            return Pair(DecodeResult(false, e.reason), trace)
        }
    }
}
