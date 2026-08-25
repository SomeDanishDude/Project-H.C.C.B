// Structural + golden-vector tests mirroring core-py's suite.
package prism8

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

private fun specDir() = File(System.getProperty("prism8.specDir"))

private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
private fun unhex(s: String) = ByteArray(s.length / 2) {
    ((Character.digit(s[2 * it], 16) shl 4) + Character.digit(s[2 * it + 1], 16)).toByte()
}

class LayoutTest {
    @Test fun moduleBudgets() {
        val expected = mapOf(1 to 551, 2 to 1063, 3 to 1703, 4 to 2471)
        for (v in Layout.VERSIONS) {
            val s = Layout.side(v)
            assertEquals(21 + 8 * v, s)
            assertEquals(264 + 2 * (s - 16), Layout.functionRegion(v).count { it })
            assertEquals(expected[v]!!, Layout.dataModuleCount(v))
            assertEquals(expected[v]!! * 2, Layout.placementPath(v).size)
        }
    }

    @Test fun formatWords() {
        assertEquals(0b01001011, Layout.buildFormatWord(2, Ecc.M, 1))
        assertEquals(0b00100001, Layout.buildFormatWord(1, Ecc.L, 0))
        for (v in Layout.VERSIONS) for (e in Ecc.entries) for (m in 0..3) {
            val w = Layout.buildFormatWord(v, e, m)
            assertEquals(Triple(v, e, m), Layout.parseFormatWord(w))
        }
        assertNull(Layout.parseFormatWord(0b00100000)) // odd weight
        assertNull(Layout.parseFormatWord(0b00000000)) // version 0
        assertNull(Layout.parseFormatWord(0b00111001)) // ecc 11
    }

    @Test fun blockStructures() {
        assertEquals(listOf(Pair(154, 52)), Rs.blockStructure(1, Ecc.M))
        assertEquals(listOf(Pair(186, 26), Pair(186, 27), Pair(186, 27)),
                     Rs.blockStructure(3, Ecc.L))
        assertEquals(listOf(Pair(139, 92), Pair(139, 92), Pair(139, 93), Pair(139, 93)),
                     Rs.blockStructure(4, Ecc.H))
    }
}

class PayloadTest {
    @Test fun crcSpecVector() {
        assertEquals(0x29B1, Payload.crc16("123456789".toByteArray()))
    }

    @Test fun envelopeRoundTrip() {
        val env = Payload.buildEnvelope(Payload.TYPE_TEXT, "hello".toByteArray())
        val (ptype, body, warning) = Payload.parseEnvelope(env)
        assertEquals(Payload.TYPE_TEXT, ptype)
        assertArrayEquals("hello".toByteArray(), body)
        assertNull(warning)
    }

    @Test fun wifiRoundTripWithNulSsid() {
        val ssid = byteArrayOf(0x63, 0x61, 0x66, 0x00, 0x65)
        val body = Payload.buildWifiBody(ssid, "hunter2xx".toByteArray(), 2, hidden = true)
        val parsed = Payload.parseWifiBody(body)
        assertArrayEquals(ssid, parsed.ssid)
        assertEquals(2, parsed.auth)
        assertTrue(parsed.hidden)
    }
}

class GoldenVectorsTest {
    private fun check(version: Int, ecc: Ecc, dirName: String) {
        val d = File(specDir(), "test-vectors/$dirName")
        val meta = File(d, "meta.json").readText()
        val body = Regex("\"body_utf8\": \"(.*?)\"").find(meta)!!.groupValues[1]
            .replace("\\u2014", "—").toByteArray()

        val envelope = Payload.buildEnvelope(Payload.TYPE_TEXT, body)
        assertEquals(File(d, "payload.hex").readText().trim(), hex(envelope))

        val filled = Rs.fillPayload(envelope, version, ecc)
        assertEquals(File(d, "filled.hex").readText().trim(), hex(filled))

        val stream = Rs.encodeCodewords(filled, version, ecc)
        assertEquals(File(d, "interleaved.hex").readText().trim(), hex(stream))

        val symbols = Encode.codewordsToSymbols(stream, Layout.dataModuleCount(version))
        assertEquals(File(d, "modules.txt").readText().trim(),
                     symbols.joinToString(""))

        val result = Encode.encode(body, Payload.TYPE_TEXT, version, ecc)
        val matrixText = (0 until result.side).joinToString("\n") { y ->
            (0 until result.side).joinToString("") { x ->
                result.matrix[y * result.side + x].toInt().toString()
            }
        }
        assertEquals(File(d, "matrix.txt").readText().trim(), matrixText)

        // And the golden matrix decodes back.
        val decoded = DecodeMatrix.decode(result.matrix, result.side)
        assertTrue(decoded.ok)
        assertArrayEquals(body, decoded.body)
    }

