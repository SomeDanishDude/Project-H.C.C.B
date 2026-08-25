// Hand-rolled geometry numerics (SPEC 8 stages 4-6, doctrine 9.1).
// Mirrors core-py/prism8/homography.py line for line: plain doubles, only
// + - * / sqrt, fixed evaluation order, explicit reduction loops.
package prism8

import kotlin.math.abs
import kotlin.math.sqrt

object Homography {
    /** Solve A x = b with partial pivoting. Null if singular. */
    fun gaussSolve(a: Array<DoubleArray>, b: DoubleArray): DoubleArray? {
        val n = b.size
        val m = Array(n) { r -> DoubleArray(n + 1) { c -> if (c < n) a[r][c] else b[r] } }
        for (col in 0 until n) {
            var piv = col
            var best = abs(m[col][col])
            for (r in col + 1 until n) {
                val v = abs(m[r][col])
                if (v > best) { best = v; piv = r }
            }
            if (best < 1e-12) return null
            if (piv != col) { val t = m[col]; m[col] = m[piv]; m[piv] = t }
            val inv = 1.0 / m[col][col]
            for (c in col..n) m[col][c] = m[col][c] * inv
            for (r in 0 until n) {
                if (r != col && m[r][col] != 0.0) {
                    val f = m[r][col]
                    for (c in col..n) m[r][c] = m[r][c] - f * m[col][c]
                }
            }
        }
        return DoubleArray(n) { m[it][n] }
    }

    /** 3x3 homography (row-major 9 doubles) mapping 4 src points to dst, or null. */
    fun solveDlt(src: Array<DoubleArray>, dst: Array<DoubleArray>): DoubleArray? {
        require(src.size == 4 && dst.size == 4)
        val a = Array(8) { DoubleArray(8) }
        val b = DoubleArray(8)
        for (p in 0 until 4) {
            val x = src[p][0]; val y = src[p][1]
            val u = dst[p][0]; val v = dst[p][1]
            a[2 * p] = doubleArrayOf(x, y, 1.0, 0.0, 0.0, 0.0, -x * u, -y * u)
            b[2 * p] = u
            a[2 * p + 1] = doubleArrayOf(0.0, 0.0, 0.0, x, y, 1.0, -x * v, -y * v)
            b[2 * p + 1] = v
        }
        val h = gaussSolve(a, b) ?: return null
        return doubleArrayOf(h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7], 1.0)
    }

    fun applyH(h: DoubleArray, x: Double, y: Double): DoubleArray {
        val w = h[6] * x + h[7] * y + h[8]
        return doubleArrayOf((h[0] * x + h[1] * y + h[2]) / w,
                             (h[3] * x + h[4] * y + h[5]) / w)
    }

    /** Bilinear sample of one channel at a fractional point, clamped like numpy's clip. */
    fun bilinear(img: RgbImage, xIn: Double, yIn: Double, channel: Int): Double {
        val x = minOf(maxOf(xIn, 0.0), img.width - 1.001)
        val y = minOf(maxOf(yIn, 0.0), img.height - 1.001)
        val x0 = x.toInt()
        val y0 = y.toInt()
        val fx = x - x0
        val fy = y - y0
        fun px(xx: Int, yy: Int): Double {
            val i = yy * img.width + xx
            return when (channel) {
                0 -> img.r(i).toDouble()
                1 -> img.g(i).toDouble()
                else -> img.b(i).toDouble()
            }
        }
        val top = px(x0, y0) + (px(x0 + 1, y0) - px(x0, y0)) * fx
        val bot = px(x0, y0 + 1) + (px(x0 + 1, y0 + 1) - px(x0, y0 + 1)) * fx
        return top + (bot - top) * fy
    }

    /** TLS line through points -> (px, py, dx, dy) or null. Explicit reductions. */
    fun fitLineTls(points: List<DoubleArray>): DoubleArray? {
        val n = points.size
        if (n < 2) return null
        var sx = 0.0
        var sy = 0.0
        for (p in points) { sx += p[0]; sy += p[1] }
        val mx = sx / n
        val my = sy / n
        var sxx = 0.0
        var sxy = 0.0
        var syy = 0.0
        for (p in points) {
            val ux = p[0] - mx
            val uy = p[1] - my
            sxx += ux * ux
            sxy += ux * uy
            syy += uy * uy
        }
        val tr = sxx + syy
        val diff = sxx - syy
        val disc = diff * diff + 4.0 * sxy * sxy
        val root = sqrt(disc)
        val lam = (tr + root) / 2.0
        var dx = sxy
        var dy = lam - sxx
        var norm = sqrt(dx * dx + dy * dy)
        if (norm < 1e-12) {
            dx = lam - syy
            dy = sxy
            norm = sqrt(dx * dx + dy * dy)
            if (norm < 1e-12) return null
        }
        return doubleArrayOf(mx, my, dx / norm, dy / norm)
    }

    fun intersectLines(l1: DoubleArray, l2: DoubleArray): DoubleArray? {
        val denom = l1[2] * l2[3] - l1[3] * l2[2]
        if (abs(denom) < 1e-12) return null
        val t = ((l2[0] - l1[0]) * l2[3] - (l2[1] - l1[1]) * l2[2]) / denom
        return doubleArrayOf(l1[0] + t * l1[2], l1[1] + t * l1[3])
    }
}
