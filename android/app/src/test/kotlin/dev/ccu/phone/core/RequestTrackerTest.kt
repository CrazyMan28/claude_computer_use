package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Test

class RequestTrackerTest {
    private fun w(id: String) = Waiting(id, "Grok bot wants to click", 1.0)

    @Test fun `each request is announced once and withdrawn once`() {
        val t = RequestTracker()
        assertEquals(RequestTracker.Diff(listOf(w("a")), emptyList()), t.update(listOf(w("a"))))
        assertEquals(RequestTracker.Diff(listOf(w("b")), emptyList()), t.update(listOf(w("a"), w("b"))))
        assertEquals(RequestTracker.Diff(emptyList(), listOf("a")), t.update(listOf(w("b"))))
        assertEquals(RequestTracker.Diff(emptyList(), listOf("b")), t.update(emptyList()))
    }
}
