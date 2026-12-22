package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class JsonTest {
    private fun bad(text: String) {
        assertThrows("accepted: $text", JsonError::class.java) { Json.parse(text) }
    }

    @Test fun `reads ordinary values`() {
        assertEquals(mapOf("a" to 1L, "b" to listOf(true, null, "x"), "c" to 1.5, "d" to emptyMap<String, Any>()),
            Json.parse(""" {"a":1, "b":[true,null,"x"], "c":1.5e0, "d":{}} """))
        assertEquals("é\n\"😀", Json.parse(""""\u00e9\n\"\ud83d\ude00""""))
        assertEquals(1790000000.25, Json.parse("1790000000.25"))
    }

    @Test fun `rejects duplicate keys at any depth, however they are written`() {
        bad("""{"a":1,"a":2}""")
        bad("""{"x":{"a":1,"\u0061":2}}""")
    }

    @Test fun `rejects anything that is not exact JSON`() {
        listOf("", "{", "[1,]", "{\"a\":1,}", "{a:1}", "'a'", "01", "+1", ".5", "1.", "NaN", "Infinity", "-", "1 2",
            "tru", "\"\u0001\"", "\"a\nb\"", "\"\\x\"", "\"\\u12\"", "\"", "/*c*/1", "\uFEFF1", "{\"a\" 1}", "1e999").forEach(::bad)
    }

    @Test fun `rejects lone surrogates and broken UTF-8`() {
        bad(""""\ud800"""")
        bad(""""\udc00x"""")
        for (b in listOf(byteArrayOf(34, 0xC3.toByte(), 34), byteArrayOf(34, 0xC0.toByte(), 0xAF.toByte(), 34)))
            assertThrows(JsonError::class.java) { Json.parse(b) }
    }

    @Test fun `rejects absurd nesting instead of crashing`() = bad("[".repeat(50_000))

    @Test fun `writes what it can read back`() {
        val v = mapOf("a" to "q\"\\\n\u0000\u2028é😀", "n" to 5L, "d" to 1.5, "l" to listOf(null, false))
        assertEquals(v, Json.parse(Json.write(v)))
        assertEquals("{\"a\":1}", Json.write(mapOf("a" to 1)))
    }
}
