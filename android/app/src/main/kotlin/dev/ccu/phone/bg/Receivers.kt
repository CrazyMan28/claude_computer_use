package dev.ccu.phone.bg

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import dev.ccu.phone.CcuApp
import dev.ccu.phone.net.CcuError
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/** After a restart or an update of the app. */
class StartReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) PingService.sync(context)
    }
}

/** The Deny button on a notification. The intent's action is the request id. */
class DenyReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.action ?: return
        val app = CcuApp.of(context)
        val computer = app.store.computers.value.active ?: return
        val pending = goAsync()
        app.scope.launch {
            try {
                // If this fails, the notification stays, so the owner can see it wasn't denied.
                withTimeoutOrNull(9_000) {
                    app.api(computer).raw(id)?.let { app.deny(computer, id, it) }
                    app.notices.clear(id)
                }
            } catch (_: CcuError) {
            } finally {
                pending.finish()
            }
        }
    }
}
