package fr.liasse.mobile

import android.app.Application
import android.content.Intent
import android.graphics.RectF
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.OutputStream
import kotlin.math.abs
import kotlin.math.roundToInt

enum class Mode { LECTURE, ANONYMISER }

const val ZOOM_MAX = 5f

/** Ligne de la table de correspondance affichée (la case « masquer » se change à la main). */
class Entree(val def: Definition) {
    var masquee by mutableStateOf(true)
    var occurrences by mutableIntStateOf(0)
}

/** Mots sélectionnés sur une page (indices du premier et du dernier, dans l'ordre de lecture). */
data class Selection(val page: Int, val debut: Int, val fin: Int) {
    val indices: IntRange get() = minOf(debut, fin)..maxOf(debut, fin)
}

/**
 * Document ouvert (un onglet). L'écran travaille sur les champs de l'AppVM ; l'état d'un onglet est rangé ici
 * quand on passe à un autre, puis remis quand on y revient.
 */
class Onglet(
    val document: DocumentPdf,
    /** Fichier Word / Excel / PowerPoint d'origine (le document affiché en est la conversion en PDF). */
    val origine: Pair<File, Genre>?,
    val dossier: File,
    val cle: String,
    val uri: String?,
) {
    var pages: List<TextePage> = emptyList()
    var bandes: Map<Int, List<Bande>> = emptyMap()
    var zones: List<Pair<Int, RectF>> = emptyList()
    var surlignages: List<Surlignage> = emptyList()
    var premiere = 0
    var decalagePremiere = 0
    var zoom = 1f
    var decalage = 0f
    var lecture: Job? = null
}

/** Résultat de recherche : mots trouvés sur une page. */
data class Resultat(val page: Int, val mots: List<Int>)

class AppVM(app: Application) : AndroidViewModel(app) {
    val reglages = Reglages(app)
    var ambiance by mutableStateOf(reglages.ambiance)
        private set
    var suivreSysteme by mutableStateOf(reglages.suivreSysteme)
        private set
    var recents by mutableStateOf(reglages.recents())
        private set

    /** Documents ouverts (onglets) : l'anonymisation est commune à tous (mêmes valeurs, mêmes codes). */
    val onglets = mutableStateListOf<Onglet>()
    var actif by mutableStateOf<Onglet?>(null)
        private set
    val document: DocumentPdf? get() = actif?.document
    var mode by mutableStateOf(Mode.LECTURE)
        private set
    var travail by mutableStateOf<String?>(null)   // analyse ou export en cours
    var lecture by mutableStateOf<String?>(null)   // lecture du texte en arrière-plan (recherche, sélection)
        private set
    var message by mutableStateOf<String?>(null)
    var voirDessous by mutableStateOf(false)
    var zoom by mutableFloatStateOf(1f)
    var decalage by mutableFloatStateOf(0f)        // défilement horizontal quand la page est agrandie
    var pages by mutableStateOf<List<TextePage>>(emptyList())
        private set
    var bandes by mutableStateOf<Map<Int, List<Bande>>>(emptyMap())
        private set
    val entrees = mutableStateListOf<Entree>()
    val liste = LazyListState()
    private var analysee = false

    // lecteur : recherche, sélection, surlignages
    var recherche by mutableStateOf<String?>(null)  // null : barre de recherche fermée
        private set
    var resultats by mutableStateOf<List<Resultat>>(emptyList())
        private set
    var rang by mutableIntStateOf(0)
        private set
    var selection by mutableStateOf<Selection?>(null)
    /** Page (et décalage en pixels) où l'écran doit défiler en douceur (l'animation se fait côté écran). */
    var defilerVers by mutableStateOf<Pair<Int, Int>?>(null)
    val surlignages = mutableStateListOf<Surlignage>()

    // caviardage : zones tracées au doigt, clé reprise, PDF exportés (pour la clé)
    var outilZone by mutableStateOf(false)
    val zones = mutableStateListOf<Pair<Int, RectF>>()
    var zoneEnCours by mutableStateOf<Pair<Int, RectF>?>(null)
        private set
    private var cleReprise: String? = null
    private var definitionsReprises: List<Definition> = emptyList()
    var nomCle by mutableStateOf<String?>(null)
        private set
    private val exports = mutableMapOf<String, Export>()
    /** Fichier de la clé enregistrée ou reprise : complété tout seul à chaque export. */
    private var cleUri: Uri? = null
    /** Fichier Word / Excel / PowerPoint d'origine du document affiché. */
    val origine: Pair<File, Genre>? get() = actif?.origine
    var aPartager by mutableStateOf<List<File>>(emptyList())    // fichier prêt : l'écran ouvre « Partager »

    private val detecteur by lazy {
        val a = getApplication<Application>().assets
        Detecteur(
            a.open("mots_courants.txt").bufferedReader().readLines(),
            a.open("villes.txt").bufferedReader().readLines(),
        )
    }

