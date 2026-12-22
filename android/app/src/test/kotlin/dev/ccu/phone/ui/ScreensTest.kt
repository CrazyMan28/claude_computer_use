package dev.ccu.phone.ui

import android.content.ComponentName
import android.graphics.Bitmap
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.compose.ui.unit.Density
import androidx.core.view.drawToBitmap
import androidx.test.core.app.ApplicationProvider
import dev.ccu.phone.bg.Link
import dev.ccu.phone.core.ApprovalRequest
import dev.ccu.phone.core.Json
import dev.ccu.phone.core.PairingLink
import dev.ccu.phone.data.Computer
import dev.ccu.phone.data.Computers
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.RuleChain
import org.junit.rules.TestRule
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File

/** The native screens. Each test also leaves a picture in build/shots to look at. */
@RunWith(RobolectricTestRunner::class)
@Config(application = android.app.Application::class, qualifiers = "w390dp-h800dp-420dpi")
class ScreensTest {
    private val compose = createAndroidComposeRule<ComponentActivity>()

    @get:Rule val rules: RuleChain = RuleChain.outerRule(TestRule { base, _ ->
        object : org.junit.runners.model.Statement() {
            override fun evaluate() {
                val app = ApplicationProvider.getApplicationContext<android.app.Application>()
                shadowOf(app.packageManager).addActivityIfNotPresent(ComponentName(app, ComponentActivity::class.java))
                base.evaluate()
            }
        }
    }).around(compose)

    private val long = "Fix the failing login test, then run the whole suite.\n" + (1..60).joinToString("\n") { "$it. Check file number $it and explain what changed." }

    private fun request(kind: String = "agent_start", message: String = "Fix the login test", limits: Map<String, Any?> = mapOf("minutes" to 30), target: String = "claude", actor: String = "grok") =
        ApprovalRequest.parse(Json.write(mapOf("v" to 1, "computer" to "pc_x", "id" to "req_1", "nonce" to "n0nce", "policy_revision" to "ab12",
            "kind" to kind, "actor" to actor, "target" to target, "project" to "music-app", "message" to message, "limits" to limits,
            "created" to 1000.0, "expires" to 1600.0)).toByteArray(), "pc_x", "req_1", 1100.0)

