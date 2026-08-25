// SPEC 8 stages 1-2: downscale + luminance + adaptive threshold.
// Mirrors core-py/prism8/binarize.py. Exact integer arithmetic throughout;
// the integral image is Long (a 12 MP un-downscaled frame overflows Int).
package prism8

/** Packed-RGB image: pixels[y * width + x] = 0x??RRGGBB (alpha ignored). */
class RgbImage(val width: Int, val height: Int, val pixels: IntArray) {
    init { require(pixels.size == width * height) }
    fun r(i: Int): Int = (pixels[i] shr 16) and 0xFF
    fun g(i: Int): Int = (pixels[i] shr 8) and 0xFF
    fun b(i: Int): Int = pixels[i] and 0xFF
}

object Binarize {
    const val MAX_LONG_EDGE = 1080

    /** Integer decimation to <= ~1080 px on the long edge (stride slicing). */
    fun downscale(img: RgbImage): RgbImage {
        val longEdge = maxOf(img.width, img.height)
        val step = (longEdge + MAX_LONG_EDGE - 1) / MAX_LONG_EDGE
        if (step <= 1) return img
        val w = (img.width + step - 1) / step
        val h = (img.height + step - 1) / step
        val out = IntArray(w * h)
        for (y in 0 until h) for (x in 0 until w) {
            out[y * w + x] = img.pixels[(y * step) * img.width + (x * step)]
        }
        return RgbImage(w, h, out)
    }

    /** r+g+b (0..765) — an exact, monotone luminance proxy. */
    fun luminanceSum(img: RgbImage): IntArray =
        IntArray(img.width * img.height) { img.r(it) + img.g(it) + img.b(it) }

    /**
     * True = dark. A pixel is dark iff it is below BOTH the local window mean
     * (integral image, minus a small bias) AND the global dark/light midpoint
     * (2nd/98th percentile) — the global cap stops phantom darks along the
     * quiet-zone boundary. All arithmetic exact integers.
     */
    fun adaptiveThreshold(lum: IntArray, width: Int, height: Int,
                          windowDiv: Int = 8, bias: Int = 8): BooleanArray {
        val win = maxOf(16, minOf(height, width) / windowDiv)
        val half = win / 2

        val sorted = lum.copyOf()
        sorted.sort()
        val kLo = maxOf(0, sorted.size * 2 / 100)
        val kHi = minOf(sorted.size - 1, sorted.size * 98 / 100)
        val globalMid = (sorted[kLo] + sorted[kHi]) / 2

        // Integral image with a zero border row/column.
        val iw = width + 1
        val integral = LongArray(iw * (height + 1))
        for (y in 1..height) {
            var rowSum = 0L
            for (x in 1..width) {
                rowSum += lum[(y - 1) * width + (x - 1)]
                integral[y * iw + x] = integral[(y - 1) * iw + x] + rowSum
            }
        }

        val out = BooleanArray(width * height)
        for (y in 0 until height) {
            val y0 = maxOf(0, y - half)
            val y1 = minOf(height, y + half + 1)
            for (x in 0 until width) {
                val x0 = maxOf(0, x - half)
                val x1 = minOf(width, x + half + 1)
                val area = (y1 - y0).toLong() * (x1 - x0)
                val windowSum = integral[y1 * iw + x1] - integral[y1 * iw + x0] -
                    integral[y0 * iw + x1] + integral[y0 * iw + x0]
                val l = lum[y * width + x]
                out[y * width + x] =
                    l.toLong() * area < windowSum - bias.toLong() * 3 * area && l < globalMid
            }
        }
        return out
    }
}
