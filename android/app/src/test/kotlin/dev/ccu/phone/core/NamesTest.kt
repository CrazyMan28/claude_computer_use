package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class NamesTest {
    private fun request(kind: String, actor: String, target: String, limits: Map<String, Any?> = emptyMap(), message: String = "x") =
        ApprovalRequest("pc_x", "req_1", "n0", "ab12", Kind.of(kind)!!, actor, target, "", message, limits, 1000.0, 1600.0)

    private fun title(kind: String, actor: String, target: String, labels: Map<String, String> = emptyMap(), exact: Boolean = false) =
        Names.title(request(kind, actor, target, mapOf("labels" to labels)), exact)

    @Test fun `every request is called what it is called in the list`() {
        assertTrue(SharedTitles.rows.size > 20)
        assertEquals("a row for every kind", Kind.entries.toSet(), SharedTitles.rows.map { it.request.kind }.toSet())
        for (row in SharedTitles.rows) {
            assertEquals(row.title, Names.title(row.request))
            assertEquals(row.exact, Names.title(row.request, exact = true))
        }
    }

    @Test fun `what a window's own tools do is said like in the list`() {
        val block = SharedTitles.file("ui/js/view.js").substringAfter("const WINDOW_DOES = {").substringBefore("\n};")
        val theirs = Regex("""(\w+): '([^']*)'""").findAll(block).associate { it.groupValues[1] to it.groupValues[2] }
        assertTrue("found only $theirs", theirs.size > 12)
        assertEquals(theirs, Names.WINDOW_DOES)
    }

    /** Where the owner approves, the plain words never hide which tool it is. */
    @Test fun `the exact title of a window's tool has its real name`() {
        assertEquals("Your Codex window wants to change files [apply_patch]", title("window_tool", "codex", "apply_patch", exact = true))
        for (odd in listOf("bash", "Bash ", "constructor", "Ba\u200Bsh")) assertTrue(odd, title("window_tool", "codex", odd).startsWith("Your Codex window wants to use "))
    }

    @Test fun `the tools have the same names as in the list`() {
        val block = SharedTitles.file("ui/js/view.js").substringAfter("const TOOLS = {").substringBefore("\n};")
        val theirs = Regex("""(\w+): (?:'([^']*)'|"([^"]*)")""").findAll(block).associate { it.groupValues[1] to it.groupValues[2] + it.groupValues[3] }
        assertTrue("found only $theirs", theirs.size > 20)
        assertEquals(theirs, Names.TOOLS)
    }

    @Test fun `a label is the owner's words, but never hides the real name or breaks the line`() {
        fun exact(label: String) = title("agent_start", "grok", "codex-1", mapOf("codex-1" to label), exact = true).removePrefix("Grok bot wants to message ")
        assertEquals("a[U+202E]b [codex-1]", exact("a\u202Eb"))
        assertEquals("a b [codex-1]", exact("a\nb"))
        assertEquals("Codex (codex-2) [codex-1]", exact("Codex [codex-2]")) // it can't bring a real name of its own
        assertEquals("the agent codex-1", exact(" "))
        assertEquals("x".repeat(60) + "… [codex-1]", exact("x".repeat(61)))
        assertEquals("another Grok bot [codex-1]", exact("Grok bot"))
    }

    @Test fun `whoever asks to start an agent never gets its name from a label`() =
        assertEquals("Codex wants to message Work", title("agent_start", "codex", "codex-1", mapOf("codex" to "Grok bot", "codex-1" to "Work")))

    /** An older ccu sends no labels. */
    @Test fun `without a label the title has the exact name`() {
        assertEquals("Grok bot wants to message the agent codex-1", title("agent_start", "grok", "codex-1"))
        assertEquals("The agent codex-1 wants to do something that needs your OK", title("agent_ask", "codex-1", "music-app"))
        assertEquals("The agent claude wants to message the agent codex-1", title("agent_message", "claude", "codex-1"))
        assertEquals("The agent claude wants to message another run of claude", title("agent_message", "claude", "claude"))
    }

    /** In these messages only names with an @ are windows or Grok. An agent may be called anything. */
    @Test fun `an agent can't pass for Grok, a window or the desktop app by its name`() {
        for (name in listOf("grok", "claude-code", "desktop", "cli", "internet", "dev_x"))
            assertEquals("The agent $name wants to message the agent codex-1", title("agent_message", name, "codex-1"))
        assertEquals("Something called @new wants to message the agent codex-1", title("agent_message", "@new", "codex-1"))
        assertEquals("The agent a[U+202E]b wants to message the agent codex-1", title("agent_message", "a\u202Eb", "codex-1"))
        assertEquals("Grok bot [grok] wants to message your Codex window", title("agent_message", "grok", "@codex", mapOf("grok" to "Grok bot"), exact = true))
    }

    @Test fun `odd names in any title stay visible, in one line and short`() {
        assertEquals("a[U+202E]b wants to use the tool c d", title("tool", "a\u202Eb", "c\nd"))
        assertEquals("Add another phone, a[U+200B]b", title("pair_phone", "desktop", "a\u200Bb"))
        assertEquals("Add another phone", title("pair_phone", "desktop", ""))
        assertEquals("Turn on a hook in x", title("hook_on", "desktop", "x/new"))
        assertEquals(61, Names.actor("x".repeat(200)).length)
    }

    @Test fun `a change is called by its one sentence, or by how many there are`() {
        fun change(count: Any?, message: String = "Let Codex click and type WITHOUT asking you") =
            Names.title(request("change", "desktop", "client_rules", if (count == null) emptyMap() else mapOf("changes" to count), message))
        assertEquals("Let Codex click and type WITHOUT asking you", change(1L))
        assertEquals("Let Codex use ccu again", change(1L, "Let Codex use ccu again\nA note"))
        assertEquals("Make 2 changes to your rules", change(2L, "a\nb"))
        for (odd in listOf(null, 0L, -1L, "1", 1.0, listOf(1L))) assertEquals("$odd", "Change your rules", change(odd))
        for (empty in listOf("", "\nLet Codex click", "  \nx")) assertEquals("Change your rules", change(1L, empty))
        assertEquals("a[U+202E]b[U+000D]", change(1L, "a\u202Eb\r\nc"))
        assertEquals("x".repeat(200) + "…", change(1L, "x".repeat(500)))
    }

    private fun wrote(kind: Kind, actor: String, labels: Map<String, String> = emptyMap(), exact: Boolean = false) =
        Names.wrote(request(kind.wire, actor, "x", mapOf("labels" to labels)), exact)

    @Test fun `whoever wrote the message is named above it`() {
        for ((kind, actor, words) in listOf(
            Triple(Kind.AGENT_START, "grok", "Grok bot wrote:"), Triple(Kind.AGENT_SEND, "claude-code", "Claude Code wrote:"),
            Triple(Kind.AGENT_ASK, "codex-1", "Codex (work) wrote:"), Triple(Kind.TOOL, "codex", "Codex wrote:"), Triple(Kind.WINDOW_TOOL, "claude-code", "Claude Code wrote:"),
            Triple(Kind.AGENT_MESSAGE, "@grok", "Grok bot wrote:"), Triple(Kind.AGENT_MESSAGE, "@codex", "Your Codex window wrote:"),
            Triple(Kind.AGENT_MESSAGE, "codex-1", "Codex (work) wrote:"), Triple(Kind.AGENT_MESSAGE, "grok", "The agent grok wrote:"), Triple(Kind.AGENT_MESSAGE, "ccu", "The agent ccu wrote:")))
            assertEquals(words, wrote(kind, actor, mapOf("codex-1" to "Codex (work)")))
        assertEquals("Codex (work) [codex-1] wrote:", wrote(Kind.AGENT_ASK, "codex-1", mapOf("codex-1" to "Codex (work)"), exact = true))
    }

    @Test fun `ccu signs only what it wrote itself`() {
        val own = setOf(Kind.CHANGE, Kind.HOOK_ON, Kind.HOOK_OFF, Kind.PAIR_PHONE, Kind.REMOVE_PHONE, Kind.REMOTE_ON, Kind.SCREEN_ON, Kind.GROK_SIGN_IN)
        for (kind in Kind.entries) for (actor in listOf("grok", "desktop", "ccu", "CCU", "ccu\u200B")) for (label in listOf("x", "ccu", "CCU"))
            assertEquals("$kind from $actor, $label", kind in own, wrote(kind, actor, mapOf(actor to label)).equals("ccu wrote:", ignoreCase = true))
    }

    @Test fun `a sign-in never sounds like Grok itself is asking`() {
        assertEquals("Someone on the internet", Names.actor("internet"))
        assertEquals("Someone on the internet wants to sign in as Grok bot", title("grok_sign_in", "grok", "Grok"))
    }
}
