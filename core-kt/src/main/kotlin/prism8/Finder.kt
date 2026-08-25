// SPEC 8 stage 3: finder scan. Mirrors core-py/prism8/finder.py: run-length
// 1:1:3:1:1 scan, vertical cross-check, clustering, ranked triads, sub-pixel
// center refinement. Iteration orders match the Python (row-major scans,
// stable sorts) — they are load-bearing for M6 bit-parity.
package prism8

import kotlin.math.abs
import kotlin.math.sqrt

data class Candidate(val x: Double, val y: Double, val module: Double)

class Cluster(var x: Double, var y: Double, var module: Double, var hits: Int)

data class Triad(
    val tl: DoubleArray, val tr: DoubleArray, val bl: DoubleArray,
    val module: Double,
    val mTl: Double, val mTr: Double, val mBl: Double,
    val minHits: Int,
)

object Finder {
    private fun ratioOk(runs: IntArray): Boolean {
        val total = runs[0] + runs[1] + runs[2] + runs[3] + runs[4]
        if (total < 7) return false
        val m = total / 7.0
        val tol = maxOf(0.65, m * 0.55)
        return abs(runs[0] - m) < tol && abs(runs[1] - m) < tol &&
            abs(runs[2] - 3.0 * m) < 3.0 * tol &&
            abs(runs[3] - m) < tol && abs(runs[4] - m) < tol
    }

    /** One line of the binary image -> [(center, modulePx)] candidates. */
    private fun scanLine(line: BooleanArray): List<DoubleArray> {
        // Run boundaries: starts[i]..starts[i+1] spans run i.
        val starts = ArrayList<Int>()
        starts.add(0)
        for (i in 1 until line.size) if (line[i] != line[i - 1]) starts.add(i)
        starts.add(line.size)
        if (starts.size < 6) return emptyList()
        val out = ArrayList<DoubleArray>()
        val firstDark = if (line[0]) 0 else 1
        var i = firstDark
        while (i < starts.size - 5) {  // window uses starts[i..i+5]; matches range(_, len-5, 2)
            val runs = IntArray(5) { k -> starts[i + k + 1] - starts[i + k] }
            if (ratioOk(runs)) {
                // -0.5: boundaries are corner-convention; samplers use integer-center.
                val center = (starts[i + 2].toDouble() + starts[i + 3].toDouble()) / 2.0 - 0.5
                out.add(doubleArrayOf(center,
                    (runs[0] + runs[1] + runs[2] + runs[3] + runs[4]) / 7.0))
            }
            i += 2
        }
        return out
    }

    private fun column(binary: BooleanArray, width: Int, x: Int, y0: Int, y1: Int): BooleanArray =
        BooleanArray(y1 - y0) { binary[(y0 + it) * width + x] }

    private fun crossCheck(binary: BooleanArray, width: Int, height: Int,
                           x: Int, y: Double, module: Double): DoubleArray? {
        val span = (module * 6).toInt() + 2
        val y0 = maxOf(0, y.toInt() - span)
        val y1 = minOf(height, y.toInt() + span + 1)
        val col = column(binary, width, x, y0, y1)
        for (cm in scanLine(col)) {
            val cy = cm[0]
            val m = cm[1]
            if (abs((y0 + cy) - y) <= module * 2.0 && m / module > 0.4 && m / module < 2.5) {
                return doubleArrayOf(y0 + cy, m)
            }
        }
        return null
    }

    fun scanFinders(binary: BooleanArray, width: Int, height: Int,
                    rowStep: Int = 2): List<Candidate> {
        val candidates = ArrayList<Candidate>()
        var y = 0
        while (y < height) {
            val row = BooleanArray(width) { binary[y * width + it] }
            for (cm in scanLine(row)) {
                val cx = cm[0]
                val m = cm[1]
                val checked = crossCheck(binary, width, height,
                    minOf(cx.toInt(), width - 1), y.toDouble(), m)
                if (checked != null) {
                    candidates.add(Candidate(cx, checked[0], (m + checked[1]) / 2.0))
                }
            }
            y += rowStep
        }
        return candidates
    }

    fun clusterCandidates(candidates: List<Candidate>): List<Cluster> {
        val clusters = ArrayList<Cluster>()
        for (c in candidates) {
            var placed = false
            for (cl in clusters) {
                if (abs(c.x - cl.x) < cl.module * 2.5 && abs(c.y - cl.y) < cl.module * 2.5) {
                    val n = cl.hits
                    cl.x = (cl.x * n + c.x) / (n + 1)
                    cl.y = (cl.y * n + c.y) / (n + 1)
                    cl.module = (cl.module * n + c.module) / (n + 1)
                    cl.hits = n + 1
                    placed = true
                    break
                }
            }
            if (!placed) clusters.add(Cluster(c.x, c.y, c.module, 1))
        }
        return clusters.sortedByDescending { it.hits }.filter { it.hits >= 2 }
    }

