package dev.ccu.phone.bg

import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import android.content.pm.PackageManager
import androidx.test.core.app.ApplicationProvider
import dev.ccu.phone.core.RequestTracker
import dev.ccu.phone.core.Waiting
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(application = Application::class)
class NoticesTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private val manager = app.getSystemService(NotificationManager::class.java)
    private val notices = Notices(app)
    private val soon = System.currentTimeMillis() / 1000.0 + 60

    private fun ring(vararg w: Waiting) = notices.show(RequestTracker.Diff(w.toList(), emptyList()))
    private val shown get() = manager.activeNotifications.map { it.notification }

    @Test fun `a request rings with who and what, and can only be denied from there`() {
        ring(Waiting("req_1", "agent_start", "grok", soon))
        val n = shown.single()
        assertEquals("Grok wants to start an agent", n.extras.getString(Notification.EXTRA_TITLE))
        assertEquals(listOf("Read it", "Deny"), n.actions.map { it.title.toString() })
        assertEquals(Notification.VISIBILITY_PRIVATE, n.visibility)
        assertEquals("A request is waiting", n.publicVersion.extras.getString(Notification.EXTRA_TITLE))
        assertEquals(NotificationManager.IMPORTANCE_HIGH, manager.getNotificationChannel(n.channelId).importance)
        assertTrue(n.timeoutAfter in 1..60_000)
        assertTrue(n.contentIntent.isImmutable && n.actions.all { it.actionIntent.isImmutable })
    }

    @Test fun `odd names are made safe, and expired requests don't ring`() {
        ring(Waiting("req_1", "brand_new", "x\u202Ey\nz", soon), Waiting("req_2", "tool", "grok", soon - 100))
        assertEquals("x[U+202E]y z wants to do something new", shown.single().extras.getString(Notification.EXTRA_TITLE))
    }

    @Test fun `each request opens itself, and goes away when answered`() {
        ring(Waiting("a", "tool", "grok", soon), Waiting("b", "tool", "grok", soon))
        assertEquals(2, shown.map { it.contentIntent }.toSet().size)
        notices.show(RequestTracker.Diff(emptyList(), listOf("a")))
        assertEquals("b", manager.activeNotifications.single().tag)
    }

    @Test fun `the ongoing one is quiet and offers a stop`() {
        val n = notices.ongoing("Desk", Link.Status(false, "Can't reach your computer."))
        assertEquals("Not connected to Desk", n.extras.getString(Notification.EXTRA_TITLE))
        assertEquals(listOf("Stop everything"), n.actions.map { it.title.toString() })
        assertEquals(NotificationManager.IMPORTANCE_LOW, manager.getNotificationChannel(n.channelId).importance)
    }

    @Suppress("DEPRECATION")
    @Test fun `only the launcher is open to other apps, and nothing is backed up`() {
        val all = PackageManager.GET_ACTIVITIES or PackageManager.GET_SERVICES or PackageManager.GET_RECEIVERS or PackageManager.GET_PROVIDERS
        val p = app.packageManager.getPackageInfo(app.packageName, all)
        val open = listOfNotNull(p.activities, p.services, p.receivers, p.providers).flatMap { it.toList() }.filter { it.exported }.map { it.name }
        assertEquals(listOf("dev.ccu.phone.ui.MainActivity"), open)
        assertFalse(p.applicationInfo!!.flags and android.content.pm.ApplicationInfo.FLAG_ALLOW_BACKUP != 0)
        assertFalse(p.applicationInfo!!.flags and android.content.pm.ApplicationInfo.FLAG_USES_CLEARTEXT_TRAFFIC != 0)
    }
}
