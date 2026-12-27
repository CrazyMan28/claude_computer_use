package dev.ccu.phone.ui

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
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** Line drawings on a 20 by 20 grid, the same ones as in ui/. Decorative; say it in words too. */
enum class Glyph(val path: String) {
    OK("M10 3a7 7 0 1 0 0 14a7 7 0 1 0 0-14M6.7 10.4l2.3 2.3 4.3-5"),
    NO("M10 3a7 7 0 1 0 0 14a7 7 0 1 0 0-14M6.7 10h6.6"),
    WARN("M10 3.5l7 12.5H3zM10 8.2v3.6M10 13.8v.1"),
    SHIELD("M10 2.8l6 2.2v5c0 3.6-2.5 6.1-6 7.2-3.5-1.1-6-3.6-6-7.2V5zM7.5 10l1.9 1.9 3.3-3.9"),
    PHONE("M6 2.5h8v15H6zM9 15h2"),
}

@Composable
fun Mark(glyph: Glyph, color: Color, size: Dp, modifier: Modifier = Modifier, line: Float = 1.5f) {
    val path = remember(glyph) { PathParser().parsePathString(glyph.path).toPath() }
    Canvas(modifier.size(size)) {
        scale(this.size.width / 20f, Offset.Zero) {
            drawPath(path, color, style = Stroke(line, cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
    }
}

/** On top of a page. Moved left by the drawing's own margin, so it lines up with the text. */
@Composable
fun Emblem(glyph: Glyph, color: Color) = Mark(glyph, color, 56.dp, Modifier.offset(x = (-8).dp), 1f)

/** A scrolling page with a readable width. */
@Composable
fun Page(content: @Composable ColumnScope.() -> Unit) {
    // The room for the system's bars and the keyboard is outside of what scrolls: so nothing slides under the clock,
    // and the field that is being typed in comes into view.
    Box(Modifier.fillMaxSize().background(palette.wall).windowInsetsPadding(WindowInsets.safeDrawing.union(WindowInsets.ime)),
        contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.verticalScroll(rememberScrollState())
                .widthIn(max = 620.dp).fillMaxWidth().padding(start = 18.dp, top = 20.dp, end = 18.dp, bottom = 28.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp), content = content)
    }
}

@Composable
fun Title(text: String) = Text(text, Modifier.semantics { heading() }, color = palette.ink, style = MaterialTheme.typography.headlineLarge)

@Composable
fun Heading(text: String) = Text(text, Modifier.padding(top = 12.dp).semantics { heading() }, color = palette.ink, style = MaterialTheme.typography.titleMedium)

@Composable
fun Body(text: String, modifier: Modifier = Modifier, color: Color = palette.ink) =
    Text(text, modifier, color = color, style = MaterialTheme.typography.bodyLarge)

@Composable
fun Small(text: String) = Text(text, color = palette.soft, style = MaterialTheme.typography.bodySmall)

/** The web UI's switch. The row around it is what gets tapped and read out. */
@Composable
fun Toggle(on: Boolean) = Box(Modifier.size(42.dp, 26.dp).background(if (on) palette.ink else palette.raised, CircleShape).padding(3.dp),
    contentAlignment = if (on) Alignment.CenterEnd else Alignment.CenterStart) {
    Box(Modifier.size(20.dp).background(if (on) palette.wall else palette.soft, CircleShape))
}

/** Read out by TalkBack when it appears. */
@Composable
fun Problem(text: String) = Text(text, Modifier.semantics { liveRegion = LiveRegionMode.Assertive },
    color = palette.bad, style = MaterialTheme.typography.labelLarge)

/** What a button is for: [YES] is blue and answers a request, [STOP] ends something, [PLAIN] is the page's main step, [QUIET] any other. */
enum class Tone(val fill: Color, val text: Color) {
    YES(palette.you, palette.onYou), STOP(palette.stop, palette.onStop), PLAIN(palette.ink, palette.onInk), QUIET(Color.Transparent, palette.ink)
}

@Composable
fun MainButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, tone: Tone = Tone.PLAIN, color: Color = tone.text) =
    Button(onClick, modifier.heightIn(min = 48.dp).alpha(if (enabled) 1f else 0.45f), enabled, MaterialTheme.shapes.small,
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp), elevation = null,
        border = BorderStroke(1.dp, palette.edge).takeIf { tone == Tone.QUIET },
        colors = ButtonDefaults.buttonColors(tone.fill, color, tone.fill, color)) {
        Text(text, textAlign = TextAlign.Center, style = MaterialTheme.typography.labelLarge,
            fontWeight = if (tone == Tone.YES || tone == Tone.STOP) FontWeight.SemiBold else null)
    }

@Composable
fun QuietButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, color: Color = palette.ink) =
    MainButton(text, onClick, modifier, enabled, Tone.QUIET, color)

/** A card. */
@Composable
fun Plate(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) =
    Column(modifier.fillMaxWidth().background(palette.plate, MaterialTheme.shapes.medium).padding(horizontal = 20.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp), content = content)

@Composable
fun WarnLine(text: String) =
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Mark(Glyph.WARN, palette.warn, 20.dp)
        Text(text, Modifier.semantics { heading() }, color = palette.ink, style = MaterialTheme.typography.titleMedium)
    }

@Composable
fun Field(value: String, onChange: (String) -> Unit, label: String, style: TextStyle = MaterialTheme.typography.bodyLarge, placeholder: String? = null,
          maxLines: Int = 1, isError: Boolean = false, keys: KeyboardOptions = KeyboardOptions.Default, onKey: KeyboardActions = KeyboardActions.Default) =
    OutlinedTextField(value, onChange, Modifier.fillMaxWidth().heightIn(min = 58.dp), label = { Text(label) }, singleLine = maxLines == 1, maxLines = maxLines,
        placeholder = placeholder?.let { { Text(it, Modifier.fillMaxWidth(), color = palette.faint, style = style) } },
        isError = isError, textStyle = style.copy(color = palette.ink), shape = MaterialTheme.shapes.small, keyboardOptions = keys, keyboardActions = onKey,
        colors = OutlinedTextFieldDefaults.colors(unfocusedBorderColor = palette.field))
