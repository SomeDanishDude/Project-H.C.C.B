// SPEC 2 — module palette: the 8 corners of the RGB cube.
// Index bits are (R G B), R most significant, B least significant.
// Mirrors core-py/prism8/palette.py line for line.
package prism8

object Palette {
    val HEX = arrayOf(
        "#000000", "#0000FF", "#00FF00", "#00FFFF",
        "#FF0000", "#FF00FF", "#FFFF00", "#FFFFFF",
    )

    /** Packed 0xRRGGBB per palette index. */
    val RGB = intArrayOf(
        0x000000, 0x0000FF, 0x00FF00, 0x00FFFF,
        0xFF0000, 0xFF00FF, 0xFFFF00, 0xFFFFFF,
    )

    const val BLACK = 0
    const val WHITE = 7

    /** Classify a pixel as three independent binary decisions (SPEC 2). */
    fun rgbToIndex(r: Double, g: Double, b: Double, threshold: Double = 128.0): Int =
        (if (r >= threshold) 4 else 0) or (if (g >= threshold) 2 else 0) or (if (b >= threshold) 1 else 0)

    /**
     * Luminance-domain read of a palette index: black and the single-channel
     * primaries count as dark; two-channel secondaries and white count as light.
     */
    fun isDark(index: Int): Boolean =
        Integer.bitCount(index and 0b111) <= 1
}
