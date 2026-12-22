package dev.ccu.phone.core

/** Plain words for who asks and what for. Unknown names are shown with hidden characters visible. */
object Names {
    private val KNOWN = mapOf(
        "grok" to "Grok bot", "claude" to "Claude Code", "claude-code" to "Claude Code", "codex" to "Codex", "forge" to "Forge",
        "desktop" to "The desktop app", "cli" to "The ccu command", "hub" to "The agent hub",
        "internet" to "Someone on the internet")
    private val WINDOWS = mapOf("@claude-code" to "Claude Code window you opened", "@codex" to "Codex window you opened")

    fun actor(id: String): String = KNOWN[id] ?: when {
        id.startsWith("dev_") -> "A paired phone"
        id.isBlank() -> "Someone"
        else -> short(id)
    }

    /**
     * One side of an agent_message, as hub.talk in docs/api.md writes it. Only a name with an @ is a
     * window or Grok there. Anything else is an agent that ccu started, even if it is called "grok".
     */
    fun talker(id: String): String = side(id).replaceFirstChar(Char::uppercase)

    private fun side(id: String): String = when {
        id == "@grok" -> "Grok bot"
        id in WINDOWS -> "a ${WINDOWS[id]}"
        id.startsWith("@") -> "something called ${short(id)}"
        else -> "the agent ${short(id)}"
    }

    fun request(actor: String, kind: Kind?): String =
        "${if (kind == Kind.AGENT_MESSAGE) talker(actor) else actor(actor)} wants to ${kind?.does ?: "do something new"}"

    /** Like [request], and names the agent or window it is for. */
    fun title(kind: Kind?, actor: String, target: String): String = when (kind) {
        Kind.AGENT_START -> "${actor(actor)} wants to start the agent ${short(target)}"
        Kind.AGENT_SEND -> "${actor(actor)} wants to message the agent ${short(target)}"
        Kind.AGENT_MESSAGE -> "${talker(actor)} wants to message " + when {
            target != actor -> side(target)
            target in WINDOWS -> "another ${WINDOWS[target]}"
            else -> "another run of ${short(target)}"
        }
        else -> request(actor, kind)
    }

    /** Whose words the message is. An agent can write anything, also as if ccu had said it, so this stands above every message. */
    fun wrote(kind: Kind, actor: String): String = when (kind) {
        Kind.AGENT_MESSAGE -> talker(actor)
        Kind.AGENT_START, Kind.AGENT_SEND, Kind.AGENT_ASK, Kind.TOOL, Kind.WINDOW_TOOL ->
            actor(actor).let { if (it.equals("ccu", ignoreCase = true)) "Something called $it" else it }
        Kind.CHANGE, Kind.HOOK_ON, Kind.HOOK_OFF, Kind.PAIR_PHONE, Kind.REMOVE_PHONE, Kind.REMOTE_ON, Kind.SCREEN_ON, Kind.GROK_SIGN_IN -> "ccu"
    } + " wrote:"

    private fun short(id: String) = VisibleText.plain(id).replace('\n', ' ').take(40)
}
