package dev.ccu.phone.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.os.Bundle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.ClipOp
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import dev.ccu.phone.CcuApp
import dev.ccu.phone.bg.Link
import dev.ccu.phone.bg.PingService
import dev.ccu.phone.data.Computer
import dev.ccu.phone.web.UiBridge
import dev.ccu.phone.web.WebUi

class MainActivity : SecureActivity(ignoreCovered = false) {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { CcuTheme { Main() } }
    }

    override fun onStart() {
        super.onStart()
        val app = CcuApp.of(this)
        app.link.hold(HOLD)
        app.link.retryIfDown()
        PingService.sync(this)
    }

    override fun onStop() {
        CcuApp.of(this).link.release(HOLD)
        super.onStop()
    }

    @Composable
    private fun Main() {
        val app = CcuApp.of(this)
        val computers by app.store.computers.collectAsStateWithLifecycle()
        val status by app.link.status.collectAsStateWithLifecycle()
        val active = computers.active
        if (active == null) {
            Welcome { open(PairActivity::class.java) }
            return
        }
        // The page goes down to the edge of the screen and keeps its own buttons above the system's bar.
        // So its bottom bar and what slides up over it end where the screen ends. Only the keyboard makes it shorter.
        var web by remember { mutableStateOf<WebUi?>(null) }
        var dim by remember { mutableStateOf(false) }
        val dark by animateColorAsState(if (dim) SCRIM else Color.Transparent, tween(200), label = "dim")
        val safe = WindowInsets.safeDrawing
        Column(Modifier.fillMaxSize().background(palette.wall).windowInsetsPadding(WindowInsets.ime)
            .drawWithContent {
                drawContent()
                // Everything but the page, which goes dark by itself. On its side the phone has room left and right of it too.
                val left = safe.getLeft(this, layoutDirection).toFloat()
                clipRect(left, size.height - (web?.height ?: 0), left + (web?.width ?: 0), size.height, ClipOp.Difference) { drawRect(dark) }
            }
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal))) {
            // What a press next to a panel does: it closes the panel.
            ComputerBar(active.label, status) { if (dim && web?.canGoBack() == true) web?.goBack() else open(ComputersActivity::class.java) }
            if (WebUi.supported()) key(active.key) {
                Web(app, active, status, web, made = { web = it; dim = false }, gone = { if (web === it) { web = null; dim = false } }) { runOnUiThread { dim = it } }
            } else OldWebView()
        }
    }

    @Composable
    private fun Web(app: CcuApp, computer: Computer, status: Link.Status, web: WebUi?,
                    made: (WebUi) -> Unit, gone: (WebUi) -> Unit, dim: (Boolean) -> Unit) {
        var crashes by remember { mutableIntStateOf(0) }
        val covered = with(LocalDensity.current) {
            (WindowInsets.navigationBars.getBottom(this) - WindowInsets.ime.getBottom(this)).coerceAtLeast(0) / density
        }
        var canGoBack by remember { mutableStateOf(false) }
        BackHandler(canGoBack) { web?.goBack() }
        LaunchedEffect(web) { app.link.changes.collect { web?.send(mapOf("type" to "changed")) } }
        LaunchedEffect(web, status) {
            // While it is still connecting there is nothing to report yet.
            if (status.connected || status.reason != null) {
                web?.send(mapOf("type" to "connection", "connected" to status.connected, "reason" to status.reason))
            }
        }
        key(crashes) {
            AndroidView({ context ->
                val bar = ViewCompat.getRootWindowInsets(window.decorView)?.getInsets(WindowInsetsCompat.Type.navigationBars())?.bottom ?: 0
                WebUi(context, lifecycleScope, UiBridge(app.api(computer)::call, ::open, ::copy, dim), bar / resources.displayMetrics.density) { crashes++ }.also { view ->
                    view.onHistory = { canGoBack = view.canGoBack() }
                    made(view)
                }
            }, Modifier.fillMaxSize(), update = { it.room = covered }, onRelease = { gone(it); it.destroy() })
        }
    }

    private fun open(screen: UiBridge.Screen) = runOnUiThread {
        when (screen) {
            is UiBridge.Screen.Approval -> startActivity(Intent(this, ApprovalActivity::class.java).putExtra(ApprovalActivity.ID, screen.id))
            UiBridge.Screen.SignIn -> open(SignInActivity::class.java)
            UiBridge.Screen.Pair -> open(PairActivity::class.java)
        }
    }

    private fun copy(text: String) = runOnUiThread {
        getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("ccu", text))
    }

    private fun open(activity: Class<*>) = startActivity(Intent(this, activity))

    private companion object {
        const val HOLD = "screen"

        /** As dark as what lies behind a panel in the page (`.sheet::backdrop`). */
        val SCRIM = Color(0x99080706)
    }
}

@Composable
fun Welcome(pair: () -> Unit) = Page {
    Emblem(Glyph.SHIELD, palette.you)
    Title("Your agents ask. You decide.")
    Body("ccu on your computer sends a request here when an AI agent wants to do something. You read it and approve it with your fingerprint, or you don't.")
    Body("It talks straight to your computer over Tailscale. Nothing goes through anyone else.", color = palette.soft)
    MainButton("Pair with a computer", pair, Modifier.fillMaxWidth())
}

/** Always native, so the page below can't fake which computer this is or whether it is connected. */
@Composable
fun ComputerBar(label: String, status: Link.Status, open: () -> Unit) {
    val (words, dot) = when {
        status.connected -> "Connected" to palette.ok
        status.reason == null -> "Connecting" to palette.faint
        else -> "Not connected" to palette.bad
    }
    Row(Modifier.fillMaxWidth().clickable(onClickLabel = "Computers and settings", role = Role.Button, onClick = open).semantics { stateDescription = words }
        .heightIn(min = 48.dp).padding(horizontal = 18.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.size(9.dp).background(dot, CircleShape))
        Text(label, Modifier.weight(1f), color = palette.soft, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelMedium)
        Text(if (status.connected) "Computers" else words, color = if (dot == palette.bad) dot else palette.soft, style = MaterialTheme.typography.labelMedium)
    }
}

@Composable
private fun OldWebView() = Page {
    Title("Update Android System WebView")
    Body("This phone's WebView is too old to show ccu safely. Update it in your app store, then open ccu again. Requests still ring, and you can still answer them from the notification.")
}
