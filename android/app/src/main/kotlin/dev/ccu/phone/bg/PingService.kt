package dev.ccu.phone.bg

import android.annotation.SuppressLint
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.ServiceCompat
import dev.ccu.phone.CcuApp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch

/** Keeps the connection open so requests ring. There is no push service behind this. */
class PingService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var awake: PowerManager.WakeLock

    override fun onBind(intent: Intent?): IBinder? = null

    // Held on purpose for as long as the owner leaves this on. Tool requests expire after
    // 60 seconds, and a sleeping processor would find out too late.
    @SuppressLint("WakelockTimeout")
    override fun onCreate() {
        super.onCreate()
        val app = CcuApp.of(this)
        awake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ccu:pings")
        awake.acquire()
        app.link.hold(HOLD)
        scope.launch {
            combine(app.store.computers, app.link.status, ::Pair).collect { (computers, status) ->
                computers.active?.let { app.notices.update(app.notices.ongoing(it.label, status)) }
            }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val app = CcuApp.of(this)
        val computers = app.store.computers.value
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        try {
            ServiceCompat.startForeground(this, Notices.ONGOING_ID,
                app.notices.ongoing(computers.active?.label ?: "your computer", app.link.status.value), type)
        } catch (_: IllegalStateException) {
            // Android restarted the service in the background but won't let it stay. Opening the app starts it.
            stopSelf()
            return START_NOT_STICKY
        }
        if (!wanted(app)) stopSelf()
        return START_STICKY
    }

    override fun onDestroy() {
        CcuApp.of(this).link.release(HOLD)
        scope.cancel()
        awake.release()
        super.onDestroy()
    }

    companion object {
        private const val HOLD = "pings"

        private fun wanted(app: CcuApp) = app.store.computers.value.let { it.pings && it.active != null }

        /** Starts or stops the service to match the settings. */
        fun sync(context: Context) {
            val app = CcuApp.of(context)
            val intent = Intent(app, PingService::class.java)
            if (!wanted(app)) {
                app.stopService(intent)
                return
            }
            try {
                app.startForegroundService(intent)
            } catch (_: IllegalStateException) {
                // Android refused a start from the background. Opening the app starts it.
            }
        }
    }
}
