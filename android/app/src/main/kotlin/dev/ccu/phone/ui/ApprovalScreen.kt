package dev.ccu.phone.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import dev.ccu.phone.core.ApprovalRequest
import dev.ccu.phone.core.Json
import dev.ccu.phone.core.Kind
import dev.ccu.phone.core.Names
import dev.ccu.phone.core.ReadGate
import dev.ccu.phone.core.VisibleText
import dev.ccu.phone.core.Warning
import java.text.DateFormat
import java.util.Date

/** Something the owner can do about a problem. */
enum class Fix(val label: String) { FINGERPRINT("Set up a fingerprint"), PAIR("Pair again") }

data class Trouble(val text: String, val fix: Fix? = null)

sealed interface ApprovalState {
    data object Loading : ApprovalState
    data class Failed(val trouble: Trouble) : ApprovalState

    /** [needsCode]: a Grok sign-in whose browser code hasn't been typed in on this phone yet. */
    data class Ready(val request: ApprovalRequest, val computer: String, val needsCode: Boolean = false,
                     val busy: Boolean = false, val trouble: Trouble? = null) : ApprovalState

    data class Unreadable(val why: String, val busy: Boolean = false, val trouble: Trouble? = null) : ApprovalState
    data class Over(val outcome: String?) : ApprovalState
}

class ApprovalActions(
    val approve: () -> Unit = {}, val deny: () -> Unit = {}, val enterCode: () -> Unit = {},
    val retry: () -> Unit = {}, val close: () -> Unit = {}, val fix: (Fix) -> Unit = {},
)

@Composable
fun ApprovalScreen(state: ApprovalState, now: Double, on: ApprovalActions) {
    when (state) {
        ApprovalState.Loading -> Page { Title("Getting the request"); Body("Reading it straight from your computer.", color = palette.soft) }
        is ApprovalState.Failed -> Page {
            Title("Can't show the request")
            Problem(state.trouble.text)
            state.trouble.fix?.let { MainButton(it.label, { on.fix(it) }, Modifier.fillMaxWidth()) }
            MainButton("Try again", on.retry, Modifier.fillMaxWidth())
            QuietButton("Close", on.close, Modifier.fillMaxWidth())
        }
        is ApprovalState.Unreadable -> Page {
            Title("This can't be approved")
            Body(state.why)
            Body("Nothing happens unless you approve it. Deny it, or leave it to run out.", color = palette.soft)
            state.trouble?.let { Problem(it.text) }
            MainButton("Deny", on.deny, Modifier.fillMaxWidth(), enabled = !state.busy)
            QuietButton("Close", on.close, Modifier.fillMaxWidth())
        }
        is ApprovalState.Over -> Over(state.outcome, on.close)
        is ApprovalState.Ready -> Request(state, now, on)
    }
}

@Composable
private fun Over(outcome: String?, close: () -> Unit) = Page {
    val (signal, title, text) = when (outcome) {
        "approved" -> Triple(Signal.ALLOW, "Approved", "Your computer has your signature.")
        "denied" -> Triple(Signal.OFF, "Denied", "Nothing was allowed.")
        "expired" -> Triple(Signal.OFF, "It ran out of time", "Nothing was allowed. The agent can ask again.")
        "voided" -> Triple(Signal.OFF, "It was cancelled", "Permissions changed or everything was stopped, so nothing was allowed.")
        else -> Triple(Signal.OFF, "No longer waiting", "Your computer isn't waiting for an answer to this any more.")
    }
    SignalMark(signal, 72.dp)
    Title(title)
    Body(text)
    MainButton("Close", close, Modifier.fillMaxWidth())
}

@Composable
private fun Request(state: ApprovalState.Ready, now: Double, on: ApprovalActions) {
    val r = state.request
    val scroll = rememberScrollState()
    var read by remember(r) { mutableStateOf(false) }
    LaunchedEffect(r) {
        val gate = ReadGate()
        snapshotFlow { Triple(scroll.value, scroll.maxValue, scroll.viewportSize) }.collect { (at, max, height) ->
            if (gate.update(at, max, height)) read = true
        }
    }
    Column(Modifier.fillMaxSize().background(palette.wall), horizontalAlignment = Alignment.CenterHorizontally) {
        Column(
            Modifier.weight(1f).testTag("request").verticalScroll(scroll)
                .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal))
                .widthIn(max = 620.dp).fillMaxWidth().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Title(Names.request(r.actor, r.kind))
            r.warnings.forEach { WarningPlate(it) }
            Facts(r, state.computer)
            Message(r.message)
            Details(r)
        }
        AnswerBar(state, now, read, on)
    }
}

@Composable
private fun WarningPlate(w: Warning) {
    val (title, text) = when (w) {
        Warning.SCREEN_CONTROL -> "This is close to full control" to
            "It can click and type on your computer while this is on. That is almost the same as sitting at your keyboard. Only approve it if you just asked for it."
        Warning.REMOTE -> "This opens a door from the internet" to
            "ccu's public address goes online so Grok can reach it. Only approve it if you just asked for it."
        Warning.PHONE -> "That phone could approve everything" to
            "It would have the same power as this one. Check that the key shown below matches the one on the other phone."
        Warning.REDUCED -> "This takes a protection away" to
            "Agents would run under your own account. One that goes wrong could read or change anything you can, and ccu itself. Only approve it if you just asked for it."
        Warning.WITHOUT_ASKING -> "This will run without asking you" to
            "Your phone won't ring for it any more. Read the full message below, and only approve it if you just chose this."
    }
    Column(Modifier.fillMaxWidth().background(palette.stop, MaterialTheme.shapes.small).padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, Modifier.semantics { heading() }, color = Color.White, style = MaterialTheme.typography.titleLarge)
        Text(text, color = Color.White, style = MaterialTheme.typography.bodyLarge)
    }
}

