package dev.ccu.phone.core

/** Shows characters that would otherwise hide, reorder or imitate text. Drops nothing. */
object VisibleText {
    /** [hidden] marks text this app added in place of a character that can't be seen. */
    data class Piece(val text: String, val hidden: Boolean)

    // Letters and marks that draw nothing or just a gap.
    private val BLANK = setOf(0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0, 0x1D159)
    private const val MAX_MARKS = 2

    fun pieces(text: String): List<Piece> {
        val out = ArrayList<Piece>()
        val run = StringBuilder()
        var marks = 0
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            i += Character.charCount(cp)
            val type = Character.getType(cp)
            val mark = type == Character.NON_SPACING_MARK.toInt() || type == Character.ENCLOSING_MARK.toInt()
            marks = if (mark) marks + 1 else 0
            if (isPlain(cp, type) && marks <= MAX_MARKS) {
                run.appendCodePoint(cp)
            } else {
                if (run.isNotEmpty()) out += Piece(run.toString(), false)
                run.clear()
                out += Piece(if (cp == '\t'.code) "[TAB]" else "[U+%04X]".format(cp), true)
            }
        }
        if (run.isNotEmpty()) out += Piece(run.toString(), false)
        return out
    }

    fun plain(text: String): String = pieces(text).joinToString("") { it.text }

    /** Right-to-left letters are legitimate, but they reorder the text around them. */
    fun hasRightToLeft(text: String): Boolean = text.codePoints().anyMatch {
        when (Character.getDirectionality(it)) {
            Character.DIRECTIONALITY_RIGHT_TO_LEFT, Character.DIRECTIONALITY_RIGHT_TO_LEFT_ARABIC,
            Character.DIRECTIONALITY_ARABIC_NUMBER -> true
            else -> false
        }
    }

    private fun isPlain(cp: Int, type: Int): Boolean = when {
        cp == ' '.code || cp == '\n'.code -> true
        cp in BLANK || cp in 0xFE00..0xFE0F || cp in 0xE0100..0xE01EF || cp in 0x180B..0x180F -> false
        else -> when (type.toByte()) {
            Character.CONTROL, Character.FORMAT, Character.SURROGATE, Character.PRIVATE_USE, Character.UNASSIGNED,
            Character.SPACE_SEPARATOR, Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR -> false
            else -> true
        }
    }
}
