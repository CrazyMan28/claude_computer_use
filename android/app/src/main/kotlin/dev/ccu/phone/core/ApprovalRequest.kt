package dev.ccu.phone.core

/** The request can't be shown honestly, so it can't be approved. The message is safe to show. */
class BadRequest(message: String) : Exception(message)

enum class Warning { SCREEN_CONTROL, REMOTE, PHONE }

/** [does] completes "Grok wants to ...". */
enum class Kind(val wire: String, val does: String) {
    TOOL("tool", "use a tool"),
    CHANGE("change", "change permissions"),
    AGENT_START("agent_start", "start an agent"),
    AGENT_SEND("agent_send", "text an agent"),
    AGENT_ASK("agent_ask", "do something that needs your OK"),
    PAIR_PHONE("pair_phone", "add another phone"),
    REMOVE_PHONE("remove_phone", "remove a phone"),
    REMOTE_ON("remote_on", "turn on remote access"),
    SCREEN_ON("screen_on", "turn on screen control"),
    GROK_SIGN_IN("grok_sign_in", "sign in");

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
    /** Warns unless the request clearly says it is only for looking. */
    val warning: Warning?
        get() = when (kind) {
            Kind.REMOTE_ON -> Warning.REMOTE
            Kind.PAIR_PHONE -> Warning.PHONE
            Kind.SCREEN_ON -> Warning.SCREEN_CONTROL.takeUnless {
                limits["level"] == "look" && "control" !in target && "control" !in message.lowercase()
            }
            else -> null
        }

    companion object {
        const val MAX_MESSAGE = 8000
        private const val MAX_BYTES = 128 * 1024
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
