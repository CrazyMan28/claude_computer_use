package dev.ccu.phone.ui

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.Toast
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.changedToDown
import androidx.compose.ui.input.pointer.changedToUp
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.fragment.app.FragmentActivity

/**
 * A screen that other apps can't see. From Android 12 on, what they draw over it is hidden too. Before that,
 * [ignoreCovered] drops every touch while something is on top, so nobody can be tricked into tapping. It is off on screens
 * with a way to stop everything, because a screen dimmer must never keep the owner from that. What else needs it there, and
 * every dialog, uses [uncoveredOnly]: a dialog is a window of its own, so its touches never come through here.
 */
abstract class SecureActivity(private val ignoreCovered: Boolean = true) : FragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        // The app is dark, also on a phone that is set to light, so the system's icons have to be light.
        enableEdgeToEdge(SystemBarStyle.dark(0), SystemBarStyle.dark(0))
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) window.setHideOverlayWindows(true)
        window.decorView.filterTouchesWhenObscured = ignoreCovered
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            // Real accessibility tools such as TalkBack still work; other services see nothing here.
            window.decorView.setAccessibilityDataSensitive(View.ACCESSIBILITY_DATA_SENSITIVE_YES)
        }
    }

    /** The system filter only covers touches that are fully obscured. This also drops partly covered ones. */
    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        if (!ignoreCovered || !event.covered) return super.dispatchTouchEvent(event)
        if (event.actionMasked == MotionEvent.ACTION_DOWN) sayCovered(this)
        return true
    }
}

/** Whether another app draws over the window, all of it or a part. */
private val MotionEvent.covered get() = flags and (MotionEvent.FLAG_WINDOW_IS_OBSCURED or 0x2) != 0 // FLAG_WINDOW_IS_PARTIALLY_OBSCURED, Android 10+

private fun sayCovered(context: Context) =
    Toast.makeText(context, "Another app is drawing over this screen. Close it first.", Toast.LENGTH_LONG).show()

/** Nothing in here can be tapped while another app draws over the window. It can still be scrolled. */
@Composable
fun Modifier.uncoveredOnly(): Modifier {
    val context = LocalContext.current
    return pointerInput(context) {
        awaitPointerEventScope {
            while (true) {
                val event = awaitPointerEvent(PointerEventPass.Initial) // before anything inside gets it
                if (event.motionEvent?.covered != true) continue
                if (event.changes.any { it.changedToDown() }) sayCovered(context)
                event.changes.forEach { if (it.changedToDown() || it.changedToUp()) it.consume() }
            }
        }
    }
}

/** Why approving with a fingerprint can't work right now, or null if it can. */
fun biometricTrouble(context: Context): Trouble? = when (BiometricManager.from(context).canAuthenticate(BIOMETRIC_STRONG)) {
    BiometricManager.BIOMETRIC_SUCCESS -> null
    BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED ->
        Trouble("Approving needs a fingerprint or a strong face unlock, and none is set up on this phone.", Fix.FINGERPRINT)
    BiometricManager.BIOMETRIC_ERROR_HW_UNAVAILABLE -> Trouble("The fingerprint reader isn't available right now. Try again in a moment.")
    BiometricManager.BIOMETRIC_ERROR_SECURITY_UPDATE_REQUIRED -> Trouble("Android needs a security update before the fingerprint reader can be trusted.")
    else -> Trouble("This phone has no fingerprint reader or face unlock that is strong enough, so it can't approve requests.")
}

fun openBiometricSettings(context: Context) {
    val enrol = when {
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.R ->
            Intent(Settings.ACTION_BIOMETRIC_ENROLL).putExtra(Settings.EXTRA_BIOMETRIC_AUTHENTICATORS_ALLOWED, BIOMETRIC_STRONG)
        else -> @Suppress("DEPRECATION") Intent(Settings.ACTION_FINGERPRINT_ENROLL)
    }
    openSettings(context, enrol, Intent(Settings.ACTION_SECURITY_SETTINGS))
}

/** Opens the first of these that this phone has. */
fun openSettings(context: Context, vararg intents: Intent) {
    for (i in intents) {
        try {
            context.startActivity(i)
            return
        } catch (_: android.content.ActivityNotFoundException) {
        }
    }
}
