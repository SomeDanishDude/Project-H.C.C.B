// M6 parity gate (project description 10.4): byte-identical RGB in ->
// bit-identical matrix + payload out, versus the Python reference chain.
package prism8

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import javax.imageio.ImageIO

class ParityScenesTest {
    @Test fun scenesMatchPythonBitForBit() {
        val root = File(System.getProperty("prism8.testRes"), "scenes")
        val sceneDirs = root.listFiles { f -> f.isDirectory }!!.sortedBy { it.name }
        assertTrue("no scenes found", sceneDirs.size >= 10)
        val failures = StringBuilder()

        for (dir in sceneDirs) {
            val expected = File(dir, "expected.txt").readText().trim()
            val bi = ImageIO.read(File(dir, "scene.png"))
            val pixels = IntArray(bi.width * bi.height)
            bi.getRGB(0, 0, bi.width, bi.height, pixels, 0, bi.width)
            val img = RgbImage(bi.width, bi.height, pixels)

            val (result, trace) = Photo.decodePhoto(img)

            if (expected.startsWith("FAIL")) {
                val reason = expected.removePrefix("FAIL").trim()
                if (result.ok || result.reason != reason) {
                    failures.append("${dir.name}: expected FAIL '$reason', ")
                        .append("got ok=${result.ok} reason=${result.reason}\n")
                }
                continue
            }

            if (!result.ok) {
                failures.append("${dir.name}: expected OK, got FAIL ${result.reason} ")
                    .append("(stage ${trace.failStage})\n")
                continue
            }
            val expectedPayload = File(dir, "payload.hex").readText().trim()
            val actualPayload = result.body!!.joinToString("") { "%02x".format(it) }
            if (expectedPayload != actualPayload) {
                failures.append("${dir.name}: payload mismatch\n")
                continue
            }
            // Bit-identical matrix — the actual 10.4 gate.
            val expectedMatrix = File(dir, "matrix.txt").readText().trim()
                .lines().joinToString("") { it.trim() }
            val s = trace.s!!
            val actualMatrix = buildString {
                for (i in 0 until s * s) append(trace.matrix!![i].toInt())
            }
            if (expectedMatrix != actualMatrix) {
                var diff = 0
                for (i in expectedMatrix.indices) {
                    if (expectedMatrix[i] != actualMatrix[i]) diff++
                }
                failures.append("${dir.name}: matrix differs in $diff/${s * s} modules\n")
            }
            // Flags (e.g. 'calibration fallback') must match too.
            val expectedFlags = File(dir, "flags.txt").readText().trim()
            val actualFlags = if (result.flags.isEmpty()) "-" else result.flags.joinToString(",")
            if (expectedFlags != actualFlags) {
                failures.append("${dir.name}: flags '$actualFlags' != '$expectedFlags'\n")
            }
        }
        assertEquals(failures.toString(), 0, failures.length)
    }
}
