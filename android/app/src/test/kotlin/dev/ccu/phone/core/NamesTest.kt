package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Test

class NamesTest {
    @Test fun `a sign-in from the public page says where it came from`() =
        assertEquals("Someone on the internet", Names.actor("internet"))

    @Test fun `a sign-in never sounds like Grok itself is asking`() =
        assertEquals("Someone on the internet wants to sign in as Grok", Names.request("internet", Kind.GROK_SIGN_IN))

    @Test fun `unknown names stay visible and short`() =
        assertEquals(40, Names.actor("x".repeat(200)).length)
}
