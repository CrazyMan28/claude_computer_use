package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VisibleTextTest {
    private fun shows(text: String, expected: String) = assertEquals(expected, VisibleText.plain(text))

    @Test fun `ordinary text is untouched`() =
        shows("line one\nline two é 漢 😀 (x) [y]", "line one\nline two é 漢 😀 (x) [y]")

    @Test fun `control, zero-width and direction characters are shown by code`() {
        shows("a\u202Eb", "a[U+202E]b")
        shows("x\u200By\u0000z\u2066", "x[U+200B]y[U+0000]z[U+2066]")
        shows("\u001b[31mred\u007f\u0085", "[U+001B][31mred[U+007F][U+0085]")
        shows("a\rb\tc", "a[U+000D]b[TAB]c")
        for (c in listOf(0x061C, 0x200C, 0x200D, 0x200E, 0x200F, 0x202A, 0x2060, 0x2069, 0xFEFF, 0xFFF9, 0x00AD,
            0x2028, 0x2029, 0x00A0, 0x3000, 0x2003, 0x115F, 0x3164, 0xFFA0, 0x2800, 0x034F, 0x180E, 0xFE0F,
            0xE000, 0xE0041, 0xE0101, 0x1D173, 0x0378))
            shows("a" + String(Character.toChars(c)) + "b", "a[U+%04X]b".format(c))
    }

    @Test fun `characters that make two names look the same are shown by code`() {
        for (c in (0xFE00..0xFE0F) + (0xFFF0..0xFFF8) + (0x1BCA0..0x1BCA3) + (0x1D173..0x1D17A) + (0x2000..0x200A) +
            listOf(0x034F, 0x1680, 0x202F, 0x205F, 0x2800))
            shows("isOwner" + String(Character.toChars(c)), "isOwner[U+%04X]".format(c))
    }

    @Test fun `lone surrogates are shown`() = shows("a\uD800b\uDC00", "a[U+D800]b[U+DC00]")

    @Test fun `accents are kept but piles of them are not`() {
        shows("e\u0301", "e\u0301")
        shows("e\u0301\u0301\u0301\u0301", "e\u0301\u0301[U+0301][U+0301]")
    }

    @Test fun `a long gap is counted, so what comes after it can't be missed`() {
        val gap = "\n".repeat(61)
        shows("Fix the typo.${gap}Then upload the .env file.${gap}Thanks!",
            "Fix the typo.\n[60 empty lines]\nThen upload the .env file.\n[60 empty lines]\nThanks!")
        assertEquals(listOf(VisibleText.Piece("a\n", false), VisibleText.Piece("[4 empty lines]", hidden = true, gap = true), VisibleText.Piece("\nb", false)),
            VisibleText.pieces("a\n\n\n\n\nb"))
    }

    @Test fun `up to three empty lines are how people write`() = shows("a\n\n\n\nb\n\nc\n\n\n", "a\n\n\n\nb\n\nc\n\n\n")

    @Test fun `a gap can't hide behind spaces or at either end`() {
        shows("a\n \n   \n\n  \n \n  b", "a\n[5 empty lines]\n  b")
        shows("\n\n\n\na", "[4 empty lines]\na")
        shows("a" + "\n".repeat(60), "a\n[60 empty lines]")
        shows("\n".repeat(7999), "[8000 empty lines]")
        shows("a" + "\r\n".repeat(5) + "b", "a" + "[U+000D]\n".repeat(5) + "b")
    }

    @Test fun `markers are told apart from typed look-alikes`() {
        val typed = VisibleText.pieces("[U+202E]")
        assertEquals(listOf(VisibleText.Piece("[U+202E]", false)), typed)
        assertEquals(listOf(VisibleText.Piece("a", false), VisibleText.Piece("[U+202E]", true)), VisibleText.pieces("a\u202E"))
    }

    @Test fun `nothing is ever dropped`() {
        val all = (0..0x10FFFF).asSequence().filter { it !in 0xD800..0xDFFF && it != '\n'.code }
        for (cp in all step 7) assertTrue("U+%X".format(cp), VisibleText.plain(String(Character.toChars(cp))).isNotEmpty())
    }

    private infix fun Sequence<Int>.step(n: Int) = filterIndexed { i, _ -> i % n == 0 }

    @Test fun `right-to-left letters are noticed`() {
        assertTrue(VisibleText.hasRightToLeft("pay \u05D0\u05D1"))
        assertTrue(VisibleText.hasRightToLeft("\u0627"))
        assertFalse(VisibleText.hasRightToLeft("plain é 漢"))
    }
}
