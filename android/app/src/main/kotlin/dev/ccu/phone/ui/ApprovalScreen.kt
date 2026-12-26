package dev.ccu.phone.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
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
    val (title, text) = when (outcome) {
        "approved" -> "Approved" to "Your computer has your signature."
        "denied" -> "Denied" to "Nothing was allowed."
        "expired" -> "It ran out of time" to "Nothing was allowed. The agent can ask again."
        "voided" -> "It was cancelled" to "Permissions changed or everything was stopped, so nothing was allowed."
        else -> "No longer waiting" to "Your computer isn't waiting for an answer to this any more."
    }
    if (outcome == "approved") Emblem(Glyph.OK, palette.ok) else Emblem(Glyph.NO, palette.soft)
    Title(title)
    Body(text, color = palette.soft)
    MainButton("Close", close, Modifier.fillMaxWidth())
}

/** One card, as in the list it was opened from. Its middle scrolls, so the time and both answers stay in place. */
@Composable
private fun Request(state: ApprovalState.Ready, now: Double, on: ApprovalActions) {
    val r = state.request
    val left = r.expires - now
    val scroll = rememberScrollState()
    var read by remember(r) { mutableStateOf(false) }
    LaunchedEffect(r) {
        val gate = ReadGate()
        snapshotFlow { Triple(scroll.value, scroll.maxValue, scroll.viewportSize) }.collect { (at, max, height) ->
            if (gate.update(at, max, height)) read = true
        }
    }
    BoxWithConstraints(Modifier.fillMaxSize().background(palette.wall).windowInsetsPadding(WindowInsets.safeDrawing).padding(horizontal = 20.dp, vertical = 12.dp),
        contentAlignment = Alignment.TopCenter) {
        val corner = MaterialTheme.shapes.large
        val scrolls = Modifier.testTag("request").verticalScroll(scroll)
        // On its side with large text there would be nothing left to scroll in, so there the whole card does.
        val low = maxHeight < 300.dp * LocalDensity.current.fontScale
        Column((if (low) scrolls else Modifier).widthIn(max = 620.dp).fillMaxWidth()
            .background(palette.waiting, corner).border(1.dp, palette.you.copy(alpha = 0.34f), corner)
            .padding(start = 18.dp, top = 17.dp, end = 18.dp, bottom = 18.dp)) {
            FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(r.kind.label, color = palette.waitingSoft, style = MaterialTheme.typography.bodySmall)
                if (left > 0) Text("%d:%02d left".format(left.toInt() / 60, left.toInt() % 60),
                    Modifier.semantics { contentDescription = spokenTime(left) }, color = palette.you, style = MaterialTheme.typography.bodySmall)
            }
            HorizontalDivider(Modifier.padding(top = 9.dp), color = if (!low && scroll.canScrollBackward) palette.edge else Color.Transparent)
            Column((if (low) Modifier else Modifier.weight(1f, fill = false).then(scrolls)).padding(top = 4.dp, bottom = 14.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Text(Names.title(r, exact = true), Modifier.semantics { heading() }, color = palette.ink, style = MaterialTheme.typography.titleLarge)
                r.warnings.forEach { WarningPlate(it) }
                Message(r)
                Facts(r, state.computer)
                HorizontalDivider(color = palette.line)
                Details(r)
            }
            HorizontalDivider(Modifier.padding(bottom = 14.dp), color = if (!low && scroll.canScrollForward) palette.edge else Color.Transparent)
            Answers(state, left, read, on)
        }
    }
}

