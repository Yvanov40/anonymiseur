package fr.liasse.mobile

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance

/** Les thèmes de Liasse pour ordinateur (mêmes noms, mêmes couleurs). */
class Ambiance(
    val cle: String, val nom: String, val sombre: Boolean,
    val fond: Long, val carte: Long, val carteHaute: Long, val bordure: Long, val texte: Long, val discret: Long,
    val rail: Long, val document: Long, val accent: Long, val second: Long,
)

val AMBIANCES = listOf(
    Ambiance("papier", "Papier", false, 0xFFF3F1EC, 0xFFFFFFFF, 0xFFFAF8F4, 0xFFE4DFD5, 0xFF1D2733, 0xFF5F6570, 0xFFEBE8E1, 0xFFE4E1DA, 0xFF0E2D39, 0xFFA77D2F),
    Ambiance("porcelaine", "Porcelaine", false, 0xFFEEF1F5, 0xFFFFFFFF, 0xFFF7F9FC, 0xFFDDE3EB, 0xFF141C27, 0xFF5F6B7A, 0xFFE5E9EF, 0xFFDFE4EB, 0xFF2456D6, 0xFF0E9F8F),
    Ambiance("sable", "Sable", false, 0xFFEFE7D8, 0xFFFDF9F1, 0xFFF8F1E4, 0xFFE2D5BF, 0xFF3A2D20, 0xFF6C5C47, 0xFFE7DCC9, 0xFFE2D6C1, 0xFF8A4A26, 0xFF4F7A5A),
    Ambiance("sauge", "Sauge", false, 0xFFE9EEE8, 0xFFFCFDFB, 0xFFF4F7F2, 0xFFD4DDD2, 0xFF1C2A21, 0xFF53635A, 0xFFDFE6DD, 0xFFD9E0D6, 0xFF2F6B45, 0xFFA0782E),
    Ambiance("graphite", "Graphite", true, 0xFF131519, 0xFF1C1F25, 0xFF24282F, 0xFF2F343D, 0xFFE8EAED, 0xFF99A1AC, 0xFF17191E, 0xFF0E1013, 0xFF8AB4F8, 0xFFE2B45A),
    Ambiance("minuit", "Minuit", true, 0xFF0C1424, 0xFF131E33, 0xFF1A2842, 0xFF26375A, 0xFFE5EBF6, 0xFF91A2BF, 0xFF0F192C, 0xFF08101D, 0xFF5FB0FF, 0xFFF2C36B),
    Ambiance("moka", "Moka", true, 0xFF191512, 0xFF231E1A, 0xFF2C2621, 0xFF3B332C, 0xFFF0E7DD, 0xFFAB9C8C, 0xFF1D1915, 0xFF120F0C, 0xFFE3A659, 0xFF7FB39A),
    Ambiance("contraste", "Contraste élevé", false, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFF000000, 0xFF000000, 0xFF2B2B2B, 0xFFF0F0F0, 0xFFD0D0D0, 0xFF0030C0, 0xFFA00000),
)

fun ambiance(cle: String): Ambiance = AMBIANCES.firstOrNull { it.cle == cle } ?: AMBIANCES[0]

/** Thème en cours (couleur du fond derrière les pages, etc.). */
val LocalAmbiance = staticCompositionLocalOf { AMBIANCES[0] }

/** Texte posé sur une couleur : blanc ou presque noir, celui qui contraste le plus. */
private fun surCouleur(c: Color): Color {
    val l = c.luminance()
    val blanc = 1.05f / (l + 0.05f)
    val noir = (l + 0.05f) / (Color(0xFF111111).luminance() + 0.05f)
    return if (noir > blanc) Color(0xFF111111) else Color.White
}

fun schema(a: Ambiance): ColorScheme {
    val accent = Color(a.accent); val second = Color(a.second)
    val fond = Color(a.fond); val texte = Color(a.texte)
    val conteneur = lerp(fond, accent, if (a.sombre) 0.28f else 0.14f)
    val conteneur2 = lerp(fond, second, if (a.sombre) 0.28f else 0.18f)
    return if (a.sombre) darkColorScheme(
        primary = accent, onPrimary = surCouleur(accent), secondary = second, onSecondary = surCouleur(second),
        primaryContainer = conteneur, onPrimaryContainer = texte, secondaryContainer = conteneur2, onSecondaryContainer = texte,
        background = fond, onBackground = texte, surface = Color(a.carte), onSurface = texte,
        surfaceVariant = Color(a.carteHaute), onSurfaceVariant = Color(a.discret),
        surfaceContainer = Color(a.carte), surfaceContainerHigh = Color(a.carteHaute), surfaceContainerHighest = Color(a.carteHaute),
        surfaceContainerLow = Color(a.rail), surfaceContainerLowest = fond,
        outline = Color(a.bordure), outlineVariant = Color(a.bordure),
    ) else lightColorScheme(
        primary = accent, onPrimary = surCouleur(accent), secondary = second, onSecondary = surCouleur(second),
        primaryContainer = conteneur, onPrimaryContainer = texte, secondaryContainer = conteneur2, onSecondaryContainer = texte,
        background = fond, onBackground = texte, surface = Color(a.carteHaute), onSurface = texte,
        surfaceVariant = Color(a.rail), onSurfaceVariant = Color(a.discret),
        surfaceContainer = Color(a.rail), surfaceContainerHigh = Color(a.carte), surfaceContainerHighest = Color(a.carte),
        surfaceContainerLow = Color(a.carteHaute), surfaceContainerLowest = Color(a.carte),
        outline = Color(a.bordure), outlineVariant = Color(a.bordure),
    )
}

/** Thème choisi ; « suivre le système » passe en Graphite quand le téléphone est en sombre. */
@Composable
fun ThemeLiasse(cle: String, suivreSysteme: Boolean, contenu: @Composable () -> Unit) {
    var a = ambiance(cle)
    if (suivreSysteme && isSystemInDarkTheme() && !a.sombre) a = ambiance("graphite")
    CompositionLocalProvider(LocalAmbiance provides a) {
        MaterialTheme(colorScheme = schema(a), content = contenu)
    }
}
