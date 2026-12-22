package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingLinkTest {
    private val pin = "ab".repeat(32)
    private val code = "abcDEF_-0123456789abcDEF_-012345"

    private fun link(h: String = "100.101.2.3", p: String = "8834", f: String = pin, c: String = code, i: String = "pc_a-B_9") =
        "ccu://pair?h=$h&p=$p&f=$f&c=$c&i=$i"

    private fun bad(text: String) {
        assertThrows("accepted: $text", BadLink::class.java) { PairingLink.parse(text) }
    }

    @Test fun `reads a good link in any field order`() {
        val want = PairingLink("100.101.2.3", 8834, pin, code, "pc_a-B_9")
        assertEquals(want, PairingLink.parse(link()))
        assertEquals(want, PairingLink.parse("  ${link()}\n"))
        assertEquals(want, PairingLink.parse("ccu://pair?i=pc_a-B_9&c=$code&f=$pin&p=8834&h=100.101.2.3"))
        assertEquals(pin, PairingLink.parse(link(f = pin.uppercase())).pin)
        assertEquals("fd7a:115c:a1e0::5", PairingLink.parse(link(h = "fd7a%3A115c%3Aa1e0%3A%3A5")).host)
    }

    @Test fun `refuses other addresses`() {
        for (h in listOf("127.0.0.1", "192.168.1.5", "8.8.8.8", "100.63.255.255", "100.128.0.0", "evil.ts.net", "",
            "100.64.0.1.evil.com", "100.64.0.1%40evil.com", "0100.64.0.1", "100.64.1", "1684301058", "100.64.0.256", "::1", "fe80::1"))
            bad(link(h = h))
    }

    @Test fun `refuses anything out of shape`() {
        for (p in listOf("0", "65536", "-1", "08834", "x", "", "8834.0", "٨٨٣٤")) bad(link(p = p))
        for (f in listOf("", pin.dropLast(1), pin + "a", "zz".repeat(32))) bad(link(f = f))
        for (c in listOf("", "short", "a b".repeat(10), "a".repeat(200), "a%0Ab".repeat(8))) bad(link(c = c))
        for (i in listOf("", "x".repeat(65), "pc x", "pc%0Ax")) bad(link(i = i))
        bad(link() + "&h=100.64.0.1")
        bad(link() + "&x=1")
        bad(link() + "#frag")
        bad(link().replace("&i=pc_a-B_9", ""))
        bad(link().replace("ccu:", "https:"))
        bad(link().replace("//pair", "//pair:1"))
        bad(link().replace("//pair", "//u@pair"))
        bad(link().replace("pair?", "pair/x?"))
        bad(link().replace("%", "%ZZ").replace("h=100", "h=%Z100"))
        bad("")
        bad("a".repeat(5000))
    }

    @Test fun `knows Tailscale ranges exactly`() {
        for (h in listOf("100.64.0.0", "100.127.255.255", "fd7a:115c:a1e0::", "fd7a:115c:a1e0:ffff:1:2:3:4", "FD7A:115C:A1E0::1"))
            assertTrue(h, Tailnet.isTailscale(h))
        for (h in listOf("100.63.255.255", "100.128.0.0", "fd7a:115c:a1e1::1", "fd7a:115c::a1e0", "fd7a:115c:a1e0::1%eth0", "[fd7a:115c:a1e0::1]",
            "::ffff:100.64.0.1", "fd7a:115c:a1e0::1::2", "fd7a:115c:a1e0:1:2:3:4:5:6", "fd7a:115c:a1e0", "fd7a:115c:a1e0:::1", "localhost"))
            assertFalse(h, Tailnet.isTailscale(h))
    }
}
