package fr.liasse.mobile

import android.graphics.Paint
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

// Couleurs reprises des thèmes « Papier » (clair) et « Graphite » (sombre) de l'application pour ordinateur
private val Clair = lightColorScheme(
    primary = Color(0xFF0E2D39), onPrimary = Color.White,
    secondary = Color(0xFFA77D2F), onSecondary = Color.White,
    primaryContainer = Color(0xFFDCE6EA), onPrimaryContainer = Color(0xFF0E2D39),
    secondaryContainer = Color(0xFFE6DCC8), onSecondaryContainer = Color(0xFF3A2D10),
    background = Color(0xFFF3F1EC), onBackground = Color(0xFF1D2733),
    surface = Color(0xFFFAF8F4), onSurface = Color(0xFF1D2733),
    surfaceVariant = Color(0xFFEBE8E1), onSurfaceVariant = Color(0xFF5F6570),
    surfaceContainer = Color(0xFFF0EDE7), surfaceContainerHigh = Color(0xFFFFFFFF), surfaceContainerLow = Color(0xFFF6F4EF),
    outline = Color(0xFFCFC8BB), outlineVariant = Color(0xFFE4DFD5),
)
private val Sombre = darkColorScheme(
    primary = Color(0xFF8AB4F8), onPrimary = Color(0xFF0B1A33),
    secondary = Color(0xFFE2B45A), onSecondary = Color(0xFF2B1D00),
    primaryContainer = Color(0xFF263A57), onPrimaryContainer = Color(0xFFD6E3FF),
    secondaryContainer = Color(0xFF4A3B1C), onSecondaryContainer = Color(0xFFFFE0A8),
    background = Color(0xFF131519), onBackground = Color(0xFFE8EAED),
    surface = Color(0xFF1C1F25), onSurface = Color(0xFFE8EAED),
    surfaceVariant = Color(0xFF24282F), onSurfaceVariant = Color(0xFF99A1AC),
    surfaceContainer = Color(0xFF1C1F25), surfaceContainerHigh = Color(0xFF24282F), surfaceContainerLow = Color(0xFF17191E),
    outline = Color(0xFF3B414B), outlineVariant = Color(0xFF2F343D),
)

