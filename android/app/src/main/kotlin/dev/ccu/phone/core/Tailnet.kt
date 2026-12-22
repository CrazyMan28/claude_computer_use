package dev.ccu.phone.core

/** Tailscale's own address ranges. Only plain addresses count: names are never looked up. */
object Tailnet {
    fun isTailscale(host: String): Boolean {
        v4(host)?.let { return it[0] == 100 && it[1] in 64..127 }
        v6(host)?.let { return it[0] == 0xfd7a && it[1] == 0x115c && it[2] == 0xa1e0 }
        return false
    }

    private fun v4(s: String): List<Int>? {
        val parts = s.split('.')
        if (parts.size != 4) return null
        return parts.map { p ->
            if (p.length !in 1..3 || p.any { it !in '0'..'9' } || (p.length > 1 && p[0] == '0')) return null
            p.toInt().takeIf { it <= 255 } ?: return null
        }
    }

    private fun v6(s: String): List<Int>? {
        val halves = s.split("::")
        if (halves.size > 2) return null
        val groups = halves.map { half ->
            if (half.isEmpty()) emptyList() else half.split(':').map { g ->
                if (g.length !in 1..4 || g.any { it !in "0123456789abcdefABCDEF" }) return null
                g.toInt(16)
            }
        }
        val n = groups.sumOf { it.size }
        return when {
            halves.size == 1 -> groups[0].takeIf { n == 8 }
            n > 7 -> null
            else -> groups[0] + List(8 - n) { 0 } + groups[1]
        }
    }
}
