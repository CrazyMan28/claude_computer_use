package dev.ccu.phone.ui

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import dev.ccu.phone.CcuApp

/** What the phone's own settings must allow for a request to ring. Shows only what is missing. */
@SuppressLint("InlinedApi") // the notification permission is only asked for where it exists
@Composable
fun Reachable() {
    val context = LocalContext.current
    var look by remember { mutableIntStateOf(0) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { look++ }
    val allowed = remember(look) { CcuApp.of(context).notices.allowed() }
    val unrestricted = remember(look) { context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName) }
    val settings = { openSettings(context, Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        look++
        if (!granted) settings() // Android stops asking after two refusals
    }
    if (!allowed) Plate {
        SignalLine(Signal.OFF, "Notifications are off")
        Body("Without them you won't hear about a request until you open ccu.")
        MainButton("Turn on notifications", {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) ask.launch(Manifest.permission.POST_NOTIFICATIONS) else settings()
        }, Modifier.fillMaxWidth())
    }
    if (!unrestricted) Plate {
        SignalLine(Signal.ASK, "Android may put ccu to sleep")
        Body("When the phone lies still for a while, battery saving can cut the connection, and requests would run out unseen. To prevent that, find ccu in the next list and choose Don't optimise. It uses a little more battery.")
        QuietButton("Open battery settings", {
            openSettings(context, Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS), Intent(Settings.ACTION_BATTERY_SAVER_SETTINGS))
        }, Modifier.fillMaxWidth())
    }
}

private const val LOCAL_NETWORK = "android.permission.ACCESS_LOCAL_NETWORK"

private fun localNetworkBlocked(context: Context) =
    Build.VERSION.SDK_INT >= 37 && context.checkSelfPermission(LOCAL_NETWORK) != PackageManager.PERMISSION_GRANTED

/** Shown only when connecting failed, on Android 17 and later, and the permission is missing. */
@Composable
fun LocalNetworkRow() {
    val context = LocalContext.current
    var blocked by remember { mutableStateOf(localNetworkBlocked(context)) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        blocked = localNetworkBlocked(context)
        CcuApp.of(context).link.retryNow()
    }
    if (blocked) Plate {
        SignalLine(Signal.ASK, "Android may be blocking the connection")
        Body("This Android version can treat Tailscale addresses as nearby devices. If Tailscale is on and the computer still can't be reached, allow it here. ccu only ever talks to computers you paired.")
        QuietButton("Allow nearby devices", { ask.launch(LOCAL_NETWORK) }, Modifier.fillMaxWidth())
    }
}
