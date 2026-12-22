package dev.ccu.phone.core

import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction

class JsonError(message: String) : Exception(message)

/**
 * A strict JSON reader: duplicate keys, trailing text, lone surrogates and broken
 * UTF-8 are errors. Platform parsers accept those, and then what the owner reads
 * could differ from what the computer reads.
 *
 * Objects become Map, arrays List, integers Long, other numbers Double.
 */
object Json {
    private const val MAX_DEPTH = 32

    fun parse(bytes: ByteArray): Any? = parse(
        try {
            Charsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes)).toString()
        } catch (_: CharacterCodingException) {
            throw JsonError("not UTF-8")
        })

    fun parse(text: String): Any? = Reader(text).document()

    fun write(value: Any?): String = StringBuilder().also { put(it, value) }.toString()

    private class Reader(private val s: String) {
        private var i = 0

        fun document(): Any? {
            val v = value(0)
            space()
            if (i != s.length) fail("text after the end")
            return v
        }

        private fun fail(why: String): Nothing = throw JsonError("$why at $i")

        private fun space() {
            while (i < s.length && s[i] in " \t\r\n") i++
        }

        private fun take(c: Char): Boolean = (i < s.length && s[i] == c).also { if (it) i++ }

        private fun value(depth: Int): Any? {
            if (depth > MAX_DEPTH) fail("nested too deep")
            space()
            if (i >= s.length) fail("unexpected end")
            return when (s[i]) {
                '{' -> obj(depth)
                '[' -> array(depth)
                '"' -> string()
                't' -> word("true", true)
                'f' -> word("false", false)
                'n' -> word("null", null)
                else -> number()
            }
        }

        private fun word(w: String, v: Any?): Any? {
            if (!s.startsWith(w, i)) fail("unexpected text")
            i += w.length
            return v
        }

        private fun obj(depth: Int): Map<String, Any?> {
            val out = LinkedHashMap<String, Any?>()
            i++
            space()
            if (take('}')) return out
            while (true) {
                space()
                if (i >= s.length || s[i] != '"') fail("expected a name")
                val key = string()
                if (key in out) fail("\"$key\" appears twice")
                space()
                if (!take(':')) fail("expected :")
                out[key] = value(depth + 1)
                space()
                if (take('}')) return out
                if (!take(',')) fail("expected ,")
            }
        }

        private fun array(depth: Int): List<Any?> {
            val out = ArrayList<Any?>()
            i++
            space()
            if (take(']')) return out
            while (true) {
                out += value(depth + 1)
                space()
                if (take(']')) return out
                if (!take(',')) fail("expected ,")
            }
        }

        private fun string(): String {
            i++
            val out = StringBuilder()
            while (true) {
                if (i >= s.length) fail("unfinished text")
                val c = s[i++]
                when {
                    c == '"' -> break
                    c < ' ' -> fail("raw control character")
                    c != '\\' -> out.append(c)
                    else -> out.append(escape())
                }
            }
            for (k in out.indices) {
                val c = out[k]
                val paired = when {
                    c.isHighSurrogate() -> k + 1 < out.length && out[k + 1].isLowSurrogate()
                    c.isLowSurrogate() -> k > 0 && out[k - 1].isHighSurrogate()
                    else -> true
                }
                if (!paired) fail("half a character")
            }
            return out.toString()
        }

        private fun escape(): Char {
            if (i >= s.length) fail("unfinished text")
            return when (val e = s[i++]) {
                '"', '\\', '/' -> e
                'b' -> '\b'
                'f' -> '\u000C'
                'n' -> '\n'
                'r' -> '\r'
                't' -> '\t'
                'u' -> {
                    val hex = s.substring(i, minOf(i + 4, s.length))
                    if (hex.length != 4 || hex.any { it !in "0123456789abcdefABCDEF" }) fail("bad escape")
                    i += 4
                    hex.toInt(16).toChar()
                }
                else -> fail("bad escape")
            }
        }

        private fun number(): Any {
            val m = NUMBER.find(s.substring(i, minOf(i + 64, s.length))) ?: fail("unexpected text")
            i += m.value.length
            if (m.groups[1] == null) m.value.toLongOrNull()?.let { return it }
            return m.value.toDouble().takeIf { it.isFinite() } ?: fail("number too big")
        }
    }

    // Group 1 is present when there is a fraction or an exponent.
    private val NUMBER = Regex("^-?(?:0|[1-9][0-9]*)((?:\\.[0-9]+)?(?:[eE][+-]?[0-9]+)|\\.[0-9]+)?")

    private fun put(out: StringBuilder, v: Any?) {
        when (v) {
            null, is Boolean, is Int, is Long -> out.append(v)
            is Double -> out.append(v.also { require(it.isFinite()) })
            is String -> text(out, v)
            is Map<*, *> -> {
                out.append('{')
                v.entries.forEachIndexed { n, (k, x) ->
                    if (n > 0) out.append(',')
                    text(out, k as String)
                    out.append(':')
                    put(out, x)
                }
                out.append('}')
            }
            is List<*> -> {
                out.append('[')
                v.forEachIndexed { n, x ->
                    if (n > 0) out.append(',')
                    put(out, x)
                }
                out.append(']')
            }
            else -> throw IllegalArgumentException("can't write ${v.javaClass}")
        }
    }

    private fun text(out: StringBuilder, s: String) {
        out.append('"')
        for (c in s) when {
            c == '"' || c == '\\' -> out.append('\\').append(c)
            c < ' ' || c in '\u2028'..'\u2029' || c == '\u007f' -> out.append("\\u%04x".format(c.code))
            else -> out.append(c)
        }
        out.append('"')
    }
}