@Composable
private fun Facts(r: ApprovalRequest, computer: String) = Plate {
    Fact("From", r.actor)
    Fact(when (r.kind) {
        Kind.TOOL -> "Tool"
        Kind.CHANGE -> "Change"
        Kind.PAIR_PHONE, Kind.REMOVE_PHONE -> "Phone"
        Kind.GROK_SIGN_IN, Kind.REMOTE_ON, Kind.SCREEN_ON -> "For"
        else -> "Agent"
    }, r.target)
    if (r.project.isNotEmpty()) Fact("Project", r.project)
    r.limits.forEach { (k, v) -> Fact(k, v as? String ?: Json.write(v)) }
    Fact("On", computer)
}

@Composable
private fun Message(message: String) {
    val hidden = remember(message) { VisibleText.pieces(message).any { it.hidden } }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Heading("Full message")
        if (hidden) Notice("This message has hidden characters. They are marked in yellow.")
        if (remember(message) { VisibleText.hasRightToLeft(message) }) {
            Notice("This message has right-to-left letters, so parts of it may show in a different order than they are stored.")
        }
        Plate {
            if (message.isEmpty()) Body("(empty)", color = palette.soft)
            else Shown(message, MessageStyle, Modifier.testTag("message"))
        }
    }
}

@Composable
private fun Details(r: ApprovalRequest) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    Heading("Technical details")
    val time = remember { DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.MEDIUM) }
    Fact("Kind", r.kind.wire)
    Fact("Asked", time.format(Date((r.created * 1000).toLong())))
    Fact("Runs out", time.format(Date((r.expires * 1000).toLong())))
    Fact("Request", r.id)
    Fact("Computer", r.computer)
    Fact("Permissions version", r.policyRevision)
    Fact("One-time number", r.nonce)
}

@Composable
private fun Notice(text: String) = Text(text,
    Modifier.fillMaxWidth().background(palette.asked, MaterialTheme.shapes.small).padding(12.dp),
    color = palette.askedText, style = MaterialTheme.typography.titleMedium)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Fact(name: String, value: String) = FlowRow(Modifier.semantics(mergeDescendants = true) {}, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
    Text(VisibleText.plain(name).replaceFirstChar(Char::uppercase), color = palette.soft, style = MaterialTheme.typography.bodyLarge)
    Shown(value, MaterialTheme.typography.bodyLarge.copy(fontWeight = FontWeight.SemiBold))
}

/** Text from outside: hidden characters are spelled out, and it always starts from the left. */
@Composable
private fun Shown(text: String, style: TextStyle, modifier: Modifier = Modifier) {
    val mark = SpanStyle(color = palette.askedText, background = palette.asked, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
    val shown = remember(text, mark) {
        buildAnnotatedString {
            for (p in VisibleText.pieces(text)) if (p.hidden) withStyle(mark) { append(p.text) } else append(p.text)
        }
    }
    Text(shown, modifier, color = palette.ink, style = style.copy(textDirection = TextDirection.Ltr))
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AnswerBar(state: ApprovalState.Ready, now: Double, read: Boolean, on: ApprovalActions) {
    val left = state.request.expires - now
    Column(
        Modifier.fillMaxWidth().background(palette.frame)
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom + WindowInsetsSides.Horizontal))
            .padding(horizontal = 20.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        state.trouble?.let {
            Text(it.text, color = framePalette.bad, style = MaterialTheme.typography.titleMedium)
            it.fix?.let { fix -> QuietButton(fix.label, { on.fix(fix) }, color = palette.frameText) }
        }
        val hint = when {
            left <= 0 -> "It ran out of time"
            state.needsCode -> "Type in the code from your browser first"
            !read -> "Scroll to the end to approve"
            else -> null
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            if (left > 0) Text("%d:%02d left".format(left.toInt() / 60, left.toInt() % 60),
                Modifier.semantics { contentDescription = spokenTime(left) }, color = palette.frameText, style = MaterialTheme.typography.titleMedium)
            hint?.let { Text(it, color = palette.frameSoft, style = MaterialTheme.typography.bodyLarge) }
        }
        FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            QuietButton("Deny", on.deny, Modifier.weight(1f).widthIn(min = 120.dp), enabled = !state.busy && left > 0, color = palette.frameText)
            if (state.needsCode) {
                MainButton("Enter Grok's code", on.enterCode, Modifier.weight(1.6f).widthIn(min = 160.dp), enabled = !state.busy && left > 0,
                    color = palette.frameText, textColor = palette.frame, disabledText = palette.frameSoft)
            } else {
                MainButton(if (state.busy) "Working" else "Approve", on.approve, Modifier.weight(1.6f).widthIn(min = 160.dp),
                    enabled = read && !state.busy && left > 0, color = palette.frameText, textColor = palette.frame, disabledText = palette.frameSoft)
            }
        }
    }
}

private fun spokenTime(left: Double): String {
    val m = left.toInt() / 60
    return if (m > 0) "About $m ${if (m == 1) "minute" else "minutes"} left" else "Less than a minute left"
}
