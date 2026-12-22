package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ReconnectTest {
    private val r = Reconnect { 0.5 } // the middle: no jitter

    @Test fun `waits longer each time, up to a minute`() =
        assertEquals(listOf(1, 2, 4, 8, 16, 32, 60, 60).map { it * 1000L }, List(8) { r.failed(0) })

    @Test fun `a connection that lasted starts over, a flapping one does not`() {
        repeat(5) { r.failed(0) }
        assertEquals(32_000, r.failed(5_000))
        assertEquals(1_000, r.failed(60_000))
    }

    @Test fun `a new network starts over`() {
        repeat(5) { r.failed(0) }
        r.networkChanged()
        assertEquals(1_000, r.failed(0))
    }

    @Test fun `spreads out by a fifth and never overflows`() {
        assertEquals(800, Reconnect { 0.0 }.failed(0))
        assertEquals(1_200, Reconnect { 1.0 }.failed(0))
        val low = Reconnect { 1.0 }
        repeat(10_000) { assertTrue(low.failed(0) in 1..72_000) }
    }
}