    private fun show(name: String, dark: Boolean = false, font: Float = 1f, content: @Composable () -> Unit) {
        compose.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, font)) { CcuTheme(dark, content) }
        }
        shot(name)
    }

    private fun shot(name: String) {
        compose.waitForIdle()
        val bitmap = compose.activity.findViewById<View>(android.R.id.content).drawToBitmap()
        File(System.getProperty("ccu.shots")!!).apply { mkdirs() }.resolve("$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 90, it) }
    }

    private fun approval(name: String, state: ApprovalState, on: ApprovalActions = ApprovalActions(), dark: Boolean = false, font: Float = 1f) =
        show(name, dark, font) { ApprovalScreen(state, 1100.0, on) }

    private val approve get() = compose.onNodeWithText("Approve")

    @Test fun `approve opens only after scrolling to the end of a long message`() {
        var approved = 0
        approval("approve-long", ApprovalState.Ready(request(message = long), "Desk"), ApprovalActions(approve = { approved++ }))
        approve.assertIsNotEnabled().performClick()
        compose.onNodeWithTag("request").performTouchInput { swipeUp() }
        compose.waitForIdle()
        approve.assertIsNotEnabled()
        repeat(12) { compose.onNodeWithTag("request").performTouchInput { swipeUp() } }
        approve.assertIsEnabled()
        shot("approve-long-end")
        assertEquals(0, approved)
        approve.performClick()
        assertEquals(1, approved)
    }

    @Test fun `deny never waits for reading`() {
        var denied = 0
        approval("approve-dark", ApprovalState.Ready(request(message = long), "Desk"), ApprovalActions(deny = { denied++ }), dark = true)
        compose.onNodeWithText("Deny").assertIsEnabled().performClick()
        assertEquals(1, denied)
    }

    @Test fun `time running out turns both answers off`() {
        var now by mutableDoubleStateOf(1100.0)
        compose.setContent { CcuTheme(false) { ApprovalScreen(ApprovalState.Ready(request(message = "ok"), "Desk"), now, ApprovalActions()) } }
        repeat(4) { compose.onNodeWithTag("request").performTouchInput { swipeUp() } }
        approve.assertIsEnabled()
        compose.onNodeWithText("8:20 left").assertExists()
        now = 1600.0
        compose.waitForIdle()
        approve.assertIsNotEnabled()
        compose.onNodeWithText("Deny").assertIsNotEnabled()
        compose.onNodeWithText("It ran out of time").assertExists()
    }

    @Test fun `a Grok sign-in can't be approved before its code is typed in`() {
        approval("approve-signin", ApprovalState.Ready(request("grok_sign_in", actor = "internet"), "Desk", needsCode = true))
        repeat(4) { compose.onNodeWithTag("request").performTouchInput { swipeUp() } }
        approve.assertDoesNotExist()
        compose.onNodeWithText("Enter Grok's code").assertIsEnabled()
        compose.onNodeWithText("Someone on the internet wants to sign in as Grok").assertExists()
    }

    @Test fun `hidden characters and dangerous kinds stand out`() {
        approval("approve-control", ApprovalState.Ready(request("screen_on", "Let Grok click\u202E and type\u200B for 15 minutes", mapOf("level" to "control", "minutes" to 15), "screen"), "Desk"))
        compose.onNodeWithText("This is close to full control").assertExists()
        compose.onNodeWithText("Let Grok click[U+202E] and type[U+200B] for 15 minutes").assertExists()
        compose.onNodeWithText("This message has hidden characters. They are marked in yellow.").assertExists()
    }

    @Test fun `a change that weakens protection says so in red, once for each reason`() {
        approval("approve-reduced", ApprovalState.Ready(request("change", "Reduced protection: let agents run under your own account\nLet claude-code start and text codex-1 WITHOUT asking you", emptyMap(), "2 changes", "desktop"), "Desk"))
        compose.onNodeWithText("This takes a protection away").assertExists()
        compose.onNodeWithText("This will run without asking you").assertExists()
        compose.onNodeWithText("Technical details").assertExists()
        compose.onNodeWithText("Nonce").assertDoesNotExist()
    }

    @Test fun `large text still leaves both answers on screen`() {
        approval("approve-large-font", ApprovalState.Ready(request(message = long), "Desk"), font = 2f)
        compose.onNodeWithText("Deny").assertIsEnabled()
        approve.assertExists()
    }

    @Test fun `a request that can't be shown has no approve button`() {
        approval("unreadable", ApprovalState.Unreadable("This request has a part this app doesn't know: extra. Update the app."))
        approve.assertDoesNotExist()
        compose.onNodeWithText("Deny").assertIsEnabled()
    }

    @Test fun `trouble with the fingerprint is explained with a way out`() {
        var fixed: Fix? = null
        approval("trouble", ApprovalState.Ready(request(), "Desk", trouble = Trouble("Approving needs a fingerprint or a strong face unlock, and none is set up on this phone.", Fix.FINGERPRINT)),
            ApprovalActions(fix = { fixed = it }))
        compose.onNodeWithText("Set up a fingerprint").performClick()
        assertEquals(Fix.FINGERPRINT, fixed)
    }

    @Test fun `other screens`() {
        val pc = Computer("a", "Desk", "100.101.2.3", 8834, "ab".repeat(32), "pc_a", "dev_a")
        show("computers") {
            ComputersScreen(Computers(listOf(pc, pc.copy(key = "b", label = "Laptop", computer = "pc_b")), "a"), Link.Status(true), {}, {}, {}, {}, {}, {}, {})
        }
        compose.onNode(hasText("Stop everything")).performScrollTo().assertIsEnabled()
    }

    @Test fun welcome() = show("welcome") { Welcome {} }

    @Test fun `welcome dark`() = show("welcome-dark", dark = true) { Welcome {} }

    @Test fun `sign in`() {
        var sent = ""
        show("signin") { SignInScreen(SignInState(problem = "That code is wrong or too old."), { sent = it }, {}) }
        compose.onNodeWithText("Continue").assertIsNotEnabled()
        compose.onNodeWithText("Enter Grok's code").assertExists()
    }

    @Test fun `stop needs a second tap`() {
        var stopped = 0
        show("stop", dark = true) { StopScreen(StopState(), { stopped++ }, {}) }
        assertEquals(0, stopped)
        compose.onNodeWithText("Stop everything now").performClick()
        assertEquals(1, stopped)
    }

    @Test fun `pairing asks before it connects`() {
        var paired = 0
        show("pair-check") {
            PairScreen(PairState.Check(PairingLink("100.101.2.3", 8834, "ab12".repeat(16), "c".repeat(32), "pc_x")), {}, {}, {}, { _, _ -> paired++ }, {})
        }
        assertEquals(0, paired)
        compose.onNodeWithText("Pair").performScrollTo().performClick()
        assertEquals(1, paired)
    }

    @Test fun `the other phone's key is shown`() {
        show("pair-other") { PairScreen(PairState.Other("ba7816bf"), {}, {}, {}, { _, _ -> }, {}) }
        compose.onNodeWithText("ba7816bf").assertExists()
    }

    @Test fun `computer bar`() = show("bar") { ComputerBar("Desk", Link.Status(true)) {} }
}
