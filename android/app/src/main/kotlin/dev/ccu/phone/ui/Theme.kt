package dev.ccu.phone.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.ccu.phone.R

/** The same colours as ui/css/app.css. Dark only. Blue is for what waits for the owner. */
@Suppress("ClassName") // reads like the value it is
object palette {
    val wall = Color(0xFF1F1E1C)
    val side = Color(0xFF181715)
    val plate = Color(0xFF292826)
    val dialog = Color(0xFF2D2B29)
    val well = Color(0x47000000)
    val raised = Color(0xFF46433F)
    val line = Color(0x17FFF6E6)
    val edge = Color(0x2BFFF6E6)

    /** Around something to type in. Stronger than [edge], because nothing else shows where it is. */
    val field = Color(0xFF77736A)
    val ink = Color(0xFFEEECE6)
    val soft = Color(0xFFB0ACA2)
    val faint = Color(0xFF969288)
    val onInk = Color(0xFF1B1A18)

    /** A request that waits, and the one button that answers it with yes. */
    val waiting = Color(0xFF23272C)
    val waitingSoft = Color(0xFFA9B5C2)
    val you = Color(0xFF9CC3F2)
    val onYou = Color(0xFF0E1C2C)

    val bad = Color(0xFFF0A097)
    val stop = Color(0xFFE88B80)
    val onStop = Color(0xFF260B07)
    val warn = Color(0xFFECC583)
    val ok = Color(0xFFA9D3B2)
}

@OptIn(ExperimentalTextApi::class)
private fun font(file: Int, weight: Int, vararg axes: FontVariation.Setting) =
    Font(file, FontWeight(weight), variationSettings = FontVariation.Settings(FontVariation.weight(weight), *axes))

private val Sans = FontFamily(font(R.font.hanken_grotesk, 400), font(R.font.hanken_grotesk, 500), font(R.font.hanken_grotesk, 600))

/** The font without its ligatures, so "->" and "!=" look like what is really there. */
private val Mono = FontFamily(font(R.font.jetbrains_mono, 400), font(R.font.jetbrains_mono, 500))

@OptIn(ExperimentalTextApi::class)
private fun serif(size: Float) = FontFamily(font(R.font.source_serif, 400, FontVariation.Setting("opsz", size)))

private val Type = Typography().let { base ->
    fun TextStyle.of(weight: Int, size: Double, line: Double) =
        copy(fontFamily = Sans, fontWeight = FontWeight(weight), fontSize = size.sp, lineHeight = line.sp, letterSpacing = 0.sp)
    base.copy(
        headlineLarge = base.headlineLarge.of(400, 29.0, 35.0).copy(fontFamily = serif(29f), letterSpacing = (-0.35).sp),
        titleLarge = base.titleLarge.of(600, 18.0, 24.0),
        titleMedium = base.titleMedium.of(600, 16.5, 22.0),
        bodyLarge = base.bodyLarge.of(400, 15.0, 22.5),
        bodyMedium = base.bodyMedium.of(400, 14.5, 20.5),
        bodySmall = base.bodySmall.of(400, 14.0, 20.0),
        labelLarge = base.labelLarge.of(500, 15.0, 20.0),
        labelMedium = base.labelMedium.of(500, 14.0, 20.0))
}

/** For what a machine reads: commands, settings, keys, addresses. */
val MessageStyle = TextStyle(fontFamily = Mono, fontSize = 14.sp, lineHeight = 21.sp)

/** For what one agent writes to another. */
val ProseStyle = TextStyle(fontFamily = serif(17f), fontSize = 17.sp, lineHeight = 26.sp)

private val Corners = Shapes(extraSmall = RoundedCornerShape(10.dp), small = RoundedCornerShape(13.dp), medium = RoundedCornerShape(16.dp),
    large = RoundedCornerShape(20.dp), extraLarge = RoundedCornerShape(26.dp))

private val Scheme = darkColorScheme(
    primary = palette.you, onPrimary = palette.onYou, background = palette.wall, onBackground = palette.ink, surface = palette.wall,
    onSurface = palette.ink, surfaceVariant = palette.plate, onSurfaceVariant = palette.soft, outline = palette.edge, outlineVariant = palette.line,
    error = palette.bad, surfaceContainer = palette.plate, surfaceContainerHigh = palette.dialog, surfaceContainerHighest = palette.dialog,
    surfaceContainerLow = palette.plate)

@Composable
fun CcuTheme(content: @Composable () -> Unit) = MaterialTheme(Scheme, shapes = Corners, typography = Type, content = content)
