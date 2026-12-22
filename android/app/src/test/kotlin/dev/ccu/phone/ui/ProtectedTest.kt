package dev.ccu.phone.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Looper
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import androidx.test.core.app.ApplicationProvider
import dev.ccu.phone.CcuApp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast

/** No other app can take a picture of ccu's screens, or get something approved by drawing over them. */
@RunWith(RobolectricTestRunner::class)
@Config(application = CcuApp::class)
class ProtectedTest {
    @Test fun `every screen of the app is a protected one`() {
        val app = ApplicationProvider.getApplicationContext<CcuApp>()
        val screens = app.packageManager.getPackageInfo(app.packageName, PackageManager.GET_ACTIVITIES).activities!!.map { it.name }.filter { it.startsWith("dev.ccu.") }
        assertTrue("$screens", MainActivity::class.java.name in screens && ApprovalActivity::class.java.name in screens)
        assertEquals(emptyList<String>(), screens.filterNot { SecureActivity::class.java.isAssignableFrom(Class.forName(it)) })
    }

    private val open = listOf(MainActivity::class.java, StopActivity::class.java, ComputersActivity::class.java)
    private val filtered = listOf(ApprovalActivity::class.java, PairActivity::class.java, SignInActivity::class.java)

    private fun <T : SecureActivity> start(screen: Class<T>): T {
        // Android grants this one when the app is installed.
        shadowOf(ApplicationProvider.getApplicationContext<CcuApp>()).grantPermissions(Manifest.permission.HIDE_OVERLAY_WINDOWS)
        return Robolectric.buildActivity(screen, Intent().putExtra(ApprovalActivity.ID, "req_1")).setup().get()
    }

    @Test fun `no screen can be pictured, and each hides what other apps draw over it`() {
        for (screen in open + filtered) {
            val shown = start(screen).window.attributes
            assertTrue(screen.name, shown.flags and WindowManager.LayoutParams.FLAG_SECURE != 0)
            val system = WindowManager.LayoutParams::class.java.getField("privateFlags").getInt(shown)
            assertTrue(screen.name, system and (1 shl 19) != 0) // SYSTEM_FLAG_HIDE_NON_SYSTEM_OVERLAY_WINDOWS
        }
    }

    /** Whether a touch gets through to what is on the screen. */
    private fun reached(screen: Class<out SecureActivity>, flags: Int): Boolean {
        val activity = start(screen)
        var reached = false
        activity.addContentView(View(activity).apply { setOnTouchListener { _, _ -> true.also { reached = true } } }, ViewGroup.LayoutParams(-1, -1))
        shadowOf(Looper.getMainLooper()).idle()
        activity.dispatchTouchEvent(touch(flags))
        return reached
    }

    private val covered = listOf(MotionEvent.FLAG_WINDOW_IS_OBSCURED, 0x2) // all of the screen, or a part of it

    /** On Android 9 to 11 nothing hides a screen dimmer or a chat bubble. */
    @Test fun `another app on top never keeps the owner from stopping everything`() {
        for (screen in open) for (flags in covered + 0) assertTrue("${screen.name} $flags", reached(screen, flags))
        assertEquals(null, ShadowToast.getLatestToast())
    }

    @Test fun `nothing is approved or paired through another app on top`() {
        for (screen in filtered) {
            assertTrue(screen.name, reached(screen, 0))
            for (flags in covered) {
                ShadowToast.reset()
                assertFalse("${screen.name} $flags", reached(screen, flags))
                assertEquals("Another app is drawing over this screen. Close it first.", ShadowToast.getTextOfLatestToast())
            }
        }
    }

    private fun touch(flags: Int): MotionEvent {
        val finger = arrayOf(MotionEvent.PointerProperties().apply { id = 0 })
        return MotionEvent.obtain(0, 0, MotionEvent.ACTION_DOWN, 1, finger, arrayOf(MotionEvent.PointerCoords().apply { x = 5f; y = 5f }), 0, 0, 1f, 1f, 0, 0, 0, flags)
    }
}
