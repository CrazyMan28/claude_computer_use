package dev.ccu.phone.web

import dev.ccu.phone.core.BridgeRules
import dev.ccu.phone.core.Json
import dev.ccu.phone.core.JsonError
import dev.ccu.phone.net.CcuError
import dev.ccu.phone.net.Reply

/**
 * Answers the web page. It can read, ask, tighten and stop through [call], and it
 * can ask for a native screen, to copy a line of text, or to darken the line above it while a panel is open. It can't approve, sign, pair or log in, and what it
 * says about a request is never shown: native screens fetch that themselves.
 */
class UiBridge(private val call: suspend (String, String, String?) -> Reply, private val open: (Screen) -> Unit,
               private val copy: (String) -> Unit, private val dim: (Boolean) -> Unit) {
    sealed interface Screen {
        data class Approval(val id: String) : Screen
        data object SignIn : Screen
        data object Pair : Screen
    }

    /** Returns the message to send back, if there is one. */
    suspend fun handle(message: String): String? {
        val m = try {
            Json.parse(message) as? Map<*, *>
        } catch (_: JsonError) {
            null
        } ?: return null
        when (m["do"]) {
            "call" -> return answer(m)
            "openApproval" -> (m["id"] as? String)?.takeIf(ID::matches)?.let { open(Screen.Approval(it)) }
            "openSignIn" -> open(Screen.SignIn)
            "pair" -> open(Screen.Pair)
            "dim" -> (m["on"] as? Boolean)?.let(dim)
            "copy" -> (m["text"] as? String)?.takeIf(LINE::matches)?.let(copy)
        }
        return null
    }

    private suspend fun answer(m: Map<*, *>): String? {
        val id = m["id"] as? Long ?: return null
        val method = m["method"] as? String ?: return null
        val path = m["path"] as? String ?: return null
        val body = m["body"]
        fun reply(status: Int, body: Any?) = Json.write(mapOf("id" to id, "status" to status, "body" to body))
        fun refuse(status: Int, why: String) = reply(status, mapOf("error" to why))

        if (!BridgeRules.allows(method, path, body)) return refuse(403, "This can't be done from this screen.")
        val text = if (method == "GET" || body == null) null else {
            if (body !is Map<*, *>) return refuse(400, "expected a JSON object")
            Json.write(body).also { if (it.toByteArray().size > BridgeRules.MAX_BODY) return refuse(413, "too big") }
        }
        return try {
            val r = call(method, path, text)
            reply(r.status, runCatching { Json.parse(r.text) }.getOrNull())
        } catch (e: CcuError) {
            reply(0, mapOf("error" to e.message, "reason" to e.message))
        }
    }

    private companion object {
        val ID = Regex("[A-Za-z0-9_-]{1,64}")

        /** One line: a line break could make a terminal run it as soon as it is pasted. */
        val LINE = Regex("\\P{Cc}{1,2000}")
    }
}
