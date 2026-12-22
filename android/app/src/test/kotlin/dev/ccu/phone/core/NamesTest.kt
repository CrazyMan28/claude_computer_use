package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Test

class NamesTest {
    @Test fun `a sign-in from the public page says where it came from`() =
        assertEquals("Someone on the internet", Names.actor("internet"))

    @Test fun `a sign-in never sounds like Grok itself is asking`() =
        assertEquals("Someone on the internet wants to sign in as Grok bot", Names.request("internet", Kind.GROK_SIGN_IN))

    @Test fun `unknown names stay visible and short`() =
        assertEquals(40, Names.actor("x".repeat(200)).length)

    private fun title(kind: String, actor: String, target: String) = Names.title(Kind.of(kind), actor, target)

    @Test fun `messages between agents name both sides in plain words`() {
        assertEquals("Grok bot wants to message a Claude Code window you opened", title("agent_message", "@grok", "@claude-code"))
        assertEquals("A Codex window you opened wants to message a Claude Code window you opened", title("agent_message", "@codex", "@claude-code"))
        assertEquals("A Codex window you opened wants to message another Codex window you opened", title("agent_message", "@codex", "@codex"))
        assertEquals("The agent claude wants to message the agent codex-1", title("agent_message", "claude", "codex-1"))
        assertEquals("The agent claude wants to message another run of claude", title("agent_message", "claude", "claude"))
    }

    /** In these messages only names with an @ are windows or Grok. An agent may be called anything. */
    @Test fun `an agent can't pass for Grok, a window or the desktop app by its name`() {
        for (name in listOf("grok", "claude-code", "desktop", "cli", "hub", "internet", "dev_x"))
            assertEquals("The agent $name wants to message the agent codex-1", title("agent_message", name, "codex-1"))
        assertEquals("Something called @new wants to message the agent codex-1", title("agent_message", "@new", "codex-1"))
        assertEquals("The agent a[U+202E]b wants to message the agent codex-1", title("agent_message", "a\u202Eb", "codex-1"))
    }

    @Test fun `the other new kinds have plain words`() {
        assertEquals("Claude Code wants to use a tool in a window you opened", title("window_tool", "claude-code", "Bash"))
        assertEquals("The desktop app wants to add a hook to a settings file", title("hook_on", "desktop", "codex/check"))
        assertEquals("The desktop app wants to take a hook out of a settings file", title("hook_off", "desktop", "codex/check"))
        assertEquals("Grok bot wants to do something new", title("brand_new", "grok", "x"))
    }

    @Test fun `whoever wrote the message is named above it`() {
        for ((kind, actor, words) in listOf(
            Triple(Kind.AGENT_START, "grok", "Grok bot wrote:"), Triple(Kind.AGENT_SEND, "claude-code", "Claude Code wrote:"),
            Triple(Kind.AGENT_ASK, "codex-1", "codex-1 wrote:"), Triple(Kind.TOOL, "codex", "Codex wrote:"), Triple(Kind.WINDOW_TOOL, "claude-code", "Claude Code wrote:"),
            Triple(Kind.AGENT_MESSAGE, "@grok", "Grok bot wrote:"), Triple(Kind.AGENT_MESSAGE, "@codex", "A Codex window you opened wrote:"),
            Triple(Kind.AGENT_MESSAGE, "grok", "The agent grok wrote:"), Triple(Kind.AGENT_MESSAGE, "ccu", "The agent ccu wrote:")))
            assertEquals(words, Names.wrote(kind, actor))
    }

    @Test fun `ccu signs only what it wrote itself`() {
        val own = setOf(Kind.CHANGE, Kind.HOOK_ON, Kind.HOOK_OFF, Kind.PAIR_PHONE, Kind.REMOVE_PHONE, Kind.REMOTE_ON, Kind.SCREEN_ON, Kind.GROK_SIGN_IN)
        for (kind in Kind.entries) for (actor in listOf("grok", "desktop", "ccu", "CCU", "ccu\u200B"))
            assertEquals("$kind from $actor", kind in own, Names.wrote(kind, actor) == "ccu wrote:")
    }

    @Test fun `starting and texting an agent names it`() {
        assertEquals("Grok bot wants to start the agent codex-1", title("agent_start", "grok", "codex-1"))
        assertEquals("Claude Code wants to message the agent claude", title("agent_send", "claude-code", "claude"))
    }
}
