package dev.ccu.phone.core

/**
 * What a request is called and who it is from, in the same words as the list (ui/js/view.js). Both are tested with
 * ui/test/titles.json. Whatever comes from outside is shown in one line, with hidden characters visible.
 */
object Names {
    private val KNOWN = mapOf(
        "grok" to "Grok bot", "claude" to "Claude Code", "claude-code" to "Claude Code", "codex" to "Codex", "forge" to "Forge", "cursor" to "Cursor",
        "desktop" to "This computer", "cli" to "The ccu command", "internet" to "Someone on the internet")
    private val WINDOWS = mapOf("@claude-code" to "Claude Code window", "@codex" to "Codex window", "@cursor" to "Cursor window")
    private val HOOKS = mapOf("check" to "Permission check", "messages" to "Incoming messages")

    /** What a window's own tools do, after "wants to". Copied from ui/js/view.js; a test compares the two. */
    internal val WINDOW_DOES = mapOf(
        "Bash" to "run a command", "PowerShell" to "run a command", "shell" to "run a command", "Shell" to "run a command", "exec_command" to "run a command",
        "Read" to "read files", "Glob" to "read files", "Grep" to "read files", "LS" to "read files",
        "Edit" to "change files", "MultiEdit" to "change files", "Write" to "change files", "NotebookEdit" to "change files",
        "apply_patch" to "change files", "Delete" to "delete a file", "WebFetch" to "read a web page", "WebSearch" to "search the web")

    /** What each tool does, after "wants to". Copied from ui/js/view.js; a test compares the two. */
    internal val TOOLS = mapOf(
        "desktop_screenshot" to "take a screenshot", "window_screenshot" to "take a picture of a window",
        "window_list" to "see which windows are open", "screen_find_text" to "find text on your screen",
        "screen_ocr" to "read the text on your screen", "ui_tree" to "read what is in a window", "mouse_move" to "move the mouse",
        "mouse_click" to "click", "mouse_drag" to "drag with the mouse", "scroll" to "scroll", "key_press" to "press keys",
        "type_text" to "type text", "window_activate" to "switch to a window", "window_close" to "close a window",
        "app_list" to "see which programs you have", "app_launch" to "open a program", "clipboard_get" to "read your clipboard",
        "clipboard_set" to "change your clipboard", "browser_tabs" to "see your browser tabs", "browser_navigate" to "open a web page",
        "browser_snapshot" to "read a web page", "browser_screenshot" to "take a picture of a web page",
        "browser_click" to "click on a web page", "browser_type" to "type on a web page",
        "browser_console" to "read a web page's error messages", "browser_eval" to "run code on a web page",
        "browser_cdp" to "take full control of your browser", "excel_read_range" to "read an Excel sheet",
        "excel_write_range" to "change an Excel sheet", "excel_run" to "run a program in Excel")

    private const val MAX_NAME = 60
    private const val MAX_SENTENCE = 200

    /** Something that connects to ccu. Not an agent that ccu starts: those go by [agent]. */
    fun actor(id: String): String = KNOWN[id] ?: when {
        id.startsWith("dev_") -> "A paired phone"
        id.isBlank() -> "Someone"
        else -> short(id)
    }

    /**
     * An agent that ccu starts, by the owner's label for it. A label can be changed without the phone, so where the
     * owner approves, the real name is added ([exact]). Only that is in square brackets, whatever the label says.
     */
    private fun agent(id: String, labels: Map<String, String>, exact: Boolean): String {
        val label = labels[id]?.takeIf { it.isNotBlank() } ?: return "the agent ${short(id)}"
        return if (label == id) short(id) else short(label.replace('[', '(').replace(']', ')')) + if (exact) " [${short(id)}]" else ""
    }

    /**
     * One side of an agent_message, as hub.talk in docs/api.md writes it. Only a name with an @ is a
     * window or Grok there. Anything else is an agent that ccu started, even if it is called "grok".
     */
    fun talker(id: String, labels: Map<String, String> = emptyMap(), exact: Boolean = false): String = start(side(id, labels, exact), id in labels)

    private fun side(id: String, labels: Map<String, String>, exact: Boolean): String = when {
        id == "@grok" -> "Grok bot"
        id in WINDOWS -> "your ${WINDOWS[id]}"
        id.startsWith("@") -> "something called ${short(id)}"
        else -> agent(id, labels, exact)
    }

