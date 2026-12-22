package dev.ccu.phone.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test

class ComputersTest {
    private fun pc(key: String, id: String = "pc_$key", host: String = "100.64.0.1") =
        Computer(key, "Desk $key", host, 8834, "ab".repeat(32), id, "dev_$key")

    @Test fun `a new computer becomes the active one, and pairing again replaces it`() {
        val two = Computers().add(pc("a")).add(pc("b"))
        assertEquals("b", two.active?.key)
        val again = two.add(pc("c", id = "pc_a"))
        assertEquals(listOf("b", "c"), again.list.map { it.key })
        assertEquals("c", again.active?.key)
    }

    @Test fun `switching and removing keep one active`() {
        val two = Computers().add(pc("a")).add(pc("b"))
        assertEquals("a", two.activate("a").active?.key)
        assertEquals("b", two.activate("nope").active?.key)
        assertEquals("a", two.remove("b").active?.key)
        assertNull(two.remove("b").remove("a").active)
    }

    @Test fun `survives being saved, and refuses a file that points elsewhere`() {
        val two = Computers().add(pc("a")).add(pc("b")).copy(pings = false)
        assertEquals(two, Computers.fromJson(two.toJson()))
        for (bad in listOf("", "[]", "{}", two.toJson().replace("100.64.0.1", "8.8.8.8"), two.toJson().replace("ab".repeat(32), "ab")))
            assertThrows(bad, IllegalArgumentException::class.java) { Computers.fromJson(bad) }
    }
}
