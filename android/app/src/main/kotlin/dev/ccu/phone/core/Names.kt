package dev.ccu.phone.core

/** Plain words for who asks and what for. Unknown names are shown with hidden characters visible. */
object Names {
    private val KNOWN = mapOf(
        "grok" to "Grok", "claude" to "Claude Code", "claude-code" to "Claude Code", "codex" to "Codex", "forge" to "Forge",
        "desktop" to "The desktop app", "cli" to "The ccu command", "hub" to "The agent hub",
        "internet" to "Someone on the internet")

    fun actor(id: String): String = KNOWN[id] ?: when {
        id.startsWith("dev_") -> "A paired phone"
        id.isBlank() -> "Someone"
        else -> VisibleText.plain(id).replace('\n', ' ').take(40)
    }

    fun request(actor: String, kind: Kind?): String = "${actor(actor)} wants to ${kind?.does ?: "do something new"}"
}