@Composable
fun ThemeLiasse(contenu: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) Sombre else Clair, content = contenu)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Appli(vm: AppVM, ouvrir: () -> Unit, exporter: () -> Unit, exporterTable: () -> Unit) {
    var tableOuverte by remember { mutableStateOf(false) }
    val annonces = remember { SnackbarHostState() }
    LaunchedEffect(vm.message) {
        vm.message?.let {
            vm.message = null
            annonces.showSnackbar(it)
        }
    }
    val doc = vm.document
    val anonymiser = vm.mode == Mode.ANONYMISER
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow),
                title = {
                    Column {
                        Text("Liasse", fontWeight = FontWeight.Bold, fontSize = 20.sp)
                        if (doc != null) {
                            Text(doc.nom, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                },
                actions = {
                    if (doc != null && anonymiser) {
                        IconButton(onClick = { tableOuverte = true }) {
                            Icon(Icons.AutoMirrored.Filled.List, contentDescription = "Table de correspondance")
                        }
                    }
                    IconButton(onClick = ouvrir) { Icon(Icons.Default.Add, contentDescription = "Ouvrir un PDF") }
                },
            )
        },
        snackbarHost = { SnackbarHost(annonces) },
        floatingActionButton = {
            if (doc != null && anonymiser && vm.travail == null && vm.pages.isNotEmpty()) {
                ExtendedFloatingActionButton(
                    onClick = exporter,
                    icon = { Icon(Icons.Default.Share, contentDescription = null) },
                    text = { Text("Exporter le PDF") },
                    containerColor = MaterialTheme.colorScheme.primary,
                    contentColor = MaterialTheme.colorScheme.onPrimary,
                )
            }
        },
    ) { marges ->
        Column(Modifier.padding(marges).fillMaxSize()) {
            if (doc == null) {
                Accueil(ouvrir)
            } else {
                ChoixMode(vm)
                vm.travail?.let { t ->
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                    Text(t, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (anonymiser && vm.pages.isNotEmpty()) BarreAnonymiser(vm) { tableOuverte = true }
                Pages(vm)
            }
        }
    }
    if (tableOuverte) {
        ModalBottomSheet(onDismissRequest = { tableOuverte = false }) {
            Table(vm, exporterTable) { tableOuverte = false }
        }
    }
}

@Composable
private fun Accueil(ouvrir: () -> Unit) {
    Column(
        Modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier.size(84.dp).clip(RoundedCornerShape(22.dp)).background(Color(0xFF0E2D39)),
            contentAlignment = Alignment.Center,
        ) {
            Text("L", color = Color.White, fontSize = 40.sp, fontWeight = FontWeight.Bold)
        }
        Spacer(Modifier.height(20.dp))
        Text("Liasse", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        Text(
            "Lisez vos PDF et anonymisez-les : noms, sociétés, adresses, IBAN, numéros… sont trouvés et masqués partout.\n" +
                "Tout se fait sur le téléphone, sans connexion : vos documents n'en sortent pas.",
            textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(28.dp))
        Button(onClick = ouvrir, contentPadding = PaddingValues(horizontal = 28.dp, vertical = 14.dp)) {
            Icon(Icons.Default.Add, contentDescription = null)
            Spacer(Modifier.width(8.dp))
            Text("Ouvrir un PDF", fontSize = 16.sp)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChoixMode(vm: AppVM) {
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp)) {
        listOf(Mode.LECTURE to "Lecture", Mode.ANONYMISER to "Anonymiser").forEachIndexed { i, (m, nom) ->
            SegmentedButton(
                selected = vm.mode == m,
                onClick = { vm.choisirMode(m) },
                shape = SegmentedButtonDefaults.itemShape(i, 2),
            ) { Text(nom) }
        }
    }
}

@Composable
private fun BarreAnonymiser(vm: AppVM, ouvrirTable: () -> Unit) {
    val masquees = vm.entrees.count { it.masquee }
    Row(
        Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        TextButton(onClick = ouvrirTable, contentPadding = PaddingValues(0.dp), modifier = Modifier.weight(1f)) {
            Text("$masquees / ${vm.entrees.size} masquée(s) · table", style = MaterialTheme.typography.bodyMedium,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.fillMaxWidth())
        }
        Spacer(Modifier.width(8.dp))
        Text("Voir dessous", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            maxLines = 1)
        Spacer(Modifier.width(6.dp))
        Switch(checked = vm.voirDessous, onCheckedChange = { vm.voirDessous = it })
    }
}

@Composable
private fun Pages(vm: AppVM) {
    val doc = vm.document ?: return
    val fondDocument = if (isSystemInDarkTheme()) Color(0xFF0E1013) else Color(0xFFE4E1DA)
    BoxWithConstraints(Modifier.fillMaxSize().background(fondDocument)) {
        val largeurVue = maxWidth - 16.dp
        val largeurVuePx = with(LocalDensity.current) { largeurVue.toPx() }
        LazyColumn(
            state = vm.liste,
            modifier = Modifier.fillMaxSize().pointerInput(Unit) {
                // deux doigts : zoom et déplacement ; un doigt : défilement normal de la liste
                awaitEachGesture {
                    awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                    do {
                        val ev = awaitPointerEvent(PointerEventPass.Initial)
                        if (ev.changes.count { it.pressed } >= 2) {
                            vm.zoomer(ev.calculateZoom(), ev.calculatePan().x, largeurVuePx)
                            ev.changes.forEach { it.consume() }
                        }
                    } while (ev.changes.any { it.pressed })
                }
            },
            contentPadding = PaddingValues(start = 8.dp, end = 8.dp, top = 8.dp, bottom = 96.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(doc.nbPages) { i -> VuePage(vm, doc, i, largeurVue * vm.zoom) }
        }
        Surface(
            Modifier.align(Alignment.BottomStart).padding(12.dp),
            shape = RoundedCornerShape(50), color = MaterialTheme.colorScheme.surfaceContainerHigh, shadowElevation = 2.dp,
        ) {
            Text("${vm.liste.firstVisibleItemIndex + 1} / ${doc.nbPages}", Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                style = MaterialTheme.typography.labelLarge)
        }
    }
}

@Composable
private fun VuePage(vm: AppVM, doc: DocumentPdf, i: Int, largeur: androidx.compose.ui.unit.Dp) {
    val (lPt, hPt) = doc.tailles[i]
    val hauteur = largeur * (hPt / lPt)
    val pixels = with(LocalDensity.current) { largeur.toPx() }.roundToInt().coerceAtMost(2400)
    val image by produceState<ImageBitmap?>(null, doc, i, pixels) {
        value = withContext(Dispatchers.IO) { runCatching { doc.image(i, pixels).asImageBitmap() }.getOrNull() }
    }
    val anonymiser = vm.mode == Mode.ANONYMISER
    Box(Modifier.fillMaxWidth().height(hauteur).clipToBounds()) {
        Box(
            Modifier
                .wrapContentWidth(Alignment.Start, unbounded = true)
                .width(largeur)
                .height(hauteur)
                .offset { IntOffset(vm.decalage.roundToInt(), 0) }
                .shadow(2.dp)
                .background(Color.White)
                .pointerInput(anonymiser, i) {
                    detectTapGestures(
                        onDoubleTap = {
                            vm.zoom = if (vm.zoom > 1.05f) 1f else 2f
                            vm.decalage = 0f
                        },
                        onTap = { pos ->
                            if (anonymiser) vm.toucher(i, pos.x / size.width * lPt, pos.y / size.height * hPt)
                        },
                    )
                },
        ) {
            image?.let { Image(it, contentDescription = "Page ${i + 1}", Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds) }
            val page = vm.pages.getOrNull(i)
            if (anonymiser && page != null) {
                val bandes = vm.bandes[i].orEmpty()
                val accent = MaterialTheme.colorScheme.secondary
                Canvas(Modifier.fillMaxSize()) {
                    val e = size.width / lPt
                    val ecriture = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = android.graphics.Color.WHITE; typeface = Typeface.DEFAULT_BOLD }
                    for (b in bandes) {
                        val entree = vm.entree(b.cle) ?: continue
                        for (r in rectangles(page, b)) {
                            val o = Offset(r.left * e, r.top * e)
                            val t = Size(r.width() * e, r.height() * e)
                            if (!entree.masquee) {
                                drawRect(accent, o, t, style = Stroke(width = 1.5f, pathEffect = PathEffect.dashPathEffect(floatArrayOf(6f, 4f))))
                                continue
                            }
                            drawRect(Color.Black.copy(alpha = if (vm.voirDessous) 0.35f else 1f), o, t)
                            ecriture.textSize = t.height * 0.72f
                            val l = ecriture.measureText(entree.def.code)
                            if (!vm.voirDessous && l < t.width - 2) {
                                drawContext.canvas.nativeCanvas.drawText(entree.def.code, o.x + (t.width - l) / 2,
                                    o.y + t.height / 2 + ecriture.textSize * 0.36f, ecriture)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Table(vm: AppVM, exporterTable: () -> Unit, fermer: () -> Unit) {
    var filtre by remember { mutableStateOf("") }
    var nouveau by remember { mutableStateOf("") }
    val portee = rememberCoroutineScope()
    Column(Modifier.fillMaxWidth().fillMaxHeight(0.88f).padding(horizontal = 16.dp)) {
        Text("Table de correspondance", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
        Text("Interrupteur : masquer ou laisser visible partout. Touchez une ligne pour la voir dans le document.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(nouveau, { nouveau = it }, Modifier.weight(1f), singleLine = true,
                label = { Text("Nom ou valeur à masquer") })
            Spacer(Modifier.width(8.dp))
            Button(onClick = { vm.ajouter("PERSONNE", nouveau); nouveau = "" }, enabled = nouveau.isNotBlank()) { Text("Ajouter") }
        }
        if (vm.entrees.size > 6) {
            OutlinedTextField(filtre, { filtre = it }, Modifier.fillMaxWidth().padding(top = 6.dp), singleLine = true,
                leadingIcon = { Icon(Icons.Default.Search, contentDescription = null) }, placeholder = { Text("Rechercher…") })
        }
        Spacer(Modifier.height(6.dp))
        val f = valeurNormale(filtre)
        val visibles = vm.entrees.filter { f.isEmpty() || f in it.def.cle || f in it.def.code.lowercase() }
        LazyColumn(Modifier.weight(1f)) {
            items(visibles, key = { it.def.cle }) { e ->
                Row(
                    Modifier.fillMaxWidth().clickable {
                        val page = vm.bandes.entries.sortedBy { it.key }.firstOrNull { (_, l) -> l.any { it.cle == e.def.cle } }?.key
                        if (page != null) {
                            fermer()
                            portee.launch { vm.liste.animateScrollToItem(page) }
                        }
                    }.padding(vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(
                        Modifier.widthIn(min = 44.dp).clip(RoundedCornerShape(6.dp))
                            .background(if (e.masquee) Color.Black else MaterialTheme.colorScheme.surfaceVariant)
                            .padding(horizontal = 8.dp, vertical = 4.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(e.def.code, color = if (e.masquee) Color.White else MaterialTheme.colorScheme.onSurfaceVariant,
                            fontWeight = FontWeight.Bold, style = MaterialTheme.typography.labelLarge)
                    }
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(e.def.valeur, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyLarge)
                        Text("${NOMS_TYPES[e.def.type] ?: e.def.type} · ${e.occurrences} fois",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Switch(checked = e.masquee, onCheckedChange = { e.masquee = it })
                }
            }
        }
        TextButton(onClick = exporterTable, modifier = Modifier.padding(vertical = 4.dp)) {
            Text("Enregistrer la table (.csv) — à garder à part")
        }
    }
}