    fun entree(cle: String): Entree? = entrees.firstOrNull { it.def.cle == cle }

    // ------------------------------------------------------------------ apparence

    fun choisirAmbiance(cle: String) {
        ambiance = cle
        reglages.ambiance = cle
    }

    fun changerSuivreSysteme(v: Boolean) {
        suivreSysteme = v
        reglages.suivreSysteme = v
    }

    // ------------------------------------------------------------------ ouverture

    init {
        // copies privées laissées par une session précédente
        File(app.cacheDir, "documents").listFiles()?.forEach { it.deleteRecursively() }
    }

    fun ouvrir(uri: Uri) = ouvrir(listOf(uri))

    /** Ouvre un ou plusieurs documents, chacun dans son onglet (celui déjà ouvert est simplement affiché). */
    fun ouvrir(uris: List<Uri>) {
        viewModelScope.launch {
            val ctx = getApplication<Application>()
            val messages = mutableListOf<String>()
            var ajoutes = 0
            for ((rang, uri) in uris.withIndex()) {
                val deja = onglets.firstOrNull { it.uri == uri.toString() }
                if (deja != null) { afficher(deja); continue }
                travail = if (uris.size > 1) "Ouverture ${rang + 1}/${uris.size}…" else "Ouverture…"
                val res = withContext(Dispatchers.IO) {
                    runCatching {
                        var nom = uri.lastPathSegment?.substringAfterLast('/')?.takeIf { it.isNotBlank() } ?: "document"
                        ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                            if (c.moveToFirst()) c.getString(0)?.let { nom = it }
                        }
                        // copie privée : le document reste lisible même si l'application d'origine retire l'accès
                        val dossier = File(ctx.cacheDir, "documents/${System.nanoTime()}").apply { mkdirs() }
                        try {
                            val brut = File(dossier, "source")
                            ctx.contentResolver.openInputStream(uri)!!.use { e -> brut.outputStream().use { e.copyTo(it) } }
                            val copie = File(dossier, "document.pdf")
                            // Word, PowerPoint, Excel, images… : converti en PDF automatiquement
                            val genre = Conversion.versPdf(brut, nom, ctx.contentResolver.getType(uri), copie)
                            // Word, Excel, PowerPoint : l'original est gardé pour l'export dans son format
                            val original = Office.extension(genre)?.let { ext -> File(dossier, "original.$ext").also { brut.renameTo(it) } }
                            brut.delete()
                            if (genre != Genre.PDF || nom.lowercase().endsWith(".pdf")) nom = nom.substringBeforeLast('.').ifBlank { nom }
                            val d = DocumentPdf(copie, nom)
                            Onglet(d, original?.let { it to genre }, dossier, "${d.nom}|${copie.length()}", uri.toString()) to genre
                        } catch (e: Throwable) {
                            dossier.deleteRecursively()
                            throw e
                        }
                    }
                }
                res.onSuccess { (o, genre) ->
                    o.premiere = reglages.page(o.cle).coerceIn(0, o.document.nbPages - 1)
                    onglets += o
                    ajoutes++
                    afficher(o)
                    if (uri.scheme == "content") {
                        runCatching { ctx.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
                        recents = reglages.noterRecent(Recent(uri.toString(), o.document.nom, System.currentTimeMillis(), o.document.nbPages))
                    }
                    if (genre != Genre.PDF) {
                        messages += if (genre == Genre.IMAGE) "Image convertie en PDF : le texte est lu par reconnaissance (OCR)."
                        else "Document ${genre.libelle} converti en PDF pour l'affichage (l'export peut le garder en ${genre.libelle})."
                    }
                    lireTexte(o)
                }.onFailure {
                    messages += if (it is FormatNonPrisEnCharge) it.message ?: "Format non pris en charge."
                    else if (recents.any { r -> r.uri == uri.toString() }) {
                        recents = reglages.retirerRecent(uri.toString())
                        "Ce document n'est plus accessible (déplacé ou supprimé) : retiré des récents."
                    } else "Un fichier ne peut pas être ouvert (fichier abîmé ou protégé par un mot de passe)."
                }
            }
            travail = null
            if (ajoutes > 1) messages.add(0, "$ajoutes documents ouverts : l'anonymisation est commune à tous.")
            if (messages.isNotEmpty()) message = messages.distinct().joinToString("\n")
            if (ajoutes > 0 && mode == Mode.ANONYMISER) analyser()
        }
    }

    /** Range l'état du document affiché dans son onglet (avant d'en afficher un autre ou de tout exporter). */
    private fun ranger() {
        val o = actif ?: return
        o.pages = pages
        o.bandes = bandes
        o.zones = zones.toList()
        o.surlignages = surlignages.toList()
        o.premiere = liste.firstVisibleItemIndex
        o.decalagePremiere = liste.firstVisibleItemScrollOffset
        o.zoom = zoom
        o.decalage = decalage
    }