@Composable
private fun WarningPlate(w: Warning) {
    val (title, text) = when (w) {
        Warning.SCREEN_CONTROL -> "This is close to full control" to
            "It can click and type on your computer while this is on. That is almost the same as sitting at your keyboard. Only approve it if you just asked for it."
        Warning.REMOTE -> "This opens a door from the internet" to
            "ccu's public address goes online so Grok bot can reach it. Only approve it if you just asked for it."
        Warning.PHONE -> "That phone could approve everything" to
            "It would have the same power as this one. Compare the check code below with the one on the other phone. Approve only if they are the same."
        Warning.REDUCED -> "This takes a protection away" to
            "Agents would run under your own account. One that goes wrong could read or change anything you can, and ccu itself. Only approve it if you just asked for it."
        Warning.WITHOUT_ASKING -> "This will run without asking you" to
            "Your phone won't ring for it any more. Read the full message below, and only approve it if you just chose this."
        Warning.YOUR_WINDOW -> "This window can do what you can" to
            "You opened it yourself, so it works with your own rights, not in a separate copy. Whatever this message asks for, the window may do it as you."
        Warning.SETTINGS_FILE -> "This changes a settings file on your computer" to
            "The message below says which file and exactly what changes in it."
    }
    val color = if (w == Warning.YOUR_WINDOW || w == Warning.SETTINGS_FILE) palette.warn else palette.bad
    val corner = MaterialTheme.shapes.extraSmall
    Row(Modifier.fillMaxWidth().background(color.copy(alpha = 0.13f), corner).border(1.dp, color.copy(alpha = 0.5f), corner).padding(14.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Mark(Glyph.WARN, color, 20.dp)
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(title, Modifier.semantics { heading() }, color = color, style = MaterialTheme.typography.titleMedium)
            Text(text, color = palette.ink, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun Facts(r: ApprovalRequest, computer: String) = Column(verticalArrangement = Arrangement.spacedBy(7.dp)) {
    val between = r.kind == Kind.AGENT_MESSAGE
    // The plain words are this app's own. The name and run or window next to them are what the computer sent.
    // Nobody to answer is sent as an empty id.
    fun exact(name: String, id: String) = if (id !in r.limits || r.limits[id] == "") name else "$name, ${shown(r.limits[id])}"
    if (between) {
        Fact("From", Names.talker(r.actor, r.labels), exact(r.actor, "from"))
        Fact("To", Names.talker(r.target, r.labels), exact(r.target, "to"))
    } else {
        Fact("From", r.actor)
        Fact(when (r.kind) {
            Kind.TOOL, Kind.WINDOW_TOOL -> "Tool"
            Kind.CHANGE -> "Change"
            Kind.HOOK_ON, Kind.HOOK_OFF -> "Hook"
            Kind.PAIR_PHONE, Kind.REMOVE_PHONE -> "Phone"
            Kind.AGENT_ASK, Kind.GROK_SIGN_IN, Kind.REMOTE_ON, Kind.SCREEN_ON -> "For"
            else -> "Agent"
        }, r.target)
    }
    if (r.project.isNotEmpty()) Fact(if (r.kind == Kind.WINDOW_TOOL) "Folder" else "Project", r.project)
    for ((k, v) in r.limits) when {
        between && (k == "from" || k == "to") -> Unit // shown above
        k == "changes" && r.changes != null -> Unit // in the title
        // Those of the two sides are in the title.
        k == "labels" -> r.labels.filterKeys { it != r.actor && it != r.target }.takeIf { it.isNotEmpty() }?.let { Fact("Other names", Json.write(it)) }
        k == "minutes" -> Fact("Time limit", if (v == 1L) "1 minute" else "${shown(v)} minutes")
        k == "started_by" -> if (v is String && v.isNotEmpty()) Fact("Started by", Names.actor(v), v.takeIf { it != Names.actor(v) }) else Fact("Started by", Json.write(v))
        else -> Fact(k, shown(v))
    }
    Fact("Computer", computer)
}

private fun shown(limit: Any?): String = if (limit == emptyList<Any?>()) "none" else limit as? String ?: Json.write(limit)

@Composable
private fun Message(r: ApprovalRequest) = Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
    val message = r.message
    val marked = remember(message) { VisibleText.pieces(message).filter { it.hidden } }
    if (marked.any { !it.gap }) Notice("This message has hidden characters. They are marked in yellow.")
    if (marked.any { it.gap }) Notice("This message has long empty gaps. They are marked in yellow.")
    if (remember(message) { VisibleText.hasRightToLeft(message) }) {
        Notice("This message has right-to-left letters, so parts of it may show in a different order than they are stored.")
    }
    Text(Names.wrote(r, exact = true), color = palette.waitingSoft, style = MaterialTheme.typography.bodyMedium)
    // Whatever is in the box, nothing of it is drawn outside, so it can't be taken for the words around it.
    Box(Modifier.testTag("box").fillMaxWidth().clip(MaterialTheme.shapes.extraSmall).background(palette.well).padding(horizontal = 14.dp, vertical = 12.dp)) {
        when (r.kind) {
            Kind.TOOL, Kind.AGENT_ASK, Kind.WINDOW_TOOL, Kind.HOOK_ON, Kind.HOOK_OFF -> Words(message, MessageStyle)
            else -> Words(message, ProseStyle)
        }
    }
}

@Composable
private fun Words(message: String, style: TextStyle) =
    if (message.isEmpty()) Body("(empty)", color = palette.waitingSoft) else Shown(message, style, Modifier.testTag("message"))

@Composable
private fun Details(r: ApprovalRequest) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    Text("Technical details", Modifier.padding(bottom = 2.dp).semantics { heading() }, color = palette.waitingSoft, style = MaterialTheme.typography.labelMedium)
    val time = remember { DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.MEDIUM) }
    Detail("Kind", r.kind.wire)
    Detail("Asked", time.format(Date((r.created * 1000).toLong())))
    Detail("Runs out", time.format(Date((r.expires * 1000).toLong())))
    Detail("Request", r.id)
    Detail("Computer's id", r.computer)
    Detail("Permissions version", r.policyRevision)
    Detail("One-time number", r.nonce)
}

@Composable
private fun Notice(text: String) = Text(text,
    Modifier.fillMaxWidth().background(palette.warn.copy(alpha = 0.13f), MaterialTheme.shapes.extraSmall).padding(12.dp),
    color = palette.warn, style = MaterialTheme.typography.labelLarge)

/** [exact] is the name as it is written in the request, for when [value] puts it in plain words. */
@Composable
private fun Fact(name: String, value: String, exact: String? = null) = Line(name, 84.dp, MaterialTheme.typography.bodyMedium) {
    Shown(value, MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium))
    exact?.let { Shown(it, MessageStyle.copy(fontSize = 13.sp, lineHeight = 19.sp), color = palette.waitingSoft) }
}

