// SPEC 5.4-5.6 — Reed-Solomon over GF(256), parity/block tables, interleaving.
// Field poly 0x11D, alpha = 2, fcr = 0, systematic blocks — reedsolo-compatible
// by construction; the decoder mirrors reedsolo's BM + Chien + Forney chain and
// is differentially tested against it (parity/rs-differential vectors).
package prism8

class RsBlockException(val block: Int) : Exception("RS block $block unrecoverable")

object Rs {
    const val PRIM = 0x11D

    // SPEC 5.5 frozen tables (the tables are the law).
    val CODEWORDS = mapOf(1 to 206, 2 to 398, 3 to 638, 4 to 926)
    val TOTAL_PARITY = mapOf(
        1 to mapOf(Ecc.L to 26, Ecc.M to 52, Ecc.H to 82),
        2 to mapOf(Ecc.L to 50, Ecc.M to 100, Ecc.H to 160),
        3 to mapOf(Ecc.L to 80, Ecc.M to 160, Ecc.H to 256),
        4 to mapOf(Ecc.L to 116, Ecc.M to 232, Ecc.H to 370),
    )
    val FILL_BYTES = intArrayOf(0xEC, 0x11)

    // GF(256) tables.
    private val exp = IntArray(512)
    private val log = IntArray(256)

    init {
        var x = 1
        for (i in 0 until 255) {
            exp[i] = x
            log[x] = i
            x = x shl 1
            if (x and 0x100 != 0) x = x xor PRIM
        }
        for (i in 255 until 512) exp[i] = exp[i - 255]
    }

    private fun gfMul(a: Int, b: Int): Int =
        if (a == 0 || b == 0) 0 else exp[log[a] + log[b]]

    private fun gfDiv(a: Int, b: Int): Int {
        require(b != 0)
        return if (a == 0) 0 else exp[Math.floorMod(log[a] + 255 - log[b], 255)]
    }

    private fun gfPow(x: Int, power: Int): Int =
        exp[Math.floorMod(log[x] * power, 255)]

    private fun gfInverse(x: Int): Int = exp[255 - log[x]]

    private fun polyScale(p: IntArray, x: Int): IntArray =
        IntArray(p.size) { gfMul(p[it], x) }

    private fun polyAdd(p: IntArray, q: IntArray): IntArray {
        val r = IntArray(maxOf(p.size, q.size))
        for (i in p.indices) r[i + r.size - p.size] = p[i]
        for (i in q.indices) r[i + r.size - q.size] = r[i + r.size - q.size] xor q[i]
        return r
    }

    private fun polyMul(p: IntArray, q: IntArray): IntArray {
        val r = IntArray(p.size + q.size - 1)
        for (j in q.indices) for (i in p.indices) {
            r[i + j] = r[i + j] xor gfMul(p[i], q[j])
        }
        return r
    }

    /** Horner evaluation; poly[0] is the highest-degree coefficient. */
    private fun polyEval(poly: IntArray, x: Int): Int {
        var y = poly[0]
        for (i in 1 until poly.size) y = gfMul(y, x) xor poly[i]
        return y
    }

    private val generatorCache = HashMap<Int, IntArray>()

    /** g(x) = prod_{i=0}^{nsym-1} (x - alpha^i), fcr = 0. */
    private fun generatorPoly(nsym: Int): IntArray = generatorCache.getOrPut(nsym) {
        var g = intArrayOf(1)
        for (i in 0 until nsym) g = polyMul(g, intArrayOf(1, gfPow(2, i)))
        g
    }

    /** Parity codewords for one systematic block. */
    fun rsParity(data: ByteArray, nsym: Int): ByteArray {
        val gen = generatorPoly(nsym)
        val out = IntArray(data.size + nsym)
        for (i in data.indices) out[i] = data[i].toInt() and 0xFF
        for (i in data.indices) {
            val coef = out[i]
            if (coef != 0) {
                for (j in 1 until gen.size) {
                    out[i + j] = out[i + j] xor gfMul(gen[j], coef)
                }
            }
        }
        return ByteArray(nsym) { out[data.size + it].toByte() }
    }

    // --- Decoder (BM + Chien + Forney), reedsolo conventions with fcr = 0 ---

