package dev.ccu.phone.ui

import android.Manifest
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollTo
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import dev.ccu.phone.CcuApp
import dev.ccu.phone.data.Computer
import dev.ccu.phone.data.Computers
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowDialog
import org.robolectric.shadows.ShadowToast
import java.security.Provider
import java.security.Security

/** What a touch does on the computers screen while another app draws over it, which only Android 9 to 11 let it do. */
@RunWith(RobolectricTestRunner::class)
@Config(application = CcuApp::class, qualifiers = "w390dp-h800dp-420dpi")
class ComputersActivityTest {
    @get:Rule val compose = createEmptyComposeRule()

    private val app = ApplicationProvider.getApplicationContext<CcuApp>()
    private val desk = Computer("a", "Desk", "100.101.2.3", 8834, "ab".repeat(32), "pc_a", "dev_a")
    private lateinit var screen: ComputersActivity

    /** Removing a computer deletes its keys, and there is no Android Keystore here. An empty store will do. */
    private val keystore = object : Provider("AndroidKeyStore", 1.0, "empty") {
        init { put("KeyStore.AndroidKeyStore", Security.getProvider("SUN").getService("KeyStore", "JKS").className) }
    }

    @Before fun open() {
        Security.addProvider(keystore)
        shadowOf(app).grantPermissions(Manifest.permission.HIDE_OVERLAY_WINDOWS)
        app.store.update { Computers(listOf(desk, desk.copy(key = "b", label = "Laptop", computer = "pc_b")), "a", pings = false) }
        ActivityScenario.launch(ComputersActivity::class.java).onActivity { screen = it }
    }

    @After fun close() = Security.removeProvider(keystore.name)

    private val covered = listOf(MotionEvent.FLAG_WINDOW_IS_OBSCURED, 0x2) // all of the screen, or a part of it
    private val inDialog = hasAnyAncestor(isDialog())
    private val stop = hasText("Stop everything")
    private val laptop = isSelectable() and hasText("Laptop", substring = true)
    private val remove = hasText("Remove") and hasClickAction()

    private fun node(what: SemanticsMatcher) = compose.onAllNodes(what)[0]
    private fun dialogs() = compose.onAllNodes(isDialog()).fetchSemanticsNodes().size

    /** A finger on the window itself, the way Android sends it. It ends where it began, or [up] from there. */
    private fun touch(what: SemanticsMatcher, flags: Int, up: Float = 0f, window: View = screen.window.decorView) {
        val at = node(what).fetchSemanticsNode().boundsInWindow.center
        val start = SystemClock.uptimeMillis()
        fun send(action: Int, after: Long, to: Offset) = compose.runOnUiThread {
            val finger = arrayOf(MotionEvent.PointerProperties().apply { id = 0; toolType = MotionEvent.TOOL_TYPE_FINGER })
            val place = arrayOf(MotionEvent.PointerCoords().apply { x = to.x; y = to.y; pressure = 1f; size = 1f })
            window.dispatchTouchEvent(MotionEvent.obtain(start, start + after, action, 1, finger, place, 0, 0, 1f, 1f, 0, 0, 0, flags))
        }
        send(MotionEvent.ACTION_DOWN, 0, at)
        if (up != 0f) for (i in 1..10) send(MotionEvent.ACTION_MOVE, i * 16L, at.copy(y = at.y - up * i / 10))
        send(MotionEvent.ACTION_UP, 200, at.copy(y = at.y - up))
        compose.waitForIdle()
    }

    private fun touchDialog(flags: Int) = touch(remove and inDialog, flags, window = ShadowDialog.getLatestDialog().window!!.decorView)

    private fun told() = ShadowToast.getTextOfLatestToast().also { ShadowToast.reset() }

    @Test fun `stop everything always works`() {
        node(stop).performScrollTo()
        for (flags in covered + 0) {
            touch(stop, flags)
            assertEquals("$flags", StopActivity::class.java.name, shadowOf(screen).nextStartedActivity?.component?.className)
        }
        assertEquals(null, ShadowToast.getLatestToast())
    }

    @Test fun `a covered touch doesn't switch to another computer`() {
        for (flags in covered) {
            touch(laptop, flags)
            assertEquals("$flags", "a", app.store.computers.value.activeKey)
            assertEquals("Another app is drawing over this screen. Close it first.", told())
        }
        touch(laptop, 0)
        assertEquals("b", app.store.computers.value.activeKey)
    }

    @Test fun `a covered touch doesn't remove a computer`() {
        for (flags in covered) {
            touch(remove, flags)
            assertEquals("$flags", 0, dialogs())
            assertEquals("Another app is drawing over this screen. Close it first.", told())
        }
        touch(remove, 0)
        compose.onNodeWithText("Remove Desk?").assertExists()
        assertTrue(ShadowDialog.getLatestDialog().window!!.attributes.flags and WindowManager.LayoutParams.FLAG_SECURE != 0)
        for (flags in covered) {
            touchDialog(flags)
            assertEquals("$flags", listOf("a", "b"), app.store.computers.value.list.map { it.key })
            assertEquals("Another app is drawing over this screen. Close it first.", told())
        }
        touchDialog(0)
        assertEquals(listOf("b"), app.store.computers.value.list.map { it.key })
        assertEquals(0, dialogs())
    }

    @Test fun `a covered touch doesn't keep requests from ringing`() {
        app.store.update { it.copy(pings = true) }
        node(isToggleable()).performScrollTo()
        for (flags in covered) {
            touch(isToggleable(), flags)
            assertTrue("$flags", app.store.computers.value.pings)
            assertEquals("Another app is drawing over this screen. Close it first.", told())
        }
        touch(isToggleable(), 0)
        assertFalse(app.store.computers.value.pings)
    }

    /** Otherwise nobody with a screen dimmer gets from the list to the button below it. */
    @Test fun `a covered finger can still scroll the list`() {
        fun top() = compose.onNodeWithText("Computers").fetchSemanticsNode().positionInRoot.y
        val before = top()
        touch(laptop, covered.first(), up = 400f)
        assertTrue("$before ${top()}", top() < before - 100)
        assertEquals("a", app.store.computers.value.activeKey)
    }
}
