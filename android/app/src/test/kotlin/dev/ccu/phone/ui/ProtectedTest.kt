package dev.ccu.phone.ui

import android.Manifest
import android.content.pm.PackageManager
import android.view.MotionEvent
import android.view.WindowManager
import androidx.test.core.app.ApplicationProvider
import dev.ccu.phone.CcuApp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast

/** No other app can take a picture of ccu's screens, draw over them or tap through them. */
@RunWith(RobolectricTestRunner::class)
@Config(application = CcuApp::class)
class ProtectedTest {
    @Test fun `every screen of the app is a protected one`() {
        val app = ApplicationProvider.getApplicationContext<CcuApp>()
        val screens = app.packageManager.getPackageInfo(app.packageName, PackageManager.GET_ACTIVITIES).activities!!.map { it.name }.filter { it.startsWith("dev.ccu.") }
        assertTrue("$screens", MainActivity::class.java.name in screens && ApprovalActivity::class.java.name in screens)
        assertEquals(emptyList<String>(), screens.filterNot { SecureActivity::class.java.isAssignableFrom(Class.forName(it)) })
    }

    @Test fun `the main screen can't be pictured or tapped through, and still opens`() {
        // Android grants this one when the app is installed.
        shadowOf(ApplicationProvider.getApplicationContext<CcuApp>()).grantPermissions(Manifest.permission.HIDE_OVERLAY_WINDOWS)
        val main = Robolectric.buildActivity(MainActivity::class.java).setup().get()
        assertTrue(main.window.attributes.flags and WindowManager.LayoutParams.FLAG_SECURE != 0)
        assertTrue(main.window.decorView.filterTouchesWhenObscured)
        assertTrue(main.dispatchTouchEvent(touch(MotionEvent.FLAG_WINDOW_IS_OBSCURED)))
        assertEquals("Another app is drawing over this screen. Close it first.", ShadowToast.getTextOfLatestToast())
    }

    private fun touch(flags: Int): MotionEvent {
        val finger = arrayOf(MotionEvent.PointerProperties().apply { id = 0 })
        return MotionEvent.obtain(0, 0, MotionEvent.ACTION_DOWN, 1, finger, arrayOf(MotionEvent.PointerCoords().apply { x = 5f; y = 5f }), 0, 0, 1f, 1f, 0, 0, 0, flags)
    }
}
