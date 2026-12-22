package dev.ccu.phone.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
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

/**
 * The same palette as ui/css/app.css: pale green walls, ink-blue frame, enamel
 * signal colours. Red, yellow and green only ever mean off, ask and allow.
 */
@Immutable
data class Palette(
    val wall: Color, val plate: Color, val well: Color, val ink: Color, val soft: Color, val edge: Color,
    val frame: Color, val frameText: Color, val frameSoft: Color, val act: Color, val actText: Color,
    val red: Color, val yellow: Color, val green: Color, val bad: Color, val stop: Color,
    val asked: Color, val askedText: Color,
)

private val Light = Palette(
    wall = Color(0xFFDDE9E1), plate = Color(0xFFF3F9F4), well = Color(0xFFCBDCD1), ink = Color(0xFF12254A),
    soft = Color(0xFF3F5072), edge = Color(0xFF64788A), frame = Color(0xFF12254A), frameText = Color(0xFFDDE9E1),
    frameSoft = Color(0xFFA9BDCF), act = Color(0xFF12254A), actText = Color(0xFFF3F9F4), red = Color(0xFFC42A1C),
    yellow = Color(0xFFF3BC1B), green = Color(0xFF1D8A4C), bad = Color(0xFFA11D12), stop = Color(0xFFC42A1C),
    asked = Color(0xFFFBE7A6), askedText = Color(0xFF12254A))

private val Dark = Palette(
    wall = Color(0xFF12254A), plate = Color(0xFF1C3462), well = Color(0xFF0D1C3B), ink = Color(0xFFE6F1E9),
    soft = Color(0xFFB0C3D6), edge = Color(0xFF7F97BD), frame = Color(0xFF0B1833), frameText = Color(0xFFDDE9E1),
    frameSoft = Color(0xFFA9BDCF), act = Color(0xFFCFE3D6), actText = Color(0xFF12254A), red = Color(0xFFF0604F),
    yellow = Color(0xFFF5C542), green = Color(0xFF5FCE8F), bad = Color(0xFFFFAB9F), stop = Color(0xFFC92F20),
    asked = Color(0xFF4B4A45), askedText = Color(0xFFFFE9A8))

/** For things drawn on the dark frame, whatever the theme. */
val framePalette: Palette get() = Dark

private val LocalPalette = staticCompositionLocalOf { Light }

val palette: Palette @Composable get() = LocalPalette.current

@OptIn(ExperimentalTextApi::class)
private fun cabin(weight: Int, width: Float = 100f) = Font(R.font.cabin, FontWeight(weight),
    variationSettings = FontVariation.Settings(FontVariation.weight(weight), FontVariation.width(width)))

private val Cabin = FontFamily(cabin(400), cabin(600), cabin(700))
private val CabinNarrow = FontFamily(cabin(700, 82f))

private val Type = Typography().let { base ->
    fun TextStyle.of(family: FontFamily, weight: Int, size: Int, line: Int) =
        copy(fontFamily = family, fontWeight = FontWeight(weight), fontSize = size.sp, lineHeight = line.sp, letterSpacing = 0.sp)
    base.copy(
        headlineLarge = base.headlineLarge.of(CabinNarrow, 700, 34, 37),
        titleLarge = base.titleLarge.of(CabinNarrow, 700, 24, 29),
        titleMedium = base.titleMedium.of(Cabin, 700, 17, 23),
        bodyLarge = base.bodyLarge.of(Cabin, 400, 17, 25),
        bodyMedium = base.bodyMedium.of(Cabin, 400, 15, 21),
        bodySmall = base.bodySmall.of(Cabin, 400, 15, 21),
        labelLarge = base.labelLarge.of(Cabin, 600, 17, 21),
        labelMedium = base.labelMedium.of(Cabin, 600, 15, 19))
}

val MessageStyle = TextStyle(fontFamily = FontFamily.Monospace, fontSize = 15.sp, lineHeight = 23.sp)

@Composable
fun CcuTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    val p = if (dark) Dark else Light
    val scheme = (if (dark) darkColorScheme() else lightColorScheme()).copy(
        primary = p.act, onPrimary = p.actText, background = p.wall, onBackground = p.ink, surface = p.wall, onSurface = p.ink,
        surfaceVariant = p.plate, onSurfaceVariant = p.soft, outline = p.edge, outlineVariant = p.edge, error = p.bad,
        surfaceContainer = p.plate, surfaceContainerHigh = p.plate, surfaceContainerHighest = p.plate, surfaceContainerLow = p.plate)
    val square = RoundedCornerShape(4.dp)
    CompositionLocalProvider(LocalPalette provides p) {
        MaterialTheme(scheme, shapes = Shapes(square, square, square, square, square), typography = Type, content = content)
    }
}
