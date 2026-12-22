package dev.ccu.phone.bg

import dev.ccu.phone.core.Reconnect
import dev.ccu.phone.core.RequestTracker
import dev.ccu.phone.data.Computer
import dev.ccu.phone.net.CcuApi
import dev.ccu.phone.net.CcuError
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.cancel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * The one connection to the computer in use. It runs while something holds it (the
 * ping service or the open app), and turns "something changed" into notifications.
 */
class Link(
    scope: CoroutineScope,
    active: Flow<Computer?>,
    private val api: (Computer) -> CcuApi,
    private val announce: (RequestTracker.Diff) -> Unit,
    private val clear: () -> Unit,
    private val wait: () -> Reconnect = ::Reconnect,
) {
    /** [reason] is plain words, or null while connecting or not needed. */
    data class Status(val connected: Boolean, val reason: String? = null)

    private val state = MutableStateFlow(Status(false))
    private val changed = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    private val holders = MutableStateFlow(emptySet<String>())
    private val kicks = MutableStateFlow(0)

    val status: StateFlow<Status> = state
    val changes: SharedFlow<Unit> = changed

    init {
        scope.launch {
            combine(active, holders) { c, h -> c.takeIf { h.isNotEmpty() } }
                .distinctUntilChanged()
                .collectLatest { computer ->
                    clear()
                    state.value = Status(false)
                    if (computer != null) stayConnected(computer)
                }
        }
    }

    fun hold(who: String) = holders.update { it + who }

    fun release(who: String) = holders.update { it - who }

    /** Drops the current connection or wait and connects again at once. */
    fun retryNow() = kicks.update { it + 1 }

    /** For when the app comes to the front: no point waiting out a delay the owner is watching. */
    fun retryIfDown() {
        if (!state.value.connected) retryNow()
    }

    private suspend fun stayConnected(computer: Computer) {
        val api = api(computer)
        val wait = wait()
        val tracker = RequestTracker()
        while (true) {
            currentCoroutineContext().ensureActive()
            val kick = kicks.value
            var since = 0L
            var final = false
            unlessKicked(kick) {
                try {
                    api.events { name ->
                        if (name == "ready") {
                            since = now()
                            state.value = Status(true)
                        }
                        val diff = tracker.update(api.waiting())
                        announce(diff)
                        changed.tryEmit(Unit)
                    }
                } catch (e: CcuError) {
                    final = e.reason == CcuError.Reason.REMOVED || e.reason == CcuError.Reason.WRONG_COMPUTER
                    state.value = Status(false, e.message)
                }
            }
            if (kicks.value != kick) {
                wait.networkChanged()
                state.update { if (it.connected) Status(false) else it }
                continue
            }
            val delay = wait.failed(if (since == 0L) 0 else now() - since)
            withTimeoutOrNull(if (final) NEEDS_OWNER_MS else delay) { kicks.first { it != kick } }
        }
    }

    private fun now() = System.nanoTime() / 1_000_000 + 1 // never 0, which means "never opened"

    private class Kicked : CancellationException("reconnect now")

    private suspend fun unlessKicked(seen: Int, block: suspend () -> Unit) {
        try {
            coroutineScope {
                val watch = launch {
                    kicks.first { it != seen }
                    this@coroutineScope.cancel(Kicked())
                }
                block()
                watch.cancel()
            }
        } catch (_: CancellationException) {
            currentCoroutineContext().ensureActive() // really cancelled, not just kicked
        }
    }

    private companion object {
        /** Retrying won't fix a removed phone or a changed certificate, so barely try. */
        const val NEEDS_OWNER_MS = 10 * 60_000L
    }
}
