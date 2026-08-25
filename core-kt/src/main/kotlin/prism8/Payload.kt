// SPEC 6 — payload envelope, CRC-16/CCITT-FALSE, content types.
// Mirrors core-py/prism8/payload.py.
package prism8

class EnvelopeException(reason: String) : Exception(reason)

data class WifiCredentials(
    val ssid: ByteArray,
    val password: ByteArray,
    val auth: Int,
    val hidden: Boolean,
)

object Payload {
    val MAGIC = byteArrayOf(0x50, 0x38) // "P8"
    const val FMT_VER = 0x01

    const val TYPE_TEXT = 0
    const val TYPE_URL = 1
    const val TYPE_WIFI = 2
    const val TYPE_CONTACT = 3    // reserved — undefined; MUST NOT be emitted
    const val TYPE_BYTES = 4
    const val TYPE_ENCRYPTED = 5  // reserved — undefined; MUST NOT be emitted

    val EMITTABLE_TYPES = setOf(TYPE_TEXT, TYPE_URL, TYPE_WIFI, TYPE_BYTES)
    val KNOWN_TYPES = setOf(TYPE_TEXT, TYPE_URL, TYPE_WIFI, TYPE_BYTES)

    const val WIFI_HIDDEN_FLAG = 0x80
    const val ENVELOPE_OVERHEAD = 8

    /** CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection, xorout 0. */
    fun crc16(data: ByteArray): Int {
        var crc = 0xFFFF
        for (byte in data) {
            crc = crc xor ((byte.toInt() and 0xFF) shl 8)
            repeat(8) {
                crc = if (crc and 0x8000 != 0) (crc shl 1) xor 0x1021 else crc shl 1
                crc = crc and 0xFFFF
            }
        }
        return crc
    }

    fun buildEnvelope(ptype: Int, body: ByteArray): ByteArray {
        require(ptype in EMITTABLE_TYPES) {
            "type $ptype is reserved/undefined — encoders MUST NOT emit it"
        }
        require(body.size <= 0xFFFF) { "body exceeds 65535 bytes" }
        val inner = ByteArray(4 + body.size)
        inner[0] = FMT_VER.toByte()
        inner[1] = ptype.toByte()
        inner[2] = (body.size and 0xFF).toByte()          // little-endian length
        inner[3] = ((body.size shr 8) and 0xFF).toByte()
        body.copyInto(inner, 4)
        val crc = crc16(inner)
        return MAGIC + inner + byteArrayOf((crc and 0xFF).toByte(), ((crc shr 8) and 0xFF).toByte())
    }

    /**
     * Parse an envelope from the start of `data` (trailing fill ignored).
     * Returns Triple(type, body, warning) — warning is "unknown payload type"
     * for reserved/unknown types (SPEC 6.2). Throws EnvelopeException otherwise.
     */
    fun parseEnvelope(data: ByteArray): Triple<Int, ByteArray, String?> {
        if (data.size < ENVELOPE_OVERHEAD) throw EnvelopeException("envelope truncated")
        if (data[0] != MAGIC[0] || data[1] != MAGIC[1]) throw EnvelopeException("bad magic")
        val fmtVer = data[2].toInt() and 0xFF
        if (fmtVer != FMT_VER) {
            throw EnvelopeException("unsupported payload-format version $fmtVer")
        }
        val ptype = data[3].toInt() and 0xFF
        val length = (data[4].toInt() and 0xFF) or ((data[5].toInt() and 0xFF) shl 8)
        if (6 + length + 2 > data.size) throw EnvelopeException("length field exceeds available data")
        val body = data.copyOfRange(6, 6 + length)
        val storedCrc = (data[6 + length].toInt() and 0xFF) or
            ((data[7 + length].toInt() and 0xFF) shl 8)
        if (crc16(data.copyOfRange(2, 6 + length)) != storedCrc) {
            throw EnvelopeException("crc mismatch")
        }
        val warning = if (ptype in KNOWN_TYPES) null else "unknown payload type"
        return Triple(ptype, body, warning)
    }

    // --- Type 2 — Wi-Fi credentials (SPEC 6.2) ---

    fun buildWifiBody(ssid: ByteArray, password: ByteArray, auth: Int, hidden: Boolean = false): ByteArray {
        require(ssid.size <= 32) { "ssid must be 0-32 octets" }
        require(password.size <= 63) { "password must be 0-63 octets" }
        require(auth in 0..3) { "invalid auth value $auth" }
        require(!(auth == 0 && password.isNotEmpty())) { "open network must have an empty password" }
        val authByte = auth or (if (hidden) WIFI_HIDDEN_FLAG else 0)
        return byteArrayOf(ssid.size.toByte()) + ssid +
            byteArrayOf(password.size.toByte()) + password + byteArrayOf(authByte.toByte())
    }

    fun parseWifiBody(body: ByteArray): WifiCredentials {
        var pos = 0
        if (pos >= body.size) throw EnvelopeException("wifi body truncated")
        val ssidLen = body[pos].toInt() and 0xFF
        pos += 1
        if (ssidLen > 32 || pos + ssidLen > body.size) throw EnvelopeException("wifi body invalid ssid")
        val ssid = body.copyOfRange(pos, pos + ssidLen)
        pos += ssidLen
        if (pos >= body.size) throw EnvelopeException("wifi body truncated")
        val passLen = body[pos].toInt() and 0xFF
        pos += 1
        if (passLen > 63 || pos + passLen > body.size) throw EnvelopeException("wifi body invalid password")
        val password = body.copyOfRange(pos, pos + passLen)
        pos += passLen
        if (pos + 1 != body.size) throw EnvelopeException("wifi body length mismatch")
        val authByte = body[pos].toInt() and 0xFF
        val auth = authByte and 0x7F
        if (auth > 3) throw EnvelopeException("wifi auth value $auth invalid")
        return WifiCredentials(ssid, password, auth, authByte and WIFI_HIDDEN_FLAG != 0)
    }
}