    private fun calcSyndromes(msg: IntArray, nsym: Int): IntArray {
        // Index 0 is a pad (reedsolo convention); synd[i+1] = eval at alpha^i.
        val synd = IntArray(nsym + 1)
        for (i in 0 until nsym) synd[i + 1] = polyEval(msg, gfPow(2, i))
        return synd
    }

    private fun findErrorLocator(synd: IntArray, nsym: Int): IntArray? {
        var errLoc = intArrayOf(1)
        var oldLoc = intArrayOf(1)
        val syndShift = synd.size - nsym
        for (i in 0 until nsym) {
            val k = i + syndShift
            var delta = synd[k]
            for (j in 1 until errLoc.size) {
                delta = delta xor gfMul(errLoc[errLoc.size - 1 - j], synd[k - j])
            }
            oldLoc = oldLoc.copyOf(oldLoc.size + 1) // append 0
            if (delta != 0) {
                if (oldLoc.size > errLoc.size) {
                    val newLoc = polyScale(oldLoc, delta)
                    oldLoc = polyScale(errLoc, gfInverse(delta))
                    errLoc = newLoc
                }
                errLoc = polyAdd(errLoc, polyScale(oldLoc, delta))
            }
        }
        var lead = 0
        while (lead < errLoc.size - 1 && errLoc[lead] == 0) lead++
        errLoc = errLoc.copyOfRange(lead, errLoc.size)
        val errs = errLoc.size - 1
        if (errs * 2 > nsym) return null
        return errLoc
    }

    /** err positions (indices into msg); errLocReversed = locator lowest-degree first. */
    private fun findErrors(errLocReversed: IntArray, nmess: Int): IntArray? {
        val errs = errLocReversed.size - 1
        val pos = ArrayList<Int>()
        for (i in 0 until nmess) {
            if (polyEval(errLocReversed, gfPow(2, i)) == 0) pos.add(nmess - 1 - i)
        }
        if (pos.size != errs) return null
        return pos.toIntArray()
    }

    private fun correctErrata(msg: IntArray, synd: IntArray, errPos: IntArray): IntArray {
        val nmess = msg.size
        val coefPos = IntArray(errPos.size) { nmess - 1 - errPos[it] }
        // Errata locator from known positions: prod (1 + x * alpha^i).
        var errataLoc = intArrayOf(1)
        for (i in coefPos) {
            errataLoc = polyMul(errataLoc, polyAdd(intArrayOf(1), intArrayOf(gfPow(2, i), 0)))
        }
        // Error evaluator: (synd_reversed * errata_loc) mod x^(len(errata_loc)).
        val syndRev = IntArray(synd.size) { synd[synd.size - 1 - it] }
        val product = polyMul(syndRev, errataLoc)
        val take = errataLoc.size // reedsolo: remainder[len - (nsym+1) ...] with nsym = len(errataLoc)-1
        val errEval = product.copyOfRange(product.size - take, product.size)

        // Forney.
        val x = IntArray(coefPos.size) { gfPow(2, -(255 - coefPos[it])) }
        val e = IntArray(nmess)
        for (i in x.indices) {
            val xi = x[i]
            val xiInv = gfInverse(xi)
            var errLocPrime = 1
            for (j in x.indices) {
                if (j != i) errLocPrime = gfMul(errLocPrime, 1 xor gfMul(xiInv, x[j]))
            }
            if (errLocPrime == 0) return msg // degenerate; caller re-checks syndromes
            // reedsolo reverses the evaluator at extraction AND at evaluation —
            // the reversals cancel, so the plain remainder order is evaluated.
            var y = polyEval(errEval, xiInv)
            y = gfMul(gfPow(xi, 1), y) // fcr = 0 -> Xi^(1-fcr) = Xi
            e[errPos[i]] = gfDiv(y, errLocPrime)
        }
        return IntArray(nmess) { msg[it] xor e[it] }
    }

