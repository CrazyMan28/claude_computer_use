package dev.ccu.phone

import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.webkit.WebView
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.ccu.phone.data.Computer
import dev.ccu.phone.data.Computers
import dev.ccu.phone.ui.MainActivity
import org.json.JSONObject
import org.json.JSONTokener
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** On a real Android system, because only there a page has a height. The app shows a computer that isn't there. */
@RunWith(AndroidJUnit4::class)
class PageHeightTest {
    private val app get() = CcuApp.of(InstrumentationRegistry.getInstrumentation().targetContext)
    private var before = Computers()

    @Before fun pretendToBePaired() {
        before = app.store.computers.value
        app.store.update { Computers().add(Computer("test", "Desk", "100.64.0.1", 8834, "ab".repeat(32), "pc_test", "dev_test")).copy(pings = false) }
    }

    @After fun undo() = app.store.update { before }

    @Test fun theBottomBarIsAtTheBottom() {
        ActivityScenario.launch(MainActivity::class.java).use { screen ->
            val page = waitFor("the page") { find(screen) }
            val at = waitFor("the bottom bar") {
                ask(page, """(() => { const d = document.querySelector('.dock'); return d && { bottom: d.getBoundingClientRect().bottom, page: innerHeight } })()""")
            }
            assertTrue("the page has a height", at.getDouble("page") > 300)
            assertEquals("the bar ends where the page ends", at.getDouble("page"), at.getDouble("bottom"), 1.0)
        }
    }

    @Test fun thePageReachesTheEdgeAndKnowsHowMuchOfItIsCovered() {
        ActivityScenario.launch(MainActivity::class.java).use { screen ->
            val page = waitFor("the page") { find(screen) }
            var edge = 0
            var covered = 0f
            screen.onActivity {
                val at = IntArray(2).also(page::getLocationInWindow)
                edge = it.window.decorView.height - at[1] - page.height
                covered = it.window.decorView.rootWindowInsets.getInsets(WindowInsets.Type.systemBars()).bottom / it.resources.displayMetrics.density
            }
            assertEquals("nothing is left free under the page", 0, edge)
            assertTrue("this system has a bar at the bottom", covered > 0)
            val free = waitFor("the room for the system's bar") {
                ask(page, """(() => { const a = document.querySelector('.dock a'); return a && getComputedStyle(document.documentElement).getPropertyValue('--room') &&
                    { under: innerHeight - a.getBoundingClientRect().bottom } })()""")
            }.getDouble("under")
            assertTrue("the buttons ($free above the edge) are not under the system's bar ($covered)", free >= covered)
        }
    }

    @Test fun partsMeasuredByTheScreenHaveASize() {
        ActivityScenario.launch(MainActivity::class.java).use { screen ->
            val page = waitFor("the page") { find(screen) }
            val at = waitFor("the measure") {
                ask(page, """(() => { const d = document.createElement('div'); d.style.cssText = 'position:fixed;height:100vh'; document.body.append(d);
                    const h = d.offsetHeight; d.remove(); return { full: h, page: innerHeight } })()""")
            }
            assertEquals("100vh is the height of the page", at.getDouble("page"), at.getDouble("full"), 1.0)
        }
    }

    private fun find(screen: ActivityScenario<MainActivity>): WebView? {
        var found: WebView? = null
        screen.onActivity { found = web(it.window.decorView) }
        return found
    }

    private fun web(v: View): WebView? = v as? WebView ?: (v as? ViewGroup)?.let { g -> (0 until g.childCount).firstNotNullOfOrNull { web(g.getChildAt(it)) } }

    private fun ask(page: WebView, js: String): JSONObject? {
        val done = CountDownLatch(1)
        var answer: String? = null
        page.post { page.evaluateJavascript("JSON.stringify($js)") { answer = it; done.countDown() } }
        done.await(5, TimeUnit.SECONDS)
        return (answer?.let { JSONTokener(it).nextValue() } as? String)?.takeIf { it != "null" }?.let(::JSONObject)
    }

    private fun <T : Any> waitFor(what: String, get: () -> T?): T {
        val end = System.nanoTime() + TimeUnit.SECONDS.toNanos(20)
        while (System.nanoTime() < end) get()?.let { return it } ?: Thread.sleep(100)
        throw AssertionError("$what did not show up")
    }
}
