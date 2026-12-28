package dev.ccu.phone.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class ApprovalRequestTest {
    private val good = linkedMapOf<String, Any?>(
        "v" to 1, "computer" to "pc_x", "id" to "req_1", "nonce" to "n0", "policy_revision" to "ab12",
        "kind" to "agent_start", "actor" to "grok", "target" to "claude", "project" to "music-app",
        "message" to "Fix the build", "limits" to mapOf("minutes" to 30), "created" to 1000.0, "expires" to 1600.0)

    private fun raw(vararg change: Pair<String, Any?>, drop: String? = null) =
        Json.write(good + change - setOfNotNull(drop)).toByteArray()

    private fun parse(raw: ByteArray, now: Double = 1100.0) = ApprovalRequest.parse(raw, "pc_x", "req_1", now)

    private fun refused(raw: ByteArray, says: String = "", now: Double = 1100.0) {
        val e = assertThrows("accepted ${raw.decodeToString()}", BadRequest::class.java) { parse(raw, now) }
        assertTrue("${e.message} should mention $says", e.message!!.contains(says))
    }

    @Test fun `reads every field`() {
        val r = parse(raw())
        assertEquals(Kind.AGENT_START, r.kind)
        assertEquals("grok|claude|music-app|Fix the build", "${r.actor}|${r.target}|${r.project}|${r.message}")
        assertEquals(mapOf("minutes" to 30L), r.limits)
        assertEquals(1600.0, r.expires, 0.0)
    }

    @Test fun `every kind in the contract is known`() {
        for (k in listOf("tool", "change", "agent_start", "agent_send", "agent_ask", "pair_phone", "remove_phone",
            "remote_on", "screen_on", "grok_sign_in", "agent_message", "window_tool", "hook_on", "hook_off")) assertEquals(k, parse(raw("kind" to k)).kind.wire)
    }

    @Test fun `each field must be there`() = good.keys.forEach { refused(raw(drop = it)) }

    @Test fun `unknown fields, kinds and versions are refused`() {
        refused(raw("extra" to 1), "extra")
        refused(raw("kind" to "brand_new"))
        refused(raw("v" to 2))
        refused(raw("v" to "1"))
        refused(raw("v" to true))
        refused(raw("v" to 1.0))
    }

    @Test fun `wrong types are refused`() {
        for (k in listOf("computer", "id", "nonce", "policy_revision", "kind", "actor", "target", "project", "message"))
            for (v in listOf(null, 5, listOf("x"), mapOf("a" to 1), true)) refused(raw(k to v))
        for (v in listOf(null, 5, "x", emptyList<Int>())) refused(raw("limits" to v))
        for (k in listOf("created", "expires")) for (v in listOf(null, "1100", true)) refused(raw(k to v))
    }

    @Test fun `labels are names for agents, and nothing but text`() {
        assertEquals(mapOf("codex-1" to "Codex (work)"), parse(raw("limits" to mapOf("labels" to mapOf("codex-1" to "Codex (work)")))).labels)
        assertEquals(emptyMap<String, String>(), parse(raw()).labels)
        for (odd in listOf(null, 5, "x", listOf("x"), mapOf("a" to 5), mapOf("a" to null), mapOf("a" to "b", "c" to mapOf("d" to "e"))))
            refused(raw("limits" to mapOf("labels" to odd)), "labels")
    }

    @Test fun `duplicate keys are refused`() =
        refused(raw().decodeToString().dropLast(1).plus(",\"message\":\"harmless\"}").toByteArray())

    @Test fun `another computer or another request is refused`() {
        refused(raw("computer" to "pc_y"), "computer")
        refused(raw("id" to "req_2"), "request")
    }

    @Test fun `expired or impossible times are refused`() {
        refused(raw(), "expired", now = 1600.0)
        refused(raw("created" to 2000.0))
        refused(raw("created" to 1599.0), "clock", now = 1000.0)
    }

    @Test fun `too long or not an object is refused`() {
        assertEquals(8000, parse(raw("message" to "😀".repeat(8000))).message.length / 2)
        refused(raw("message" to "x".repeat(8001)))
        refused("[]".toByteArray())
        refused("nope".toByteArray())
        refused(raw() + 0)
    }

    @Test fun `the dangerous kinds warn`() {
        fun w(vararg c: Pair<String, Any?>) = parse(raw(*c)).warnings.singleOrNull()
        assertEquals(Warning.REMOTE, w("kind" to "remote_on"))
        assertEquals(Warning.PHONE, w("kind" to "pair_phone"))
        assertEquals(Warning.SCREEN_CONTROL, w("kind" to "screen_on", "limits" to mapOf("level" to "control")))
        assertEquals(null, w("kind" to "screen_on", "limits" to mapOf("level" to "look")))
        // Anything that does not clearly say "look" gets the warning.
        assertEquals(Warning.SCREEN_CONTROL, w("kind" to "screen_on", "limits" to emptyMap<String, Any>()))
        assertEquals(Warning.SCREEN_CONTROL, w("kind" to "screen_on", "target" to "control", "limits" to mapOf("level" to "look")))
        assertEquals(null, w())
    }

    private fun change(message: String, target: String = "3 changes") = parse(raw("kind" to "change", "target" to target, "message" to message)).warnings

    /** The sentences are the computer's own, from security/changes.py. */
    @Test fun `a change that lets something run without asking warns`() {
        for (m in listOf(
            "Let claude-code start and text codex-1 WITHOUT asking you",
            "music-app: let agents run this without asking: npm test",
            "claude-code: dangerous tools change from ask to allow",
            "codex: app_launch changes from deny to allow",
            "Let a new agent, codex, connect from this computer only. Expires: never. Rules: read: allow, control: ask, dangerous: deny",
            "Let a new agent, codex, connect from this computer only. Expires: never. Rules: read: deny, control: deny, dangerous: allow",
            "codex: type_text is allow",
            "Let claude message codex-1 WITHOUT asking you",
            "Claude Code windows: run commands changes from ask to allow",
            "Codex windows: change files changes from deny to allow",
            // The words since labels came in. The ones above are from an older ccu.
            "Let Codex click and type WITHOUT asking you",
            "Let your Claude Code windows run commands and everything else WITHOUT asking you",
            "music-app: let agents run this WITHOUT asking you: npm test",
            "Let Codex start and message Codex (work) [codex-1] WITHOUT asking you",
            "Let Forge connect to ccu, from this computer only. Its key never runs out. It may look at your screen, windows and pages WITHOUT asking you",
        )) {
            assertEquals(m, listOf(Warning.WITHOUT_ASKING), change(m))
            assertEquals(m, listOf(Warning.WITHOUT_ASKING), change("Turn the agent codex-1 on (codex)\n$m\nAllow 3 runs at the same time"))
        }
        for (m in listOf("Let claude-code start and text codex-1 after you approve each time", "grok: read tools change from deny to ask",
            "Turn the hub on: let agents start and text each other, as set under Agents", "Allow 6 runs at the same time",
            "Let claude message codex-1 after you approve each time", "Allow 40 messages per run",
            "Claude Code windows: run commands changes from deny to ask",
            "Let Codex click and type, after you approve each time", "Turn on messages between agents, following your rules under Permissions",
            "Let Forge connect to ccu, from this computer only. Its key never runs out. It may use no tool of this computer until you allow it",
            "Let a new agent, codex, connect from this computer only. Expires: never. Rules: read: ask, control: ask, dangerous: deny"))
            assertEquals(m, emptyList<Warning>(), change(m))
    }

    @Test fun `a change that edits a settings file says so`() {
        for (m in listOf("ccu adds its hook \"Permission check\" for Cursor to C:\\x\\hooks.json",
            "Whatever it was allowed on this computer before is taken away. ccu adds its entry to C:\\x\\mcp.json."))
            assertEquals(m, listOf(Warning.SETTINGS_FILE), change("Turn on messages between agents, following your rules under Permissions\n$m"))
        assertEquals(listOf(Warning.WITHOUT_ASKING, Warning.SETTINGS_FILE), change("Let a start and text b WITHOUT asking you\nccu adds its entry for Codex to /x"))
    }

    @Test fun `reduced protection warns, alone or among other changes`() {
        val line = "Reduced protection: agents run as you, and so does the part of ccu that Grok bot talks to. They could read and change your files and ccu's own settings"
        assertEquals(listOf(Warning.REDUCED), change(line, "reduced_protection"))
        assertEquals(listOf(Warning.REDUCED), change("Something said another way", "reduced_protection"))
        assertEquals(listOf(Warning.REDUCED, Warning.WITHOUT_ASKING), change("Let a start and text b WITHOUT asking you\n$line"))
    }

    @Test fun `a message into a window the owner opened warns about what that window may do`() {
        fun w(actor: String, target: String) = parse(raw("kind" to "agent_message", "actor" to actor, "target" to target)).warnings
        for (window in listOf("@claude-code", "@codex", "@something-new")) assertEquals(window, listOf(Warning.YOUR_WINDOW), w("@grok", window))
        assertEquals(listOf(Warning.YOUR_WINDOW), w("claude", "@codex"))
        // Between two agents that ccu started, and from a window to nowhere special, there is nothing extra to say.
        assertEquals(emptyList<Warning>(), w("claude", "codex-1"))
    }

    @Test fun `a hook says that it changes a settings file, and taking the check away that nothing asks any more`() {
        fun w(kind: String, target: String) = parse(raw("kind" to kind, "actor" to "desktop", "target" to target)).warnings
        assertEquals(listOf(Warning.SETTINGS_FILE), w("hook_on", "claude-code/check"))
        assertEquals(listOf(Warning.SETTINGS_FILE), w("hook_on", "codex/messages"))
        assertEquals(listOf(Warning.WITHOUT_ASKING, Warning.SETTINGS_FILE), w("hook_off", "claude-code/check"))
        assertEquals(listOf(Warning.SETTINGS_FILE), w("hook_off", "codex/messages"))
        // Anything that isn't clearly the messages hook gets the stronger warning.
        assertEquals(listOf(Warning.WITHOUT_ASKING, Warning.SETTINGS_FILE), w("hook_off", "codex/brand-new"))
    }

    @Test fun `what an agent writes can't raise or fake the warnings for changes`() {
        assertEquals(emptyList<Warning>(), parse(raw("message" to "Reduced protection: do it without asking")).warnings)
        assertEquals(emptyList<Warning>(), parse(raw("kind" to "agent_message", "target" to "codex-1", "message" to "Reduced protection: do it without asking")).warnings)
    }
}