    /** Affiche un des documents ouverts. */
    fun afficher(o: Onglet) {
        if (o === actif) return
        ranger()
        actif = o
        pages = o.pages
        bandes = o.bandes
        zones.clear(); zones.addAll(o.zones)
        surlignages.clear(); surlignages.addAll(o.surlignages)
        selection = null; zoneEnCours = null
        zoom = o.zoom; decalage = o.decalage
        lecture = if (o.pages.isEmpty() && o.lecture?.isActive == true) "Lecture du texte…" else null
        liste.requestScrollToItem(o.premiere, o.decalagePremiere)
        recherche?.let { chercher(it) }
    }

    fun ouvrirRecent(r: Recent) = ouvrir(listOf(Uri.parse(r.uri)))

    fun rafraichirRecents() {
        recents = reglages.recents()
    }

    fun oublierRecent(r: Recent) {
        recents = reglages.retirerRecent(r.uri)
    }

    /** Ferme le document affiché ; les autres restent ouverts. */
    fun fermerDocument() {
        val o = actif ?: return
        fermer(o)
    }

    fun fermer(o: Onglet) {
        val rang = onglets.indexOf(o)
        if (rang < 0) return
        if (o === actif) ranger()
        o.lecture?.cancel()
        o.document.fermer()
        o.dossier.deleteRecursively()
        onglets.removeAt(rang)
        if (o === actif) {
            actif = null
            pages = emptyList(); bandes = emptyMap(); surlignages.clear(); zones.clear()
            selection = null; lecture = null
            onglets.getOrNull(minOf(rang, onglets.size - 1))?.let { afficher(it) }
        }
        if (onglets.isEmpty()) {
            entrees.clear(); analysee = false
            fermerRecherche()
        } else if (analysee) {
            analyser()  // valeurs du document fermé retirées de la table
        }
    }

    fun toutFermer() {
        onglets.toList().forEach { fermer(it) }
    }

    fun noterPage(page: Int) {
        actif?.let { reglages.noterPage(it.cle, page) }
    }

    /** Texte de toutes les pages, lu en arrière-plan dès l'ouverture (recherche, sélection, anonymisation). */
    private fun lireTexte(o: Onglet) {
        o.lecture = viewModelScope.launch {
            if (actif === o) lecture = "Lecture du texte…"
            val lus = withContext(Dispatchers.Default) {
                o.document.lireMots { t -> viewModelScope.launch { if (actif === o) lecture = t } }
            }
            o.pages = lus
            if (actif === o) {
                pages = lus
                lecture = null
                recherche?.let { chercher(it) }
            }
        }
    }

    fun choisirMode(m: Mode) {
        mode = m
        selection = null
        if (m == Mode.LECTURE) outilZone = false
        if (m == Mode.ANONYMISER && !analysee) analyser()
    }

    private var tacheAnalyse: Job? = null

    /**
     * Recherche des données dans TOUS les documents ouverts : une seule table, mêmes codes partout. Les valeurs
     * ajoutées à la main et celles de la clé reprise sont gardées si elles sont encore dans un des documents.
     */
    private fun analyser() {
        if (onglets.isEmpty()) return
        analysee = true
        tacheAnalyse?.cancel()
        tacheAnalyse = viewModelScope.launch {
            travail = "Lecture des documents…"
            for (o in onglets.toList()) {
                o.lecture?.join()
                if (o.pages.isEmpty() && o in onglets) {  // lecture interrompue : on la refait ici
                    o.pages = withContext(Dispatchers.Default) {
                        o.document.lireMots { t -> viewModelScope.launch { travail = "${o.document.nom} : $t" } }
                    }
                    if (actif === o) { pages = o.pages; lecture = null }
                }
            }
            travail = "Recherche des données personnelles…"
            val docs = onglets.toList()
            val reprises = definitionsReprises
            val connues = entrees.map { it.def }
            val etats = entrees.associate { it.def.cle to it.masquee }
            val defs = withContext(Dispatchers.Default) {
                val existantes = reprises.filter { r -> connues.none { it.cle == r.cle } } + connues
                val trouvees = detecteur.definitions(detecteur.detecter(docs.flatMap { it.pages }), existantes)
                // valeurs déjà connues : gardées seulement si elles sont dans un des documents ouverts
                val presentes = docs.flatMap { o -> detecteur.balayer(o.pages, existantes).values.flatten().map { it.cle } }.toSet()
                trouvees.filter { it !in existantes || it.cle in presentes }
            }
            entrees.clear()
            entrees.addAll(defs.map { d -> Entree(d).also { e -> etats[d.cle]?.let { e.masquee = it } } })
            rebalayer()
            travail = null
            val dans = if (docs.size > 1) " dans les ${docs.size} documents" else ""
            message = if (entrees.isEmpty()) "Aucune donnée trouvée : touchez un mot pour le masquer."
            else "${entrees.size} donnée(s) masquée(s)$dans. Touchez un mot pour le masquer ou le démasquer."
        }
    }