    private fun triadScore(a: Cluster, b: Cluster, c: Cluster): Pair<Double, Triad>? {
        val v1x = b.x - a.x
        val v1y = b.y - a.y
        val v2x = c.x - a.x
        val v2y = c.y - a.y
        val l1 = sqrt(v1x * v1x + v1y * v1y)
        val l2 = sqrt(v2x * v2x + v2y * v2y)
        if (l1 < 1e-6 || l2 < 1e-6) return null
        val meanM = (a.module + b.module + c.module) / 3.0
        if (l1 < meanM * 6 || l2 < meanM * 6) return null
        val lenRatio = abs(l1 - l2) / maxOf(l1, l2)
        if (lenRatio > 0.40) return null
        val cos = abs(v1x * v2x + v1y * v2y) / (l1 * l2)
        if (cos > 0.50) return null
        val sizes = doubleArrayOf(a.module, b.module, c.module).sorted()
        val sizeRatio = sizes[2] / sizes[0]
        if (sizeRatio > 2.0) return null
        val score = cos + lenRatio + (sizeRatio - 1.0)
        val minHits = minOf(a.hits, b.hits, c.hits)
        val cross = v1x * v2y - v1y * v2x
        val triad = if (cross > 0) {
            Triad(doubleArrayOf(a.x, a.y), doubleArrayOf(b.x, b.y), doubleArrayOf(c.x, c.y),
                  meanM, a.module, b.module, c.module, minHits)
        } else {
            Triad(doubleArrayOf(a.x, a.y), doubleArrayOf(c.x, c.y), doubleArrayOf(b.x, b.y),
                  meanM, a.module, c.module, b.module, minHits)
        }
        return Pair(score, triad)
    }

    /** Ranked triads: cluster strength first, geometric score second (stable). */
    fun selectTriads(clusters: List<Cluster>, limit: Int = 8): List<Triad> {
        val top = clusters.take(10)
        val scored = ArrayList<Pair<Double, Triad>>()
        val n = top.size
        for (i in 0 until n) for (j in 0 until n) for (k in j + 1 until n) {
            if (i == j || i == k) continue
            val s = triadScore(top[i], top[j], top[k])
            if (s != null) scored.add(s)
        }
        return scored
            .sortedWith(compareBy({ -it.second.minHits }, { it.first }))
            .take(limit)
            .map { it.second }
    }

    /** Sub-pixel refine one finder center (SPEC 8 stage 4). */
    fun refineCenter(binary: BooleanArray, width: Int, height: Int,
                     cx: Double, cy: Double, module: Double): DoubleArray {
        val span = (module * 5).toInt() + 2

        fun middleRunCenter(line: BooleanArray, offset: Int, pos: Double): Double? {
            val starts = ArrayList<Int>()
            starts.add(0)
            for (i in 1 until line.size) if (line[i] != line[i - 1]) starts.add(i)
            starts.add(line.size)
            for (i in 0 until starts.size - 1) {
                val s = starts[i]
                val e = starts[i + 1]
                if (line[s] && s + offset <= pos && pos < e + offset) {
                    return if ((e - s) > 1.5 * module && (e - s) < 4.5 * module) {
                        offset + (s + e) / 2.0 - 0.5
                    } else null
                }
            }
            return null
        }

        val reach = maxOf(1, module.toInt())
        var sx = 0.0
        var nx = 0
        for (dy in -reach..reach) {
            val y = cy.toInt() + dy
            if (y in 0 until height) {
                val x0 = maxOf(0, cx.toInt() - span)
                val x1 = minOf(width, cx.toInt() + span)
                val row = BooleanArray(x1 - x0) { binary[y * width + x0 + it] }
                val c = middleRunCenter(row, x0, cx)
                if (c != null) { sx += c; nx++ }
            }
        }
        var sy = 0.0
        var ny = 0
        for (dx in -reach..reach) {
            val x = cx.toInt() + dx
            if (x in 0 until width) {
                val y0 = maxOf(0, cy.toInt() - span)
                val y1 = minOf(height, cy.toInt() + span)
                val col = column(binary, width, x, y0, y1)
                val c = middleRunCenter(col, y0, cy)
                if (c != null) { sy += c; ny++ }
            }
        }
        return doubleArrayOf(if (nx > 0) sx / nx else cx, if (ny > 0) sy / ny else cy)
    }
}
