package dev.ccu.phone.core

/** How long to wait before connecting again: doubling to a minute, give or take a fifth. */
class Reconnect(private val random: () -> Double = Math::random) {
    private var step = 0

    /** [connectedMs] is how long the last connection lasted; 0 if it never opened. */
    fun failed(connectedMs: Long): Long {
        if (connectedMs >= STABLE_MS) step = 0
        val base = minOf(1000L shl step, MAX_MS)
        if (base < MAX_MS) step++
        return (base * (0.8 + 0.4 * random())).toLong()
    }

    fun networkChanged() {
        step = 0
    }

    private companion object {
        const val STABLE_MS = 60_000L
        const val MAX_MS = 60_000L
    }
}