    /** Bandes de chaque document ouvert d'après la table, et nombre d'occurrences (tous documents confondus). */
    private suspend fun rebalayer() {
        ranger()
        val defs = entrees.map { it.def }
        val docs = onglets.toList()
        val res = withContext(Dispatchers.Default) { docs.map { detecteur.balayer(it.pages, defs) } }
        docs.zip(res).forEach { (o, b) -> o.bandes = b }
        actif?.let { bandes = it.bandes }
        val compte = res.flatMap { it.values.flatten() }.groupingBy { it.cle }.eachCount()
        entrees.forEach { it.occurrences = compte[it.def.cle] ?: 0 }
    }

    /** Document et page où une valeur de la table apparaît d'abord (le document affiché en priorité). */
    fun premiereApparition(cle: String): Pair<Onglet, Int>? {
        val ordre = listOfNotNull(actif) + onglets.filter { it !== actif }
        for (o in ordre) {
            val b = if (o === actif) bandes else o.bandes
            b.entries.sortedBy { it.key }.firstOrNull { (_, l) -> l.any { it.cle == cle } }?.let { return o to it.key }
        }
        return null
    }

    /** Ajoute une valeur à masquer (saisie dans la table, mot touché ou texte sélectionné). */
    fun ajouter(type: String, valeur: String) {
        val v = valeur.trim().trim('.', ',', ';', ':', '(', ')', '«', '»', '"')
        if (v.length < 2 || pages.isEmpty()) return
        val existante = entree(valeurNormale(v))
        if (existante != null) {
            existante.masquee = true
            return
        }
        viewModelScope.launch {
            val connues = entrees.map { it.def }
            val defs = withContext(Dispatchers.Default) {
                detecteur.definitions(listOf(Trouve(type, v, 0, 0)), definitionsReprises.filter { d -> connues.none { it.cle == d.cle } } + connues)
            }
            val nouvelle = defs.last()
            entrees += Entree(nouvelle)
            rebalayer()
            message = "« $v » masqué partout (${nouvelle.code}, ${entree(nouvelle.cle)?.occurrences ?: 0} fois)."
        }
    }

    // ------------------------------------------------------------------ toucher, sélectionner, tracer

    private fun motSous(page: Int, x: Float, y: Float): Int? {
        val p = pages.getOrNull(page) ?: return null
        val i = p.mots.indexOfFirst { x >= it.x0 - 2 && x <= it.x1 + 2 && y >= it.y0 - 2 && y <= it.y1 + 2 }
        return i.takeIf { it >= 0 }
    }

    /** Mot le plus proche du doigt (la ligne compte d'abord, puis la distance en largeur). */
    private fun motProche(page: Int, x: Float, y: Float): Int? {
        val p = pages.getOrNull(page) ?: return null
        var meilleur: Int? = null
        var distance = Float.MAX_VALUE
        p.mots.forEachIndexed { k, m ->
            val dy = if (y >= m.y0 - 1 && y <= m.y1 + 1) 0f else minOf(abs(y - m.y0), abs(y - m.y1)) * 4f + 1000f
            val dx = if (x >= m.x0 && x <= m.x1) 0f else minOf(abs(x - m.x0), abs(x - m.x1))
            if (dx + dy < distance) {
                distance = dx + dy
                meilleur = k
            }
        }
        return meilleur
    }

    /** Toucher court (coordonnées en points). Lecture : retire un surlignage. Anonymiser : masque ou démasque. */
    fun toucher(page: Int, x: Float, y: Float) {
        if (selection != null) {
            selection = null
            return
        }
        if (mode == Mode.LECTURE) {
            val s = surlignages.lastOrNull { it.page == page && it.rects.any { r -> r.contains(x, y) } }
            if (s != null) {
                surlignages.remove(s)
                message = "Surlignage retiré."
            }
            return
        }
        zones.lastOrNull { it.first == page && it.second.contains(x, y) }?.let {
            zones.remove(it)
            message = "Zone démasquée."
            return
        }
        val i = motSous(page, x, y) ?: return
        val p = pages[page]
        val bande = bandes[page].orEmpty().firstOrNull { i in it.mots }
        if (bande != null) {
            entree(bande.cle)?.let { it.masquee = !it.masquee }
        } else {
            ajouter("AUTRE", p.mots[i].texte)
        }
    }