    @Test fun v1M() = check(1, Ecc.M, "v1-M")
    @Test fun v2H() = check(2, Ecc.H, "v2-H")
    @Test fun v4L() = check(4, Ecc.L, "v4-L")
}

class RsDifferentialTest {
    /** Every corrupted-block case must match reedsolo's exact outcome. */
    @Test fun matchesReedsolo() {
        val cases = File(System.getProperty("prism8.testRes"), "rs_differential.txt")
            .readLines().filter { it.isNotBlank() }
        assertTrue(cases.size >= 60)
        for ((i, line) in cases.withIndex()) {
            val parts = line.split(" ")
            val pLen = parts[1].toInt()
            val block = unhex(parts[2])
            val expected = parts[3]
            val actual = try {
                hex(Rs.rsDecodeBlock(block, pLen, 0))
            } catch (e: RsBlockException) {
                "FAIL"
            }
            assertEquals("case $i", expected, actual)
        }
    }

    @Test fun parityMatchesConstants() {
        // RS test vector from spec/constants.json: data 000102..0f, 10 parity.
        val constants = File(specDir(), "constants.json").readText()
        val dataHex = Regex("\"data\": \"([0-9a-f]+)\"").find(constants)!!.groupValues[1]
        val parityHex = Regex("\"parity\": \"([0-9a-f]+)\"").find(constants)!!.groupValues[1]
        assertEquals(parityHex, hex(Rs.rsParity(unhex(dataHex), parityHex.length / 2)))
    }
}

class RoundTripTest {
    @Test fun allVersionsAllEcc() {
        val rng = java.util.Random(42)
        for (v in Layout.VERSIONS) for (e in Ecc.entries) {
            val n = Rs.netPayload(v, e) / 2
            val body = ByteArray(n).also { rng.nextBytes(it) }
            val r = Encode.encode(body, Payload.TYPE_BYTES, v, e)
            val d = DecodeMatrix.decode(r.matrix, r.side)
            assertTrue("V$v@$e", d.ok)
            assertArrayEquals(body, d.body)
        }
    }

    @Test fun corruptionWithinBudgetRecovers() {
        val body = "corrupt me gently".toByteArray()
        val r = Encode.encode(body, Payload.TYPE_TEXT, 1, Ecc.M)
        val region = Layout.functionRegion(1)
        val rng = java.util.Random(7)
        val corrupted = r.matrix.copyOf()
        var flips = 0
        while (flips < 10) {
            val i = rng.nextInt(region.size)
            if (!region[i]) {
                corrupted[i] = (corrupted[i].toInt() xor (1 + rng.nextInt(7))).toByte()
                flips++
            }
        }
        val d = DecodeMatrix.decode(corrupted, r.side)
        assertTrue(d.ok)
        assertArrayEquals(body, d.body)
    }

    @Test fun heavyCorruptionFailsCleanly() {
        val r = Encode.encode("the truth".toByteArray(), Payload.TYPE_TEXT, 1, Ecc.L)
        val corrupted = r.matrix.copyOf()
        val rng = java.util.Random(3)
        val region = Layout.functionRegion(1)
        for (i in region.indices) {
            if (!region[i] && rng.nextInt(100) < 60) {
                corrupted[i] = rng.nextInt(8).toByte()
            }
        }
        val d = DecodeMatrix.decode(corrupted, r.side)
        assertFalse(d.ok && !d.body.contentEquals("the truth".toByteArray()))
    }
}
