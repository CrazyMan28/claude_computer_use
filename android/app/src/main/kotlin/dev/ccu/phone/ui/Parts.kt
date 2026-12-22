package dev.ccu.phone.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

enum class Signal(val angle: Float) { OFF(0f), ASK(-45f), ALLOW(-90f) }

/** The web UI's railway signal: arm level is off, halfway is ask, straight up is allow. Decorative; say it in words too. */
@Composable
fun SignalMark(signal: Signal, size: Dp, modifier: Modifier = Modifier, onFrame: Boolean = false) {
    val angle by animateFloatAsState(signal.angle, spring(dampingRatio = 0.65f), label = "arm")
    val lamp = if (onFrame) framePalette else palette // the frame is dark in both themes
    val arm = when (signal) { Signal.OFF -> lamp.red; Signal.ASK -> lamp.yellow; Signal.ALLOW -> lamp.green }
    val post = lamp.ink
    Canvas(modifier.size(size)) {
        val u = this.size.width / 24f
        val pivot = Offset(7 * u, 15 * u)
        drawLine(post, pivot, Offset(7 * u, 23 * u), 2.5f * u, StrokeCap.Butt)
        rotate(angle, pivot) {
            drawRoundRect(arm, Offset(7 * u, 12 * u), Size(14 * u, 6 * u), CornerRadius(u))
            drawLine(if (signal == Signal.ASK) Color(0xFF12254A) else Color.White, Offset(17 * u, 12.6f * u), Offset(17 * u, 17.4f * u), 2 * u)
        }
        drawCircle(post, 2.6f * u, pivot)
    }
}

/** A scrolling page with a readable width. */
@Composable
fun Page(content: @Composable ColumnScope.() -> Unit) {
    Box(Modifier.fillMaxSize().background(palette.wall), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.verticalScroll(rememberScrollState())
                .windowInsetsPadding(WindowInsets.safeDrawing.union(WindowInsets.ime))
                .widthIn(max = 620.dp).fillMaxWidth().padding(horizontal = 20.dp, vertical = 24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp), content = content)
    }
}

@Composable
fun Title(text: String) = Text(text, Modifier.semantics { heading() }, color = palette.ink, style = MaterialTheme.typography.headlineLarge)

@Composable
fun Heading(text: String) = Text(text, Modifier.padding(top = 12.dp).semantics { heading() }, color = palette.ink, style = MaterialTheme.typography.titleLarge)

@Composable
fun Body(text: String, modifier: Modifier = Modifier, color: Color = palette.ink) =
    Text(text, modifier, color = color, style = MaterialTheme.typography.bodyLarge)

/** Read out by TalkBack when it appears. */
@Composable
fun Problem(text: String) = Text(text, Modifier.semantics { liveRegion = LiveRegionMode.Assertive },
    color = palette.bad, style = MaterialTheme.typography.titleMedium)

private val ButtonPadding = PaddingValues(horizontal = 18.dp, vertical = 12.dp)

@Composable
fun MainButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, color: Color = palette.act, textColor: Color = palette.actText,
               disabledText: Color = palette.soft) =
    Button(onClick, modifier.heightIn(min = 52.dp), enabled, MaterialTheme.shapes.small, contentPadding = ButtonPadding,
        border = if (enabled) null else BorderStroke(2.dp, disabledText.copy(alpha = 0.45f)),
        colors = ButtonDefaults.buttonColors(color, textColor, Color.Transparent, disabledText)) {
        Text(text, textAlign = TextAlign.Center, style = MaterialTheme.typography.labelLarge)
    }

@Composable
fun QuietButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, color: Color = palette.ink) =
    OutlinedButton(onClick, modifier.heightIn(min = 52.dp), enabled, MaterialTheme.shapes.small, contentPadding = ButtonPadding,
        border = BorderStroke(2.dp, if (enabled) palette.edge else palette.well),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = color, disabledContentColor = palette.soft)) {
        Text(text, textAlign = TextAlign.Center, style = MaterialTheme.typography.labelLarge)
    }

/** A plate that something important sits on. */
@Composable
fun Plate(modifier: Modifier = Modifier, color: Color = palette.plate, content: @Composable ColumnScope.() -> Unit) =
    Column(modifier.fillMaxWidth().background(color, MaterialTheme.shapes.small).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp), content = content)

@Composable
fun SignalLine(signal: Signal, text: String) =
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        SignalMark(signal, 26.dp)
        Text(text, color = palette.ink, style = MaterialTheme.typography.titleMedium)
    }