    /** Appui long : sélection de texte, ou début d'une zone à masquer (outil « Zone »). */
    fun debutGeste(page: Int, x: Float, y: Float) {
        if (mode == Mode.ANONYMISER && outilZone) {
            zoneEnCours = page to RectF(x, y, x, y)
            return
        }
        val k = motProche(page, x, y)
        if (k == null) {
            message = if (lecture != null) "Lecture du texte en cours, réessayez dans un instant."
            else "Pas de texte lisible sur cette page."
            return
        }
        selection = Selection(page, k, k)
    }

    fun continuerGeste(page: Int, x: Float, y: Float) {
        val z = zoneEnCours
        if (z != null) {
            if (z.first == page) zoneEnCours = page to RectF(z.second.left, z.second.top, x, y)
            return
        }
        val s = selection ?: return
        if (s.page != page) return
        val k = motProche(page, x, y) ?: return
        if (k != s.fin) selection = s.copy(fin = k)
    }

    fun finirGeste() {
        val (n, r) = zoneEnCours ?: return
        zoneEnCours = null
        val propre = RectF(r).apply { sort() }
        if (propre.width() > 3 && propre.height() > 3) {
            zones += n to propre
            message = "Zone masquée (touchez-la pour la démasquer)."
        }
    }

    fun texteSelection(): String {
        val s = selection ?: return ""
        val p = pages.getOrNull(s.page) ?: return ""
        val lignes = mutableListOf<StringBuilder>()
        var precedent: Mot? = null
        for (i in s.indices) {
            val m = p.mots[i]
            val avant = precedent
            if (avant == null || !TextePage.memeLigne(avant, m)) lignes += StringBuilder(m.texte)
            else lignes.last().append(' ').append(m.texte)
            precedent = m
        }
        return lignes.joinToString("\n")
    }

    fun surlignerSelection() {
        val s = selection ?: return
        val p = pages.getOrNull(s.page) ?: return
        surlignages += Surlignage(s.page, rectanglesMots(p, s.indices.toList()))
        selection = null
        message = "Surligné. Menu ⋮ › « Enregistrer une copie » pour le garder dans le PDF."
    }

    fun masquerSelection() {
        val t = texteSelection().replace("\n", " ")
        selection = null
        if (t.isBlank()) return
        if (mode != Mode.ANONYMISER) choisirMode(Mode.ANONYMISER)
        viewModelScope.launch {
            actif?.lecture?.join()
            while (travail != null) delay(150)
            ajouter("AUTRE", t)
        }
    }

    // ------------------------------------------------------------------ recherche

    fun ouvrirRecherche() {
        recherche = recherche ?: ""
    }

    fun fermerRecherche() {
        recherche = null
        resultats = emptyList()
        rang = 0
    }

    fun chercher(texte: String) {
        recherche = texte
        val q = sansAccents(texte.trim()).lowercase()
        if (q.length < 2) {
            resultats = emptyList()
            return
        }
        val trouves = mutableListOf<Resultat>()
        for (p in pages) {
            val t = sansAccents(p.texte).lowercase()
            var d = t.indexOf(q)
            while (d >= 0) {
                val mots = p.motsEntre(d, d + q.length)
                if (mots.isNotEmpty()) trouves += Resultat(p.numero, mots)
                d = t.indexOf(q, d + q.length)
            }
        }
        resultats = trouves
        rang = 0
        allerAuResultat(0)
    }

    fun allerAuResultat(delta: Int) {
        if (resultats.isEmpty()) return
        rang = Math.floorMod(rang + delta, resultats.size)
        val r = resultats[rang]
        viewModelScope.launch {
            val doc = document ?: return@launch
            val p = pages.getOrNull(r.page) ?: return@launch
            val m = p.mots[r.mots.first()]
            val (lPt, hPt) = doc.tailles[r.page]
            // le mot trouvé au premier quart de l'écran (hauteur affichée de la page déduite de sa largeur)
            val vue = liste.layoutInfo.viewportSize
            val hauteurPage = vue.width * zoom * hPt / lPt
            val decale = (hauteurPage * m.y0 / hPt - vue.height / 4f).toInt()
            defilerVers = r.page to decale.coerceAtLeast(0)
        }
    }

    /**
     * Zoom qui garde sous les doigts le point touché : le point (deX, deY) de l'écran vient en (versX, versY).
     * x : depuis le bord gauche des pages ; y : depuis le haut de la liste (marge comprise).
     */
    fun zoomAutour(nouveau: Float, deX: Float, deY: Float, versX: Float, versY: Float, largeurVue: Float) {
        val z2 = nouveau.coerceIn(1f, ZOOM_MAX)
        val f = z2 / zoom
        val info = liste.layoutInfo
        val yDe = deY + info.viewportStartOffset
        val yVers = versY + info.viewportStartOffset
        val item = info.visibleItemsInfo.lastOrNull { it.offset <= yDe } ?: info.visibleItemsInfo.firstOrNull()
        if (item != null) {
            val dedans = yDe - item.offset
            liste.requestScrollToItem(item.index, (dedans * f - yVers).roundToInt())
        }
        zoom = z2
        decalage = (versX - (deX - decalage) * f).coerceIn(-(largeurVue * z2 - largeurVue), 0f)
    }

