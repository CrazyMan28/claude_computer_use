package dev.ccu.phone.net

import dev.ccu.phone.core.ApprovalRequest
import dev.ccu.phone.core.BadRequest

/** What the approval screen can show for one request id. */
sealed interface Loaded {
    /** [request] was read from [raw], and [raw] is what gets signed. */
    class Ready(val raw: ByteArray, val request: ApprovalRequest) : Loaded

    /** Waiting, but this app can't show it honestly. It can only be denied. */
    class Unreadable(val raw: ByteArray, val why: String) : Loaded

    /** No longer waiting. [outcome] is null if the computer doesn't know it. */
    data class Over(val outcome: String?) : Loaded
}

/** Always asks the computer. Nothing here comes from the web page or a notification except the id. */
suspend fun CcuApi.load(id: String, computer: String, now: Double): Loaded {
    val raw = raw(id) ?: return Loaded.Over(outcome(id))
    return try {
        Loaded.Ready(raw, ApprovalRequest.parse(raw, computer, id, now))
    } catch (e: BadRequest) {
        Loaded.Unreadable(raw, e.message.orEmpty())
    }
}
