package dev.ccu.phone.core

/**
 * Everything the web page may ask the computer for. Approving, denying, pairing,
 * signing in and the event stream are native only, so they are missing on purpose.
 */
object BridgeRules {
    const val MAX_BODY = 64 * 1024

    private const val ID = "[A-Za-z0-9_-]{1,64}"
    private val ROUTES = listOf(
        "GET /v1/state",
        "GET /v1/audit(\\?limit=[0-9]{1,3})?",
        "GET /v1/requests/$ID",
        "GET /v1/runs/$ID/output(\\?after=[A-Za-z0-9_.:-]{0,128})?",
        "POST /v1/change",
        "POST /v1/stop",
        "POST /v1/runs/$ID/stop",
        "POST /v1/remote",
        "POST /v1/remote/(pairing|disconnect)",
        "POST /v1/screen",
    ).map(::Regex)

    /**
     * The changes that the page's own switches make on a phone. The computer has more, and the desktop app
     * (desktop/src/allowlist.js) may ask for those. Whatever is looser than before still needs the owner's
     * fingerprint in the native screen, also when several come in one list.
     */
    private val CHANGES = setOf("hub", "pair_set", "talk_set", "client_rules", "window_rules", "unlock")
    private const val MOST = 20 // as many as a page sends at once (ui/js/rules.js). The computer takes more

    fun allows(method: String, path: String, body: Any? = null): Boolean =
        "$method $path".let { call -> ROUTES.any { it.matches(call) } } && (path != "/v1/change" || isChange(body))

    private fun isChange(body: Any?): Boolean {
        if (body !is Map<*, *>) return false
        if ("changes" !in body) return isOne(body)
        val list = body["changes"] as? List<*> ?: return false
        return body.size == 1 && list.size in 1..MOST && list.all(::isOne)
    }

    private fun isOne(change: Any?) = change is Map<*, *> && change["op"] in CHANGES && "changes" !in change
}