    /** Déplacement au doigt : horizontal (page agrandie) ; renvoie la part horizontale effectivement prise. */
    fun deplacerX(dx: Float, largeurVue: Float): Float {
        val avant = decalage
        decalage = (decalage + dx).coerceIn(-(largeurVue * zoom - largeurVue), 0f)
        return decalage - avant
    }

    // ------------------------------------------------------------------ enregistrer, exporter, partager

    /** Copie du PDF avec les surlignages. */
    fun enregistrerCopie(uri: Uri) {
        val doc = document ?: return
        val liste = surlignages.toList()
        viewModelScope.launch {
            travail = "Enregistrement…"
            val res = withContext(Dispatchers.IO) {
                runCatching {
                    getApplication<Application>().contentResolver.openOutputStream(uri)!!.use { enregistrerSurlignages(doc.fichier, liste, it) }
                }
            }
            travail = null
            message = res.fold({ "Copie enregistrée (${liste.size} surlignage(s))." }, { "L'enregistrement a échoué : ${it.message}" })
        }
    }

    val nomExport: String get() = actif?.let { nomPdf(it) } ?: "document_caviarde.pdf"
    val nomExportOffice: String get() = actif?.let { nomOffice(it) } ?: "document_anonymise.docx"

    private fun nomPdf(o: Onglet) = "${o.document.nom}_caviarde.pdf"
    private fun nomOffice(o: Onglet) = "${o.document.nom}_anonymise.${o.origine?.second?.let { Office.extension(it) } ?: "docx"}"

    /** Nom et type du fichier exporté « dans son format » : Word / Excel / PowerPoint gardés, le reste en PDF. */
    private fun exportFormat(o: Onglet): Pair<String, String> =
        if (o.origine != null) nomOffice(o) to Office.mime(o.origine.second) else nomPdf(o) to "application/pdf"

