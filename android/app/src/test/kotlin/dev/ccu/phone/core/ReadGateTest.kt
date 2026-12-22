package dev.ccu.phone.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ReadGateTest {
    @Test fun `opens only at the end and then stays open`() {
        val g = ReadGate()
        assertFalse(g.update(0, 500, 300))
        assertFalse(g.update(480, 500, 300))
        assertTrue(g.update(500, 500, 300))
        assertTrue(g.update(0, 500, 300))
    }

    @Test fun `a short message is read at once, but not before it is laid out`() {
        val g = ReadGate()
        assertFalse(g.update(0, Int.MAX_VALUE, 0))
        assertFalse(g.update(0, 0, 0))
        assertTrue(g.update(0, 0, 300))
    }
}
