package dev.ccu.phone.core

/** The message is safe to show. */
class BadLink(message: String) : Exception(message)

/** `ccu://pair?h=<ip>&p=<port>&f=<certificate SHA-256>&c=<code>&i=<computer id>`, read strictly. */
data class PairingLink(val host: String, val port: Int, val pin: String, val code: String, val computer: String) {
    companion object {
        private const val START = "ccu://pair?"
        private val KEYS = setOf("h", "p", "f", "c", "i")

        fun parse(text: String): PairingLink {
            val link = text.trim()
            if (!link.startsWith(START) || link.length > 1000) throw BadLink("That isn't a ccu pairing code.")
            val fields = HashMap<String, String>()
            for (part in link.removePrefix(START).split('&')) {
                val key = part.substringBefore('=', "")
                if (key !in KEYS || fields.put(key, decode(part.substringAfter('='))) != null) damaged()
            }
            fun field(k: String, shape: Regex) = fields[k]?.takeIf(shape::matches) ?: damaged()

            val host = field("h", Regex("[0-9a-fA-F:.]{2,45}"))
            if (!Tailnet.isTailscale(host)) {
                throw BadLink("That code doesn't lead to a Tailscale address, so it can't be used.")
            }
            val port = field("p", Regex("[1-9][0-9]{0,4}")).toInt().takeIf { it <= 65535 } ?: damaged()
            return PairingLink(host, port, field("f", Regex("[0-9a-fA-F]{64}")).lowercase(),
                field("c", Regex("[A-Za-z0-9_-]{16,128}")), field("i", Regex("[A-Za-z0-9_-]{1,64}")))
        }

        private fun damaged(): Nothing = throw BadLink("That pairing code is damaged. Make a new one on the computer.")

        /** Only printable ASCII can come out; everything the link carries is ASCII. */
        private fun decode(s: String): String {
            val out = StringBuilder()
            var i = 0
            while (i < s.length) {
                if (s[i] != '%') {
                    out.append(s[i++])
                    continue
                }
                val hex = s.substring(i + 1, minOf(i + 3, s.length))
                if (hex.length != 2 || hex.any { it !in "0123456789abcdefABCDEF" }) damaged()
                val c = hex.toInt(16)
                if (c !in 0x21..0x7E) damaged()
                out.append(c.toChar())
                i += 3
            }
            return out.toString()
        }
    }
}
