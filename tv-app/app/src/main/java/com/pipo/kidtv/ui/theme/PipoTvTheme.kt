package com.pipo.kidtv.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import com.pipo.kidtv.R

val PipoPink = Color(0xFFE41E66)
val PipoGreen = Color(0xFF48B158)
val PipoOrange = Color(0xFFF97316)
val PipoBlue = Color(0xFF0284C7)
val PipoTextMain = Color(0xFF334155)
val PipoTextMuted = Color(0xFF64748B)
val PipoBorder = Color(0xFFE2E8F0)
val PipoPastelCream = Color(0xFFFFFDF7)
val PipoPastelSky = Color(0xFFF0F9FF)
val PipoPastelPink = Color(0xFFFFF5F8)

val SvnGilroy = FontFamily(
    Font(R.font.svn_gilroy_regular, FontWeight.Normal),
    Font(R.font.svn_gilroy_medium, FontWeight.Medium),
    Font(R.font.svn_gilroy_semibold, FontWeight.SemiBold),
    Font(R.font.svn_gilroy_bold, FontWeight.Bold),
    Font(R.font.svn_gilroy_xbold, FontWeight.ExtraBold),
    Font(R.font.svn_gilroy_black, FontWeight.Black)
)

private val KidTvTypography = Typography(
    displayLarge = TextStyle(fontFamily = SvnGilroy, fontWeight = FontWeight.Black),
    headlineLarge = TextStyle(fontFamily = SvnGilroy, fontWeight = FontWeight.Black),
    headlineMedium = TextStyle(fontFamily = SvnGilroy, fontWeight = FontWeight.ExtraBold),
    titleLarge = TextStyle(fontFamily = SvnGilroy, fontWeight = FontWeight.Bold),
    bodyLarge = TextStyle(fontFamily = SvnGilroy, fontWeight = FontWeight.SemiBold),
    bodyMedium = TextStyle(fontFamily = SvnGilroy, fontWeight = FontWeight.Medium),
    labelLarge = TextStyle(fontFamily = SvnGilroy, fontWeight = FontWeight.Bold)
)

private val KidTvColors = lightColorScheme(
    primary = PipoPink,
    secondary = PipoGreen,
    tertiary = PipoOrange,
    background = PipoPastelCream,
    surface = Color.White,
    onPrimary = Color.White,
    onBackground = PipoTextMain,
    onSurface = PipoTextMain
)

fun parseColorSafe(hex: String, fallback: Color = PipoPink): Color = runCatching {
    Color(android.graphics.Color.parseColor(hex))
}.getOrDefault(fallback)

@Composable
fun PipoKidTvTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = KidTvColors,
        typography = KidTvTypography,
        content = content
    )
}