    /** Decode one systematic block (data + parity); returns corrected data codewords. */
    fun rsDecodeBlock(block: ByteArray, nsym: Int, blockIndex: Int): ByteArray {
        val msg = IntArray(block.size) { block[it].toInt() and 0xFF }
        var synd = calcSyndromes(msg, nsym)
        if (synd.max() == 0) {
            return ByteArray(block.size - nsym) { block[it] }
        }
        val errLoc = findErrorLocator(synd, nsym) ?: throw RsBlockException(blockIndex)
        val errLocRev = IntArray(errLoc.size) { errLoc[errLoc.size - 1 - it] }
        val errPos = findErrors(errLocRev, msg.size) ?: throw RsBlockException(blockIndex)
        val corrected = correctErrata(msg, synd, errPos)
        synd = calcSyndromes(corrected, nsym)
        if (synd.max() != 0) throw RsBlockException(blockIndex)
        return ByteArray(block.size - nsym) { corrected[it].toByte() }
    }

    // --- Block structure, fill, interleaving (SPEC 5.5-5.6) ---

    fun grossPayload(version: Int, ecc: Ecc): Int =
        CODEWORDS[version]!! - TOTAL_PARITY[version]!![ecc]!!

    fun netPayload(version: Int, ecc: Ecc): Int = grossPayload(version, ecc) - 8

    /** [(dataLen, parityLen), ...] — evenly split, smaller blocks first. */
    fun blockStructure(version: Int, ecc: Ecc): List<Pair<Int, Int>> {
        val c = CODEWORDS[version]!!
        val p = TOTAL_PARITY[version]!![ecc]!!
        val n = (c + 254) / 255
        val dTotal = c - p
        val dBase = dTotal / n
        val dRem = dTotal % n
        val pBase = p / n
        val pRem = p % n
        return (0 until n).map { b ->
            Pair(if (b < n - dRem) dBase else dBase + 1,
                 if (b < n - pRem) pBase else pBase + 1)
        }
    }

    fun fillPayload(payload: ByteArray, version: Int, ecc: Ecc): ByteArray {
        val capacity = grossPayload(version, ecc)
        require(payload.size <= capacity) {
            "payload ${payload.size} bytes exceeds V$version@$ecc gross capacity $capacity"
        }
        return ByteArray(capacity) { i ->
            if (i < payload.size) payload[i] else FILL_BYTES[(i - payload.size) % 2].toByte()
        }
    }

    /** Split into blocks, compute parity, interleave. */
    fun encodeCodewords(filled: ByteArray, version: Int, ecc: Ecc): ByteArray {
        val structure = blockStructure(version, ecc)
        val datas = ArrayList<ByteArray>()
        val parities = ArrayList<ByteArray>()
        var pos = 0
        for ((dLen, pLen) in structure) {
            val data = filled.copyOfRange(pos, pos + dLen)
            pos += dLen
            datas.add(data)
            parities.add(rsParity(data, pLen))
        }
        val out = ArrayList<Byte>(CODEWORDS[version]!!)
        val maxD = datas.maxOf { it.size }
        for (i in 0 until maxD) for (d in datas) if (i < d.size) out.add(d[i])
        val maxP = parities.maxOf { it.size }
        for (i in 0 until maxP) for (p in parities) if (i < p.size) out.add(p[i])
        return out.toByteArray()
    }

    /** De-interleave and RS-decode every block -> the filled payload. */
    fun decodeCodewords(stream: ByteArray, version: Int, ecc: Ecc): ByteArray {
        val structure = blockStructure(version, ecc)
        require(stream.size == CODEWORDS[version]!!)
        val dataParts = Array(structure.size) { ArrayList<Byte>() }
        val parityParts = Array(structure.size) { ArrayList<Byte>() }
        var idx = 0
        val maxD = structure.maxOf { it.first }
        for (i in 0 until maxD) for (b in structure.indices) {
            if (i < structure[b].first) dataParts[b].add(stream[idx++])
        }
        val maxP = structure.maxOf { it.second }
        for (i in 0 until maxP) for (b in structure.indices) {
            if (i < structure[b].second) parityParts[b].add(stream[idx++])
        }
        val out = ArrayList<Byte>()
        for (b in structure.indices) {
            val block = (dataParts[b] + parityParts[b]).toByteArray()
            out.addAll(rsDecodeBlock(block, structure[b].second, b).toList())
        }
        return out.toByteArray()
    }
}