    /** PDF caviardé d'un document ouvert (bandes noires codées) ; ses bandes sont notées dans la clé. */
    private suspend fun exporterVers(o: Onglet, sortie: () -> OutputStream, nom: String, uri: Uri? = null): Result<Int> {
        ranger()
        val doc = o.document
        val masquees = entrees.filter { it.masquee }.associate { it.def.cle to it.def.code }
        val zonesPages = o.zones.groupBy({ it.first }, { it.second })
        val lus = o.pages
        val bd = o.bandes
        travail = "Export de ${doc.nom}…"
        val res = withContext(Dispatchers.IO) {
            runCatching {
                // empreinte du fichier produit : la clé le retrouve même s'il est renommé
                val empreinte = java.security.MessageDigest.getInstance("SHA-256")
                val positions = java.security.DigestOutputStream(sortie(), empreinte).use { s ->
                    exporterPdf(doc, lus, bd, masquees, s, zonesPages) { t -> viewModelScope.launch { travail = t } }
                }
                // nom réellement choisi dans la fenêtre d'enregistrement (s'il a été changé)
                var nomReel = nom
                if (uri != null) runCatching {
                    getApplication<Application>().contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                        if (c.moveToFirst()) c.getString(0)?.takeIf { it.isNotBlank() }?.let { nomReel = it }
                    }
                }
                exports[nomReel] = Export(doc.nbPages, positions, empreinte.digest().joinToString("") { "%02x".format(it) })
                masquees.size + zonesPages.values.sumOf { it.size }
            }
        }
        travail = null
        return res
    }

    /** Word / Excel / PowerPoint anonymisé : chaque valeur masquée devient son code ([P1]…), mise en forme gardée. */
    private suspend fun exporterOfficeVers(o: Onglet, sortie: () -> OutputStream): Result<Int> {
        val (fichier, genre) = o.origine ?: return Result.failure(IllegalStateException("pas de document Office"))
        val defs = entrees.filter { it.masquee }.map { it.def }
        travail = "Export de ${o.document.nom} (${genre.libelle})…"
        val res = withContext(Dispatchers.IO) {
            runCatching { sortie().use { Office.exporter(fichier, genre, detecteur.remplacements(defs), it) } }
        }
        travail = null
        return res
    }

    /** Exporte un document dans son format d'origine (Office) ou en PDF. */
    private suspend fun exporterDansSonFormat(o: Onglet, sortie: () -> OutputStream, nom: String, uri: Uri?): Result<Int> =
        if (o.origine != null) exporterOfficeVers(o, sortie) else exporterVers(o, sortie, nom, uri)

    fun exporter(uri: Uri, nom: String = nomExport) {
        val o = actif ?: return
        viewModelScope.launch {
            val res = exporterVers(o, { getApplication<Application>().contentResolver.openOutputStream(uri)!! }, nom, uri)
            message = res.fold({ n -> "PDF anonymisé enregistré ($n élément(s) masqué(s)). " + completerCle() },
                { "L'export a échoué : ${it.message}" })
        }
    }

    private fun dossierPartage(): File =
        File(getApplication<Application>().cacheDir, "partage").apply { mkdirs(); listFiles()?.forEach { it.delete() } }

    /** Export dans un fichier temporaire, puis la fenêtre « Partager » d'Android (messagerie, mail, Drive…). */
    fun partager() {
        val o = actif ?: return
        viewModelScope.launch {
            val f = File(dossierPartage(), nomPdf(o))
            val res = exporterVers(o, { f.outputStream() }, f.name)
            res.onSuccess { aPartager = listOf(f); message = completerCle() }.onFailure { message = "L'export a échoué : ${it.message}" }
        }
    }

    private fun phraseOffice(o: Onglet, n: Int): String {
        val genre = o.origine?.second?.libelle ?: "Office"
        val zonesNote = if (o.zones.isNotEmpty()) " Les zones tracées à la main ne s'appliquent qu'au PDF." else ""
        return "$genre anonymisé enregistré ($n remplacement(s) par les codes [P1]…).$zonesNote "
    }

    fun exporterOffice(uri: Uri) {
        val o = actif ?: return
        viewModelScope.launch {
            ranger()
            val res = exporterOfficeVers(o) { getApplication<Application>().contentResolver.openOutputStream(uri, "wt")!! }
            message = res.fold({ n -> phraseOffice(o, n) + completerCle() }, { "L'export a échoué : ${it.message}" })
        }
    }

    fun partagerOffice() {
        val o = actif ?: return
        viewModelScope.launch {
            val f = File(dossierPartage(), nomOffice(o))
            val res = exporterOfficeVers(o) { f.outputStream() }
            res.onSuccess { aPartager = listOf(f); message = completerCle() }.onFailure { message = "L'export a échoué : ${it.message}" }
        }
    }

    /**
     * Tous les documents ouverts, chacun dans son format (Word, Excel, PowerPoint gardés ; le reste en PDF caviardé),
     * avec les mêmes codes partout. [creer] fabrique le fichier de sortie (nom, type) -> (flux, adresse éventuelle).
     * Renvoie la phrase à afficher.
     */
    suspend fun exporterTousVers(creer: (String, String) -> Pair<() -> OutputStream, Uri?>?): String {
        ranger()
        var ok = 0
        val echecs = mutableListOf<String>()
        for (o in onglets.toList()) {
            val (nom, mime) = exportFormat(o)
            val cible = withContext(Dispatchers.IO) { runCatching { creer(nom, mime) }.getOrNull() }
            if (cible == null) { echecs += o.document.nom; continue }
            exporterDansSonFormat(o, cible.first, nom, cible.second).onSuccess { ok++ }.onFailure { echecs += o.document.nom }
        }
        val zonesNote = if (onglets.any { it.origine != null && it.zones.isNotEmpty() }) " Les zones tracées à la main ne s'appliquent qu'aux PDF." else ""
        val echec = if (echecs.isEmpty()) "" else " Échec pour : ${echecs.joinToString(", ")}."
        return "$ok document(s) anonymisé(s), mêmes codes partout.$echec$zonesNote " + completerCle()
    }

    /** Tous les documents dans un dossier choisi (ACTION_OPEN_DOCUMENT_TREE). */
    fun exporterTout(dossier: Uri) {
        viewModelScope.launch {
            val r = getApplication<Application>().contentResolver
            val parent = DocumentsContract.buildDocumentUriUsingTree(dossier, DocumentsContract.getTreeDocumentId(dossier))
            message = exporterTousVers { nom, mime ->
                val uri = DocumentsContract.createDocument(r, parent, mime, nom) ?: return@exporterTousVers null
                Pair({ r.openOutputStream(uri, "wt")!! }, uri)
            }
        }
    }

    /** Tous les documents anonymisés dans la fenêtre « Partager » (envoi groupé). */
    fun partagerTout() {
        viewModelScope.launch {
            val dossier = dossierPartage()
            val fichiers = mutableListOf<File>()
            val phrase = exporterTousVers { nom, _ ->
                // deux documents du même nom : le second est numéroté
                var f = File(dossier, nom)
                var n = 2
                while (f.exists() || f in fichiers) { f = File(dossier, nom.substringBeforeLast('.') + " ($n)." + nom.substringAfterLast('.')); n++ }
                fichiers += f
                Pair({ f.outputStream() }, null)
            }
            val prets = fichiers.filter { it.exists() && it.length() > 0 }
            if (prets.isNotEmpty()) aPartager = prets
            message = phrase
        }
    }

    /** Toutes les valeurs connues : celles de la clé reprise, puis celles des documents ouverts. */
    private fun toutesLesDefinitions(): List<Definition> {
        val doc = entrees.map { it.def }
        return definitionsReprises.filter { d -> doc.none { it.cle == d.cle } } + doc
    }

    /** Clé de pseudonymes (même format que Liasse sur ordinateur) : à garder à part, elle contient les vraies valeurs. */
    fun exporterCle(uri: Uri) {
        val defs = toutesLesDefinitions()
        viewModelScope.launch {
            val res = withContext(Dispatchers.IO) {
                runCatching {
                    val texte = Cle.ecrire(defs, exports, cleReprise)
                    getApplication<Application>().contentResolver.openOutputStream(uri, "wt")!!.use { it.write(texte.toByteArray(Charsets.UTF_8)) }
                    texte
                }
            }
            res.onSuccess { cleReprise = it; retenirCle(uri) }
            message = res.fold({
                if (exports.isEmpty()) "Clé enregistrée. Aucun PDF exporté pour l'instant : elle sera complétée toute seule " +
                    "à l'export (position des bandes, pour la remise en clair)."
                else "Clé enregistrée avec ${exports.size} PDF exporté(s) : remise en clair possible avec Liasse sur ordinateur."
            }, { "Échec : ${it.message}" })
        }
    }

    private fun retenirCle(uri: Uri) {
        cleUri = uri
        runCatching {
            getApplication<Application>().contentResolver.takePersistableUriPermission(uri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
    }

    /**
     * Ajoute le PDF qui vient d'être exporté à la clé déjà enregistrée ou reprise (relue d'abord : rien n'est perdu).
     * Renvoie la phrase à afficher.
     */
    private suspend fun completerCle(): String {
        val uri = cleUri ?: return "Enregistrez maintenant la clé (table › « Enregistrer la clé ») : elle garde la position " +
            "des bandes pour remettre ce PDF en clair."
        val defs = toutesLesDefinitions()
        val res = withContext(Dispatchers.IO) {
            runCatching {
                val r = getApplication<Application>().contentResolver
                val actuelle = runCatching { r.openInputStream(uri)!!.use { it.readBytes().toString(Charsets.UTF_8) } }.getOrNull() ?: cleReprise
                val texte = Cle.ecrire(defs, exports, actuelle)
                r.openOutputStream(uri, "wt")!!.use { it.write(texte.toByteArray(Charsets.UTF_8)) }
                texte
            }
        }
        return res.fold({ cleReprise = it; "Clé « ${nomCle ?: Cle.NOM} » complétée." }, {
            cleUri = null
            "La clé n'a pas pu être complétée : enregistrez-la (table › « Enregistrer la clé »)."
        })
    }

    /** Reprend une clé (d'ordinateur ou du téléphone) : mêmes codes pour les mêmes valeurs, numérotation qui suit. */
    fun reprendreCle(uri: Uri) {
        viewModelScope.launch {
            val ctx = getApplication<Application>()
            val res = withContext(Dispatchers.IO) {
                runCatching {
                    var nom = "clé"
                    ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                        if (c.moveToFirst()) c.getString(0)?.let { nom = it }
                    }
                    val texte = ctx.contentResolver.openInputStream(uri)!!.use { it.readBytes().toString(Charsets.UTF_8) }
                    Triple(nom, texte, Cle.lire(texte))
                }
            }
            res.onSuccess { (nom, texte, defs) ->
                cleReprise = texte
                retenirCle(uri)
                definitionsReprises = defs
                nomCle = nom
                entrees.clear()  // codes de la clé reprise : ils remplacent ceux déjà attribués
                if (document != null && mode == Mode.ANONYMISER) analyser() else analysee = false
                message = "Clé reprise : ${defs.size} valeur(s) connue(s), mêmes codes qu'avant."
            }.onFailure { message = "Ce fichier n'est pas une clé de Liasse (${it.message})." }
        }
    }

    /** Table de correspondance en tableur (CSV). */
    fun exporterTable(uri: Uri) {
        viewModelScope.launch {
            val res = withContext(Dispatchers.IO) {
                runCatching {
                    getApplication<Application>().contentResolver.openOutputStream(uri)!!.bufferedWriter(Charsets.UTF_8).use { w ->
                        w.write("﻿Code;Type;Valeur;Occurrences;Masquée\n")
                        for (e in entrees) {
                            val v = e.def.valeur.replace("\"", "\"\"")
                            w.write("${e.def.code};${NOMS_TYPES[e.def.type] ?: e.def.type};\"$v\";${e.occurrences};${if (e.masquee) "oui" else "non"}\n")
                        }
                    }
                }
            }
            message = res.fold({ "Table de correspondance enregistrée." }, { "Échec : ${it.message}" })
        }
    }

    override fun onCleared() {
        document?.fermer()
    }
}