@Composable
private fun Detail(name: String, value: String) {
    val small = MaterialTheme.typography.bodySmall.copy(fontSize = 13.sp, lineHeight = 19.sp)
    Line(name, 122.dp, small) { Shown(value, small, color = palette.waitingSoft) }
}

/** A name and its value next to each other, or one above the other when large text leaves no room. */
@Composable
private fun Line(name: String, width: Dp, style: TextStyle, value: @Composable () -> Unit) {
    val label = @Composable { m: Modifier ->
        Text(VisibleText.plain(name).replaceFirstChar(Char::uppercase), m, color = palette.waitingSoft, style = style)
    }
    val scale = LocalDensity.current.fontScale
    val whole = Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}
    if (scale > 1.3f) Column(whole) { label(Modifier); value() }
    else Row(whole, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        label(Modifier.width(width * scale.coerceAtLeast(1f)))
        Column(Modifier.weight(1f)) { value() }
    }
}

/** Text from outside: hidden characters are spelled out, and it always starts from the left. */
@Composable
private fun Shown(text: String, style: TextStyle, modifier: Modifier = Modifier, color: Color = palette.ink) {
    val shown = remember(text) {
        val mark = SpanStyle(color = palette.warn, background = palette.warn.copy(alpha = 0.2f), fontFamily = MessageStyle.fontFamily, fontWeight = FontWeight.Medium)
        buildAnnotatedString {
            for (p in VisibleText.pieces(text)) if (p.hidden) withStyle(mark) { append(p.text) } else append(p.text)
        }
    }
    Text(shown, modifier, color = color, style = style.copy(textDirection = TextDirection.Ltr))
}

@Composable
private fun Answers(state: ApprovalState.Ready, left: Double, read: Boolean, on: ApprovalActions) = Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
    state.trouble?.let {
        Problem(it.text)
        it.fix?.let { fix -> QuietButton(fix.label, { on.fix(fix) }, Modifier.fillMaxWidth()) }
    }
    when {
        left <= 0 -> "It ran out of time"
        state.needsCode -> "Type in the code from your browser first"
        !read -> "Scroll to the end to approve"
        else -> null
    }?.let { Text(it, color = palette.waitingSoft, style = MaterialTheme.typography.bodyMedium) }
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val half = Modifier.weight(1f).widthIn(min = 120.dp)
        QuietButton("Deny", on.deny, half, enabled = !state.busy && left > 0)
        if (state.needsCode) MainButton("Enter Grok's code", on.enterCode, half, enabled = !state.busy && left > 0, tone = Tone.YES)
        else MainButton(if (state.busy) "Working" else "Approve", on.approve, half, enabled = read && !state.busy && left > 0, tone = Tone.YES)
    }
}

private fun spokenTime(left: Double): String {
    val m = left.toInt() / 60
    return if (m > 0) "About $m ${if (m == 1) "minute" else "minutes"} left" else "Less than a minute left"
}
