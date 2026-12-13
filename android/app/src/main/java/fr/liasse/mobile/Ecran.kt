package fr.liasse.mobile

import android.graphics.Paint
import android.graphics.Typeface
import android.text.format.DateUtils
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import kotlin.math.abs
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.Job
import androidx.compose.ui.unit.Velocity
import androidx.compose.ui.input.pointer.util.VelocityTracker
import androidx.compose.ui.input.pointer.util.addPointerInputChange
import androidx.compose.ui.geometry.isSpecified
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.animation.rememberSplineBasedDecay
import androidx.compose.animation.core.animateDecay
import androidx.compose.animation.core.AnimationState
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.Button
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.material3.InputChip
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalContext
import android.net.Uri
import android.content.Intent
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

private val Jaune = Color(0xFFFFD21A)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Appli(vm: AppVM, actions: Actions) {
    var tableOuverte by remember { mutableStateOf(false) }
    var apparenceOuverte by remember { mutableStateOf(false) }
    var miniaturesOuvertes by remember { mutableStateOf(false) }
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
            if (doc != null && vm.recherche != null) BarreRecherche(vm)
            else BarreTitre(vm, actions, ouvrirTable = { tableOuverte = true }, ouvrirApparence = { apparenceOuverte = true })
        },
        bottomBar = { if (vm.selection != null) BarreSelection(vm) },
        snackbarHost = { SnackbarHost(annonces) },
        floatingActionButton = {
            if (doc != null && anonymiser && vm.travail == null && vm.pages.isNotEmpty() && vm.selection == null) {
                BoutonExporter(actions, vm.origine?.second, vm.onglets.size)
            }
        },
    ) { marges ->
        Column(Modifier.padding(marges).fillMaxSize()) {
            if (doc == null) {
                Accueil(vm, actions.ouvrir)
            } else {
                if (vm.onglets.size > 1) Onglets(vm)
                ChoixMode(vm)
                vm.travail?.let { t ->
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                    Text(t, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (vm.travail == null && vm.lecture != null && vm.recherche != null) {
                    Text(vm.lecture ?: "", style = MaterialTheme.typography.bodySmall,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (anonymiser && vm.pages.isNotEmpty()) BarreAnonymiser(vm) { tableOuverte = true }
                Pages(vm) { miniaturesOuvertes = true }
            }
        }
    }
    if (tableOuverte) {
        ModalBottomSheet(onDismissRequest = { tableOuverte = false }) {
            Table(vm, actions) { tableOuverte = false }
        }
    }
    if (apparenceOuverte) {
        ModalBottomSheet(onDismissRequest = { apparenceOuverte = false }) { Apparence(vm) }
    }
    if (miniaturesOuvertes && doc != null) {
        ModalBottomSheet(onDismissRequest = { miniaturesOuvertes = false }) {
            Miniatures(vm, doc) { miniaturesOuvertes = false }
        }
    }
}

// ---------------------------------------------------------------------- barres

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun BarreTitre(vm: AppVM, actions: Actions, ouvrirTable: () -> Unit, ouvrirApparence: () -> Unit) {
    val doc = vm.document
    var menu by remember { mutableStateOf(false) }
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
            if (doc == null) {
                IconButton(onClick = ouvrirApparence) { Icon(Icons.Default.Settings, contentDescription = "Réglages") }
                IconButton(onClick = actions.ouvrir) { Icon(Icons.Default.Add, contentDescription = "Ouvrir un document") }
                return@TopAppBar
            }
            IconButton(onClick = { vm.ouvrirRecherche() }) { Icon(Icons.Default.Search, contentDescription = "Rechercher") }
            if (vm.mode == Mode.ANONYMISER) {
                IconButton(onClick = ouvrirTable) { Icon(Icons.AutoMirrored.Filled.List, contentDescription = "Table de correspondance") }
            }
            Box {
                IconButton(onClick = { menu = true }) { Icon(Icons.Default.MoreVert, contentDescription = "Plus") }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Ajouter des documents…") }, onClick = { menu = false; actions.ouvrir() })
                    DropdownMenuItem(
                        text = { Text("Enregistrer une copie surlignée") },
                        enabled = vm.surlignages.isNotEmpty(),
                        onClick = { menu = false; actions.enregistrerCopie() },
                    )
                    DropdownMenuItem(text = { Text("Apparence et mise à jour") }, onClick = { menu = false; ouvrirApparence() })
                    HorizontalDivider()
                    DropdownMenuItem(text = { Text("Fermer ce document") }, onClick = { menu = false; vm.fermerDocument() })
                    if (vm.onglets.size > 1) {
                        DropdownMenuItem(text = { Text("Tout fermer (${vm.onglets.size} documents)") }, onClick = { menu = false; vm.toutFermer() })
                    }
                }
            }
        },
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun BarreRecherche(vm: AppVM) {
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
    TopAppBar(
        colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow),
        navigationIcon = {
            IconButton(onClick = { vm.fermerRecherche() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Fermer la recherche") }
        },
        title = {
            TextField(
                value = vm.recherche ?: "",
                onValueChange = { vm.chercher(it) },
                placeholder = { Text("Rechercher dans le document") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                keyboardActions = KeyboardActions(onSearch = { vm.allerAuResultat(1) }),
                colors = TextFieldDefaults.colors(
                    focusedContainerColor = Color.Transparent, unfocusedContainerColor = Color.Transparent,
                    focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
                ),
                modifier = Modifier.fillMaxWidth().focusRequester(focus),
            )
        },
        actions = {
            val n = vm.resultats.size
            if ((vm.recherche ?: "").length >= 2) {
                Text(if (n == 0) "0" else "${vm.rang + 1}/$n", style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            IconButton(onClick = { vm.allerAuResultat(-1) }, enabled = n > 0) {
                Icon(Icons.Default.KeyboardArrowUp, contentDescription = "Précédent")
            }
            IconButton(onClick = { vm.allerAuResultat(1) }, enabled = n > 0) {
                Icon(Icons.Default.KeyboardArrowDown, contentDescription = "Suivant")
            }
        },
    )
}

/** Barre du bas pendant une sélection de texte (appui long puis glisser). */
@Composable
private fun BarreSelection(vm: AppVM) {
    val presse = LocalClipboardManager.current
    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shadowElevation = 6.dp) {
        Row(
            Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 4.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = {
                presse.setText(AnnotatedString(vm.texteSelection()))
                vm.selection = null
                vm.message = "Texte copié."
            }) { Text("Copier") }
            if (vm.mode == Mode.LECTURE) TextButton(onClick = { vm.surlignerSelection() }) { Text("Surligner") }
            TextButton(onClick = { vm.masquerSelection() }) { Text("Masquer") }
            Spacer(Modifier.weight(1f))
            IconButton(onClick = {
                val t = vm.texteSelection().replace("\n", " ")
                vm.selection = null
                vm.ouvrirRecherche()
                vm.chercher(t)
            }) { Icon(Icons.Default.Search, contentDescription = "Chercher ce texte") }
            IconButton(onClick = { vm.selection = null }) { Icon(Icons.Default.Close, contentDescription = "Annuler la sélection") }
        }
    }
}

@Composable
private fun BoutonExporter(actions: Actions, origine: Genre?, nombre: Int) {
    var menu by remember { mutableStateOf(false) }
    Box {
        ExtendedFloatingActionButton(
            onClick = { menu = true },
            icon = { Icon(Icons.Default.Share, contentDescription = null) },
            text = { Text(if (origine == null && nombre < 2) "Exporter le PDF" else "Exporter") },
            containerColor = MaterialTheme.colorScheme.primary,
            contentColor = MaterialTheme.colorScheme.onPrimary,
        )
        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
            if (nombre > 1) {
                // tous les documents ouverts, chacun dans son format, mêmes codes partout
                DropdownMenuItem(text = { Text("Tout enregistrer ($nombre documents) dans un dossier…") },
                    onClick = { menu = false; actions.exporterTout() })
                DropdownMenuItem(text = { Text("Tout partager ($nombre documents)") }, onClick = { menu = false; actions.partagerTout() })
                HorizontalDivider()
                Text("Ce document seulement", style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
            }
            val pdf = if (origine == null) "" else " en PDF"
            if (origine != null) {
                // document d'origine Word / Excel / PowerPoint : même format, mise en forme gardée, valeurs -> [P1]…
                DropdownMenuItem(text = { Text("Enregistrer en ${origine.libelle}…") }, onClick = { menu = false; actions.exporterOffice() })
                DropdownMenuItem(text = { Text("Partager en ${origine.libelle}") }, onClick = { menu = false; actions.partagerOffice() })
                HorizontalDivider()
            }
            DropdownMenuItem(text = { Text("Enregistrer$pdf sur le téléphone…") }, onClick = { menu = false; actions.exporter() })
            DropdownMenuItem(text = { Text("Partager$pdf (mail, messagerie…)") }, onClick = { menu = false; actions.partager() })
        }
    }
}

/** Documents ouverts : un onglet chacun (toucher pour l'afficher, ✕ pour le fermer). */
@Composable
private fun Onglets(vm: AppVM) {
    val etat = rememberLazyListState()
    val rang = vm.onglets.indexOf(vm.actif)
    LaunchedEffect(rang) { if (rang >= 0) etat.animateScrollToItem(rang) }
    LazyRow(
        state = etat,
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        items(vm.onglets.toList(), key = { it.dossier.path }) { o ->
            InputChip(
                selected = o === vm.actif,
                onClick = { vm.afficher(o) },
                label = { Text(o.document.nom, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.widthIn(max = 180.dp)) },
                trailingIcon = {
                    Icon(Icons.Default.Close, contentDescription = "Fermer ${o.document.nom}",
                        modifier = Modifier.size(18.dp).clickable { vm.fermer(o) })
                },
            )
        }
    }
}

// ---------------------------------------------------------------------- accueil

@Composable
private fun Accueil(vm: AppVM, ouvrir: () -> Unit) {
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 24.dp, vertical = 28.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        item {
            Box(
                Modifier.size(84.dp).clip(RoundedCornerShape(22.dp)).background(MaterialTheme.colorScheme.primary),
                contentAlignment = Alignment.Center,
            ) {
                Text("L", color = MaterialTheme.colorScheme.onPrimary, fontSize = 40.sp, fontWeight = FontWeight.Bold)
            }
            Spacer(Modifier.height(20.dp))
            Text("Liasse", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(8.dp))
            Text(
                "Lisez, cherchez et surlignez vos PDF, et anonymisez-les : noms, sociétés, adresses, IBAN, numéros… sont " +
                    "trouvés et masqués partout. Ouvrez plusieurs documents d'un coup : ils sont anonymisés ensemble, avec les mêmes codes.\nWord, PowerPoint, Excel, photos… sont convertis en PDF automatiquement.\nTout se fait sur le téléphone, sans connexion : vos documents n'en sortent pas.",
                textAlign = TextAlign.Center, style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(24.dp))
            Button(onClick = ouvrir, contentPadding = PaddingValues(horizontal = 28.dp, vertical = 14.dp)) {
                Icon(Icons.Default.Add, contentDescription = null)
                Spacer(Modifier.width(8.dp))
                Text("Ouvrir des documents", fontSize = 16.sp)
            }
            if (vm.recents.isNotEmpty()) {
                Spacer(Modifier.height(32.dp))
                Text("Récents", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
                    modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(6.dp))
            }
        }
        items(vm.recents, key = { it.uri }) { r ->
            Surface(
                shape = RoundedCornerShape(14.dp), color = MaterialTheme.colorScheme.surfaceContainerHigh,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp).clip(RoundedCornerShape(14.dp)).clickable { vm.ouvrirRecent(r) },
            ) {
                Row(Modifier.padding(start = 12.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        Modifier.size(width = 34.dp, height = 42.dp).clip(RoundedCornerShape(6.dp))
                            .background(MaterialTheme.colorScheme.primaryContainer),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text("PDF", fontSize = 10.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                    }
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(r.nom, maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyLarge)
                        val quand = DateUtils.getRelativeTimeSpanString(r.date, System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS)
                        Text("$quand · ${r.pages} page(s)", style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    IconButton(onClick = { vm.oublierRecent(r) }) {
                        Icon(Icons.Default.Close, contentDescription = "Retirer des récents", tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------------- document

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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun BarreAnonymiser(vm: AppVM, ouvrirTable: () -> Unit) {
    val masquees = vm.entrees.count { it.masquee }
    Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, bottom = 2.dp)) {
        TextButton(onClick = ouvrirTable, contentPadding = PaddingValues(0.dp)) {
            val zones = if (vm.zones.isEmpty()) "" else " · ${vm.zones.size} zone(s)"
            Text("$masquees / ${vm.entrees.size} masquée(s)$zones · voir la table", style = MaterialTheme.typography.bodyMedium,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.fillMaxWidth())
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            FilterChip(
                selected = vm.outilZone,
                onClick = {
                    vm.outilZone = !vm.outilZone
                    if (vm.outilZone) vm.message = "Zone : appui long sur la page, puis glissez pour l'encadrer."
                },
                label = { Text("Zone au doigt") },
            )
            Spacer(Modifier.weight(1f))
            Text("Voir dessous", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
            Spacer(Modifier.width(6.dp))
            Switch(checked = vm.voirDessous, onCheckedChange = { vm.voirDessous = it })
        }
    }
}

@Composable
private fun Pages(vm: AppVM, ouvrirMiniatures: () -> Unit) {
    val doc = vm.document ?: return
    LaunchedEffect(doc) {
        snapshotFlow { vm.liste.firstVisibleItemIndex }.collect { vm.noterPage(it) }
    }
    LaunchedEffect(vm.defilerVers) {
        val (page, decale) = vm.defilerVers ?: return@LaunchedEffect
        vm.defilerVers = null
        vm.liste.animateScrollToItem(page, decale)
    }
    val portee = rememberCoroutineScope()
    val decroissance = rememberSplineBasedDecay<Float>()
    var elan by remember { mutableStateOf<Job?>(null) }
    BoxWithConstraints(Modifier.fillMaxSize().background(Color(LocalAmbiance.current.document))) {
        val largeurVue = maxWidth - 16.dp
        val densite = LocalDensity.current
        val largeurVuePx = with(densite) { largeurVue.toPx() }
        val marge = with(densite) { 8.dp.toPx() }
        // élan après un glissé : vertical (liste) et horizontal (page agrandie)
        suspend fun lancer(v: Velocity) = coroutineScope {
            launch {
                vm.liste.scroll {
                    var prec = 0f
                    AnimationState(0f, -v.y).animateDecay(decroissance) {
                        val d = value - prec
                        prec = value
                        if (abs(d - scrollBy(d)) > 0.5f) cancelAnimation()
                    }
                }
            }
            if (vm.zoom > 1.01f) launch {
                var prec = 0f
                AnimationState(0f, v.x).animateDecay(decroissance) {
                    val d = value - prec
                    prec = value
                    if (abs(vm.deplacerX(d, largeurVuePx)) < 0.01f && abs(d) > 0.5f) cancelAnimation()
                }
            }
        }
        LazyColumn(
            state = vm.liste,
            // un doigt : la page suit le doigt dans tous les sens (haut, bas, côtés quand elle est agrandie), avec élan ;
            // deux doigts : zoom autour des doigts. L'appui long reste libre pour sélectionner ou tracer une zone.
            userScrollEnabled = false,
            modifier = Modifier.fillMaxSize().pointerInput(largeurVuePx) {
                awaitEachGesture {
                    val premier = awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                    elan?.cancel()
                    val suivi = VelocityTracker()
                    suivi.addPointerInputChange(premier)
                    var glisse = false
                    var pince = false
                    var laisse = false
                    var cumul = Offset.Zero
                    while (true) {
                        val ev = awaitPointerEvent(PointerEventPass.Initial)
                        val appuyes = ev.changes.filter { it.pressed }
                        if (appuyes.isEmpty()) break
                        if (laisse) continue
                        if (appuyes.size >= 2) {
                            pince = true
                            val de = ev.calculateCentroid(useCurrent = false)
                            val vers = ev.calculateCentroid(useCurrent = true)
                            if (de.isSpecified && vers.isSpecified) {
                                vm.zoomAutour(vm.zoom * ev.calculateZoom(), de.x - marge, de.y, vers.x - marge, vers.y, largeurVuePx)
                            }
                            ev.changes.forEach { it.consume() }
                            continue
                        }
                        if (pince) { ev.changes.forEach { it.consume() }; continue }  // fin d'un zoom : pas de saut
                        val c = appuyes.first()
                        val d = c.position - c.previousPosition
                        if (!glisse) {
                            cumul += d
                            if (cumul.getDistance() < viewConfiguration.touchSlop) continue
                            if (c.uptimeMillis - premier.uptimeMillis >= viewConfiguration.longPressTimeoutMillis) {
                                laisse = true  // appui long puis glissé : sélection ou zone
                                continue
                            }
                            glisse = true
                        }
                        vm.deplacerX(d.x, largeurVuePx)
                        vm.liste.dispatchRawDelta(-d.y)
                        suivi.addPointerInputChange(c)
                        c.consume()
                    }
                    if (glisse) {
                        val v = suivi.calculateVelocity()
                        elan = portee.launch { lancer(v) }
                    }
                }
            },
            contentPadding = PaddingValues(start = 8.dp, end = 8.dp, top = 8.dp, bottom = 96.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(doc.nbPages) { i -> VuePage(vm, doc, i, largeurVue * vm.zoom, largeurVue) }
        }
        if (doc.nbPages > 2) BarreDefilement(vm, doc.nbPages, Modifier.align(Alignment.CenterEnd))
        Surface(
            Modifier.align(Alignment.BottomStart).padding(12.dp).clip(RoundedCornerShape(50)).clickable(onClick = ouvrirMiniatures),
            shape = RoundedCornerShape(50), color = MaterialTheme.colorScheme.surfaceContainerHigh, shadowElevation = 2.dp,
        ) {
            Text("${vm.liste.firstVisibleItemIndex + 1} / ${doc.nbPages}", Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                style = MaterialTheme.typography.labelLarge)
        }
    }
}

private val PALIERS = listOf(1f, 1.5f, 2f, 3f, 4f, 5f)

/** Poignée à droite pour aller vite n'importe où dans un long document. */
@Composable
private fun BarreDefilement(vm: AppVM, nbPages: Int, modifier: Modifier) {
    var tenue by remember { mutableStateOf(false) }
    val etat = vm.liste
    val premier = etat.firstVisibleItemIndex
    val taille = etat.layoutInfo.visibleItemsInfo.firstOrNull()?.size?.coerceAtLeast(1) ?: 1
    val fraction = ((premier + etat.firstVisibleItemScrollOffset.toFloat() / taille) / nbPages).coerceIn(0f, 1f)
    val hauteurPoignee = 56.dp
    BoxWithConstraints(modifier.fillMaxHeight().padding(vertical = 12.dp).width(36.dp)) {
        val hauteurPx = with(LocalDensity.current) { (maxHeight - hauteurPoignee).toPx() }.coerceAtLeast(1f)
        val y = (fraction * hauteurPx).roundToInt()
        fun allerA(yPoignee: Float) {
            val f = (yPoignee / hauteurPx).coerceIn(0f, 1f) * nbPages
            val index = f.toInt().coerceAtMost(nbPages - 1)
            etat.requestScrollToItem(index, ((f - index) * taille).roundToInt())
        }
        Box(
            Modifier.offset { IntOffset(0, y) }.size(36.dp, hauteurPoignee)
                .pointerInput(nbPages, hauteurPx) {
                    var position = 0f
                    detectVerticalDragGestures(
                        onDragStart = { tenue = true; position = y.toFloat() },
                        onDragEnd = { tenue = false },
                        onDragCancel = { tenue = false },
                    ) { change, dy ->
                        change.consume()
                        position += dy
                        allerA(position)
                    }
                },
            contentAlignment = Alignment.CenterEnd,
        ) {
            Box(
                Modifier.padding(end = 3.dp).size(if (tenue) 8.dp else 5.dp, hauteurPoignee - 12.dp).clip(RoundedCornerShape(50))
                    .background(MaterialTheme.colorScheme.primary.copy(alpha = if (tenue) 0.9f else 0.45f)),
            )
        }
        if (tenue) {
            Surface(
                Modifier.offset { IntOffset(0, y) }.offset(x = (-64).dp).padding(top = 12.dp),
                shape = RoundedCornerShape(50), color = MaterialTheme.colorScheme.primary,
            ) {
                Text("${premier + 1}", Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                    color = MaterialTheme.colorScheme.onPrimary, style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}

private fun DrawScope.rectPoints(r: android.graphics.RectF, e: Float): Pair<Offset, Size> =
    Offset(r.left * e, r.top * e) to Size(r.width() * e, r.height() * e)

@Composable
private fun VuePage(vm: AppVM, doc: DocumentPdf, i: Int, largeur: Dp, largeurVue: Dp) {
    val (lPt, hPt) = doc.tailles[i]
    val hauteur = largeur * (hPt / lPt)
    // netteté par paliers : pendant un zoom, l'image en place est agrandie au lieu d'être redessinée sans arrêt
    val palier = PALIERS.firstOrNull { it >= vm.zoom * 0.98f } ?: ZOOM_MAX
    val largeurVuePx = with(LocalDensity.current) { largeurVue.toPx() }
    val pixels = (largeurVuePx * palier).roundToInt().coerceAtMost(2400)
    val image by produceState<ImageBitmap?>(null, doc, i, pixels) {
        value = withContext(Dispatchers.IO) { runCatching { doc.image(i, pixels).asImageBitmap() }.getOrNull() }
    }
    val anonymiser = vm.mode == Mode.ANONYMISER
    val vibreur = LocalHapticFeedback.current
    val couleurs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxWidth().height(hauteur).clipToBounds()) {
        Box(
            Modifier
                .wrapContentWidth(Alignment.Start, unbounded = true)
                .width(largeur)
                .height(hauteur)
                .offset { IntOffset(vm.decalage.roundToInt(), 0) }
                .shadow(2.dp)
                .background(Color.White)
                .pointerInput(i) {
                    detectTapGestures(
                        onDoubleTap = { pos ->
                            // double appui : agrandit autour du doigt, ou revient à la largeur de l'écran
                            val item = vm.liste.layoutInfo.visibleItemsInfo.firstOrNull { it.index == i }
                            val y = (item?.offset ?: 0) - vm.liste.layoutInfo.viewportStartOffset + pos.y
                            val x = pos.x + vm.decalage
                            vm.zoomAutour(if (vm.zoom > 1.05f) 1f else 2.5f, x, y, x, y, largeurVuePx)
                        },
                        onLongPress = {},  // l'appui long sert à sélectionner (ci-dessous)
                        onTap = { pos -> vm.toucher(i, pos.x / size.width * lPt, pos.y / size.height * hPt) },
                    )
                }
                .pointerInput(i) {
                    detectDragGesturesAfterLongPress(
                        onDragStart = { pos ->
                            vibreur.performHapticFeedback(HapticFeedbackType.LongPress)
                            vm.debutGeste(i, pos.x / size.width * lPt, pos.y / size.height * hPt)
                        },
                        onDrag = { change, _ ->
                            change.consume()
                            vm.continuerGeste(i, change.position.x / size.width * lPt, change.position.y / size.height * hPt)
                        },
                        onDragEnd = { vm.finirGeste() },
                        onDragCancel = { vm.finirGeste() },
                    )
                },
        ) {
            image?.let { Image(it, contentDescription = "Page ${i + 1}", Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds) }
            val page = vm.pages.getOrNull(i)
            Canvas(Modifier.fillMaxSize()) {
                val e = size.width / lPt
                // surlignages (lecture)
                for (s in vm.surlignages) if (s.page == i) for (r in s.rects) {
                    val (o, t) = rectPoints(r, e)
                    drawRect(Jaune.copy(alpha = 0.42f), o, t)
                }
                // résultats de recherche (celui en cours plus marqué)
                if (page != null) {
                    vm.resultats.forEachIndexed { k, res ->
                        if (res.page != i) return@forEachIndexed
                        for (r in rectanglesMots(page, res.mots)) {
                            val (o, t) = rectPoints(r, e)
                            if (k == vm.rang) {
                                drawRect(couleurs.secondary.copy(alpha = 0.45f), o, t)
                                drawRect(couleurs.secondary, o, t, style = Stroke(width = 2f))
                            } else drawRect(couleurs.primary.copy(alpha = 0.22f), o, t)
                        }
                    }
                }
                // sélection en cours
                val sel = vm.selection
                if (sel != null && sel.page == i && page != null) {
                    for (r in rectanglesMots(page, sel.indices.toList())) {
                        val (o, t) = rectPoints(r, e)
                        drawRect(couleurs.primary.copy(alpha = 0.3f), o, t)
                    }
                }
                if (!anonymiser) return@Canvas
                val ecriture = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = android.graphics.Color.WHITE; typeface = Typeface.DEFAULT_BOLD }
                if (page != null) for (b in vm.bandes[i].orEmpty()) {
                    val entree = vm.entree(b.cle) ?: continue
                    for (r in rectangles(page, b)) {
                        val (o, t) = rectPoints(r, e)
                        if (!entree.masquee) {
                            drawRect(couleurs.secondary, o, t, style = Stroke(width = 1.5f, pathEffect = PathEffect.dashPathEffect(floatArrayOf(6f, 4f))))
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
                for ((n, r) in vm.zones) if (n == i) {
                    val (o, t) = rectPoints(r, e)
                    drawRect(Color.Black.copy(alpha = if (vm.voirDessous) 0.35f else 1f), o, t)
                }
                vm.zoneEnCours?.let { (n, r) ->
                    if (n != i) return@let
                    val propre = android.graphics.RectF(r).apply { sort() }
                    val (o, t) = rectPoints(propre, e)
                    drawRect(Color.Black.copy(alpha = 0.3f), o, t)
                    drawRect(couleurs.secondary, o, t, style = Stroke(width = 2f, pathEffect = PathEffect.dashPathEffect(floatArrayOf(8f, 5f))))
                }
            }
        }
    }
}

// ---------------------------------------------------------------------- feuilles du bas

@Composable
private fun Miniatures(vm: AppVM, doc: DocumentPdf, fermer: () -> Unit) {
    val portee = rememberCoroutineScope()
    val actuelle = vm.liste.firstVisibleItemIndex
    Column(Modifier.fillMaxWidth().fillMaxHeight(0.85f).padding(horizontal = 16.dp)) {
        Text("Pages", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(10.dp))
        LazyVerticalGrid(
            columns = GridCells.Adaptive(96.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            contentPadding = PaddingValues(bottom = 24.dp),
        ) {
            items(doc.nbPages) { i ->
                val (l, h) = doc.tailles[i]
                val vignette by produceState<ImageBitmap?>(null, doc, i) {
                    value = withContext(Dispatchers.IO) { runCatching { doc.image(i, 220).asImageBitmap() }.getOrNull() }
                }
                Column(
                    Modifier.clip(RoundedCornerShape(8.dp)).clickable {
                        fermer()
                        portee.launch { vm.liste.scrollToItem(i) }
                    }.padding(4.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Box(
                        Modifier.fillMaxWidth().aspectRatio(l / h)
                            .border(if (i == actuelle) 2.dp else 1.dp,
                                if (i == actuelle) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant)
                            .background(Color.White),
                    ) {
                        vignette?.let { Image(it, contentDescription = null, Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds) }
                    }
                    Spacer(Modifier.height(4.dp))
                    Text("${i + 1}", style = MaterialTheme.typography.labelMedium,
                        fontWeight = if (i == actuelle) FontWeight.Bold else FontWeight.Normal)
                }
            }
        }
    }
}

@Composable
private fun Apparence(vm: AppVM) {
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 24.dp)) {
        Text("Apparence", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
        Text("Les mêmes thèmes que Liasse sur ordinateur.", style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(12.dp))
        for (ligne in AMBIANCES.chunked(2)) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.padding(bottom = 10.dp)) {
                for (a in ligne) {
                    val choisi = vm.ambiance == a.cle
                    Column(
                        Modifier.weight(1f).clip(RoundedCornerShape(14.dp))
                            .border(if (choisi) 2.5.dp else 1.dp,
                                if (choisi) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant,
                                RoundedCornerShape(14.dp))
                            .clickable { vm.choisirAmbiance(a.cle) }
                            .padding(8.dp),
                    ) {
                        // aperçu : fond, carte, texte, couleur principale et secondaire
                        Box(Modifier.fillMaxWidth().height(64.dp).clip(RoundedCornerShape(9.dp)).background(Color(a.fond))) {
                            Column(
                                Modifier.padding(8.dp).fillMaxSize().clip(RoundedCornerShape(6.dp)).background(Color(a.carte)).padding(6.dp),
                            ) {
                                Text("Aa", color = Color(a.texte), fontWeight = FontWeight.Bold, fontSize = 13.sp)
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Box(Modifier.size(width = 26.dp, height = 8.dp).clip(CircleShape).background(Color(a.accent)))
                                    Spacer(Modifier.width(4.dp))
                                    Box(Modifier.size(8.dp).clip(CircleShape).background(Color(a.second)))
                                }
                            }
                        }
                        Spacer(Modifier.height(6.dp))
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(a.nom, style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f), maxLines = 1)
                            if (a.sombre) Text("sombre", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                if (ligne.size == 1) Spacer(Modifier.weight(1f))
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
            Column(Modifier.weight(1f)) {
                Text("Passer en sombre avec le téléphone", style = MaterialTheme.typography.bodyLarge)
                Text("Graphite la nuit si le thème choisi est clair", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Switch(checked = vm.suivreSysteme, onCheckedChange = { vm.changerSuivreSysteme(it) })
        }
        MiseAJour()
    }
}

/** Page des versions publiées : ouverte dans le navigateur, Liasse elle-même reste sans connexion. */
const val PAGE_TELECHARGEMENT = "https://github.com/Yvanov40/anonymiseur/releases/latest"

@Composable
private fun MiseAJour() {
    val ctx = LocalContext.current
    val version = remember {
        runCatching { ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionName }.getOrNull() ?: "?"
    }
    var erreur by remember { mutableStateOf(false) }
    Spacer(Modifier.height(20.dp))
    Text("Mise à jour", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
    Text(
        "Version installée : $version. Le bouton ouvre la page de téléchargement dans le navigateur : " +
            "Liasse elle-même n'a pas accès à Internet. Ouvrez ensuite le fichier « Liasse-…-Android.apk » " +
            "téléchargé : la nouvelle version remplace l'ancienne et garde vos réglages et vos récents.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    Spacer(Modifier.height(10.dp))
    OutlinedButton(onClick = {
        erreur = runCatching {
            ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(PAGE_TELECHARGEMENT)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }.isFailure
    }) { Text("Télécharger la dernière version") }
    if (erreur) Text("Aucun navigateur trouvé. Adresse : $PAGE_TELECHARGEMENT", style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.error)
}

@Composable
private fun Table(vm: AppVM, actions: Actions, fermer: () -> Unit) {
    var filtre by remember { mutableStateOf("") }
    var nouveau by remember { mutableStateOf("") }
    val portee = rememberCoroutineScope()
    Column(Modifier.fillMaxWidth().fillMaxHeight(0.9f).padding(horizontal = 16.dp)) {
        Text("Table de correspondance", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
        Text("Interrupteur : masquer ou laisser visible partout. Touchez une ligne pour la voir dans le document." +
            (vm.nomCle?.let { "\nClé reprise : $it (mêmes codes)." } ?: ""),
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
                        // première page où la valeur apparaît, dans ce document ou sinon dans un autre document ouvert
                        val (onglet, page) = vm.premiereApparition(e.def.cle) ?: (null to null)
                        if (onglet != null && page != null) {
                            fermer()
                            if (onglet !== vm.actif) {
                                vm.afficher(onglet)
                                vm.liste.requestScrollToItem(page)
                            } else portee.launch { vm.liste.animateScrollToItem(page) }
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
        HorizontalDivider()
        Text("La clé contient les vraies valeurs : gardez-la à part. Reprise plus tard (ici ou sur ordinateur), elle " +
            "redonne les mêmes codes et permet de remettre le PDF en clair.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 8.dp))
        Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = actions.exporterCle, modifier = Modifier.weight(1f)) { Text("Enregistrer la clé", maxLines = 1) }
            OutlinedButton(onClick = actions.reprendreCle, modifier = Modifier.weight(1f)) { Text("Reprendre une clé", maxLines = 1) }
        }
        TextButton(onClick = actions.exporterTable, modifier = Modifier.padding(bottom = 4.dp)) {
            Text("Table en tableur (.csv)")
        }
    }
}
