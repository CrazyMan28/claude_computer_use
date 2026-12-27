package dev.ccu.phone.core

/** The request can't be shown honestly, so it can't be approved. The message is safe to show. */
class BadRequest(message: String) : Exception(message)

enum class Warning { SCREEN_CONTROL, REMOTE, PHONE, REDUCED, WITHOUT_ASKING, YOUR_WINDOW, SETTINGS_FILE }

/** [label] is the small line above the title, the same as in ui/js/view.js. */
enum class Kind(val wire: String, val label: String) {
    TOOL("tool", "Use this computer"),
    CHANGE("change", "Permission change"),
    AGENT_START("agent_start", "Message"),
    AGENT_SEND("agent_send", "Message"),
    AGENT_ASK("agent_ask", "Needs your OK"),
    AGENT_MESSAGE("agent_message", "Message"),
    WINDOW_TOOL("window_tool", "Your own window"),
    HOOK_ON("hook_on", "Setting"),
    HOOK_OFF("hook_off", "Setting"),
    PAIR_PHONE("pair_phone", "New phone"),
    REMOVE_PHONE("remove_phone", "Remove a phone"),
    REMOTE_ON("remote_on", "Grok bot's way in"),
    SCREEN_ON("screen_on", "Screen access"),
    GROK_SIGN_IN("grok_sign_in", "Sign in");

    companion object {
        fun of(wire: String): Kind? = entries.find { it.wire == wire }
    }
}

/** A request, read strictly from the exact bytes that will be signed. */
data class ApprovalRequest(
    val computer: String, val id: String, val nonce: String, val policyRevision: String,
    val kind: Kind, val actor: String, val target: String, val project: String, val message: String,
    val limits: Map<String, Any?>, val created: Double, val expires: Double,
) {
    /** What the owner must not miss. One request can hold several changes, so there can be several. */
    val warnings: List<Warning>
        get() = when (kind) {
            Kind.REMOTE_ON -> listOf(Warning.REMOTE)
            Kind.PAIR_PHONE -> listOf(Warning.PHONE)
            // Warns unless the request clearly says it is only for looking.
            Kind.SCREEN_ON -> if (limits["level"] == "look" && "control" !in target && "control" !in message.lowercase()) emptyList()
                else listOf(Warning.SCREEN_CONTROL)
            // The computer writes one sentence per change, in security/changes.py.
            Kind.CHANGE -> listOfNotNull(
                Warning.REDUCED.takeIf { target == "reduced_protection" || message.lines().any { it.startsWith("Reduced protection", ignoreCase = true) } },
                Warning.WITHOUT_ASKING.takeIf { message.lines().any(NO_ASKING::containsMatchIn) },
                Warning.SETTINGS_FILE.takeIf { "ccu adds its " in message })
            // A name with an @ is a window that the owner opened (hub.talk in docs/api.md).
            Kind.AGENT_MESSAGE -> if (target.startsWith("@")) listOf(Warning.YOUR_WINDOW) else emptyList()
            Kind.HOOK_ON -> listOf(Warning.SETTINGS_FILE)
            // Without the permission check, no rule for that app's windows asks any more.
            Kind.HOOK_OFF -> listOfNotNull(Warning.WITHOUT_ASKING.takeUnless { target.endsWith("/messages") }, Warning.SETTINGS_FILE)
            else -> emptyList()
        }

    /** The owner's own names for the agents this is about, by their real names. [parse] checked that they are text. */
    @Suppress("UNCHECKED_CAST")
    val labels: Map<String, String> get() = limits["labels"] as Map<String, String>? ?: emptyMap()

    /** How many changes [message] asks for, one in each line. Null if the request doesn't clearly say. */
    val changes: Long? get() = (limits["changes"] as? Long)?.takeIf { it > 0 && kind == Kind.CHANGE }

    companion object {
        const val MAX_MESSAGE = 8000
        private const val MAX_BYTES = 128 * 1024

        /** "WITHOUT asking you", "change from ask to allow", "type_text is allow", "Rules: read: allow, ..." */
        private val NO_ASKING = Regex("without asking|\\b(to|is) allow$|: allow(,|$)", RegexOption.IGNORE_CASE)
        private val FIELDS = setOf("v", "computer", "id", "nonce", "policy_revision", "kind", "actor", "target",
            "project", "message", "limits", "created", "expires")

        /** [computer] is the paired computer's id and [id] the request the owner opened. */
        fun parse(raw: ByteArray, computer: String, id: String, now: Double): ApprovalRequest {
            if (raw.size > MAX_BYTES) throw BadRequest("This request is too big to show.")
            val o = try {
                Json.parse(raw) as? Map<*, *>
            } catch (e: JsonError) {
                throw BadRequest("This request is damaged (${VisibleText.plain(e.message.orEmpty()).take(120)}).")
            } ?: throw BadRequest("This request is damaged.")

            val extra = o.keys.firstOrNull { it !in FIELDS }
            if (extra != null) {
                throw BadRequest("This request has a part this app doesn't know: ${VisibleText.plain(extra.toString()).take(60)}. Update the app.")
            }
            (FIELDS - o.keys).firstOrNull()?.let { throw BadRequest("This request has no $it.") }

            fun text(k: String) = o[k] as? String ?: throw BadRequest("This request has a bad $k.")
            fun time(k: String) = (o[k] as? Number)?.toDouble() ?: throw BadRequest("This request has a bad $k time.")

            if (o["v"] != 1L) throw BadRequest("This request needs a newer app.")
            if (text("computer") != computer) throw BadRequest("This request is for another computer.")
            if (text("id") != id) throw BadRequest("The computer sent a different request than the one you opened.")
            val kind = Kind.of(text("kind")) ?: throw BadRequest("This app doesn't know this kind of request. Update the app.")
            val message = text("message")
            if (message.codePointCount(0, message.length) > MAX_MESSAGE) throw BadRequest("This message is too long to show.")
            @Suppress("UNCHECKED_CAST")
            val limits = o["limits"] as? Map<String, Any?> ?: throw BadRequest("This request has bad limits.")
            if ("labels" in limits && (limits["labels"] as? Map<*, *>)?.values?.all { it is String } != true) throw BadRequest("This request has bad labels.")
            val created = time("created")
            val expires = time("expires")
            if (created > expires) throw BadRequest("This request has impossible times.")
            if (now >= expires) throw BadRequest("This request has expired.")
            if (created > now + 300) throw BadRequest("This request is from the future. Check the clock on this phone and the computer.")
            return ApprovalRequest(text("computer"), text("id"), text("nonce"), text("policy_revision"), kind,
                text("actor"), text("target"), text("project"), message, limits, created, expires)
        }
    }
}