    private fun another(id: String, labels: Map<String, String>, exact: Boolean) =
        "another " + (WINDOWS[id] ?: if (id in labels) agent(id, labels, exact) else "run of ${short(id)}")

    /** A capital for this app's own words. A [name] stays as it is. */
    private fun start(words: String, name: Boolean) = if (name) words else words.replaceFirstChar(Char::uppercase)

    /** The title of a request. [exact] is for the screen where the owner approves it. */
    fun title(r: ApprovalRequest, exact: Boolean = false): String {
        val who = actor(r.actor)
        return when (r.kind) {
            Kind.AGENT_START, Kind.AGENT_SEND -> {
                val same = agent(r.target, r.labels, false) == who
                "$who wants to message ${if (same) "another " else ""}${agent(r.target, r.labels, exact)}"
            }
            Kind.AGENT_ASK -> "${start(agent(r.actor, r.labels, exact), r.actor in r.labels)} wants to do something that needs your OK"
            Kind.AGENT_MESSAGE -> "${talker(r.actor, r.labels, exact)} wants to message " +
                if (r.actor == r.target) another(r.target, r.labels, exact) else side(r.target, r.labels, exact)
            Kind.WINDOW_TOOL -> "${talker("@${r.actor}")} wants to " +
                (WINDOW_DOES[r.target]?.let { if (exact) "$it [${r.target}]" else it } ?: "use ${short(r.target)}")
            Kind.TOOL -> "$who wants to ${TOOLS[r.target] ?: "use the tool ${short(r.target)}"}"
            Kind.HOOK_ON -> "Turn on ${hook(r.target)} in ${actor(r.target.substringBefore('/'))}"
            Kind.HOOK_OFF -> "Turn off ${hook(r.target)} in ${actor(r.target.substringBefore('/'))}"
            Kind.PAIR_PHONE -> "Add another phone${named(r.target)}"
            Kind.REMOVE_PHONE -> "Remove a phone${named(r.target)}"
            Kind.REMOTE_ON -> "Let Grok bot in from the internet"
            // Only a request that clearly says so is for looking alone.
            Kind.SCREEN_ON -> if (r.limits["level"] == "look") "Let Grok bot see your screen" else "Let Grok bot see your screen, click and type"
            Kind.GROK_SIGN_IN -> "Someone on the internet wants to sign in as Grok bot"
            Kind.CHANGE -> when (val n = r.changes) {
                null -> null
                // The computer writes one sentence for each change, and what follows ". " belongs to it.
                1L -> r.message.substringBefore('\n').substringBefore(". ").takeIf { it.isNotBlank() }?.let { short(it, MAX_SENTENCE) }
                else -> "Make $n changes to your rules"
            } ?: "Change your rules"
        }
    }

    private fun hook(target: String) = HOOKS[target.substringAfter('/', "")] ?: "a hook"

    private fun named(target: String) = if (target.isBlank()) "" else ", ${short(target)}"

    /** Whose words the message is. An agent can write anything, also as if ccu had said it, so this stands above every message. */
    fun wrote(r: ApprovalRequest, exact: Boolean = false): String = when (r.kind) {
        Kind.CHANGE, Kind.HOOK_ON, Kind.HOOK_OFF, Kind.PAIR_PHONE, Kind.REMOVE_PHONE, Kind.REMOTE_ON, Kind.SCREEN_ON, Kind.GROK_SIGN_IN -> "ccu"
        Kind.AGENT_MESSAGE -> other(talker(r.actor, r.labels, exact))
        Kind.AGENT_ASK -> other(start(agent(r.actor, r.labels, exact), r.actor in r.labels))
        Kind.AGENT_START, Kind.AGENT_SEND, Kind.TOOL, Kind.WINDOW_TOOL -> other(actor(r.actor))
    } + " wrote:"

    private fun other(name: String) = if (name.equals("ccu", ignoreCase = true)) "Something called $name" else name

    private fun short(text: String, max: Int = MAX_NAME): String =
        VisibleText.plain(text).replace('\n', ' ').let { if (it.length > max) it.take(max) + "…" else it }
}
