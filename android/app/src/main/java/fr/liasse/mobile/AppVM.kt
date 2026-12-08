package fr.liasse.mobile

import android.app.Application
import android.net.Uri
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
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

enum class Mode { LECTURE, ANONYMISER }

/** Ligne de la table de correspondance affichée (la case « masquer » se change à la main). */
class Entree(val def: Definition) {
    var masquee by mutableStateOf(true)
    var occurrences by mutableIntStateOf(0)
}

class AppVM(app: Application) : AndroidViewModel(app) {
    var document by mutableStateOf<DocumentPdf?>(null)
        private set
    var mode by mutableStateOf(Mode.LECTURE)
        private set
    var travail by mutableStateOf<String?>(null)   // analyse ou export en cours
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

    private val detecteur by lazy {
        val a = getApplication<Application>().assets
        Detecteur(
            a.open("mots_courants.txt").bufferedReader().readLines(),
            a.open("villes.txt").bufferedReader().readLines(),
        )
    }

    fun entree(cle: String): Entree? = entrees.firstOrNull { it.def.cle == cle }

    fun ouvrir(uri: Uri) {
        viewModelScope.launch {
            travail = "Ouverture…"
            val res = withContext(Dispatchers.IO) {
                runCatching {
                    val ctx = getApplication<Application>()
                    var nom = uri.lastPathSegment?.substringAfterLast('/')?.takeIf { it.isNotBlank() } ?: "document"
                    ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                        if (c.moveToFirst()) c.getString(0)?.let { nom = it }
                    }
                    nom = nom.removeSuffix(".pdf").removeSuffix(".PDF")
                    // copie privée : le PDF reste lisible même si l'application d'origine retire l'accès
                    val dossier = File(ctx.cacheDir, "documents").apply { mkdirs() }
                    dossier.listFiles()?.forEach { it.delete() }
                    val copie = File(dossier, "${System.currentTimeMillis()}.pdf")
                    ctx.contentResolver.openInputStream(uri)!!.use { e -> copie.outputStream().use { e.copyTo(it) } }
                    DocumentPdf(copie, nom)
                }
            }
            travail = null
            res.onSuccess { d ->
                document?.fermer()
                document = d
                pages = emptyList(); bandes = emptyMap(); entrees.clear(); analysee = false
                zoom = 1f; decalage = 0f
                liste.scrollToItem(0)
                if (mode == Mode.ANONYMISER) analyser()
            }.onFailure {
                message = "Ce fichier ne peut pas être ouvert (PDF abîmé ou protégé par un mot de passe)."
            }
        }
    }

    fun choisirMode(m: Mode) {
        mode = m
        if (m == Mode.ANONYMISER && !analysee) analyser()
    }

    private fun analyser() {
        val doc = document ?: return
        analysee = true
        viewModelScope.launch {
            travail = "Lecture du document…"
            val (lus, defs, bd) = withContext(Dispatchers.Default) {
                val lus = doc.lireMots { t -> viewModelScope.launch { travail = t } }
                val defs = detecteur.definitions(detecteur.detecter(lus))
                Triple(lus, defs, detecteur.balayer(lus, defs))
            }
            if (document !== doc) return@launch
            pages = lus
            entrees.clear()
            entrees.addAll(defs.map { Entree(it) })
            appliquer(bd)
            travail = null
            message = if (entrees.isEmpty()) "Aucune donnée trouvée : touchez un mot pour le masquer."
            else "${entrees.size} donnée(s) masquée(s). Touchez un mot pour le masquer ou le démasquer."
        }
    }

    private fun appliquer(bd: Map<Int, List<Bande>>) {
        bandes = bd
        val compte = bd.values.flatten().groupingBy { it.cle }.eachCount()
        entrees.forEach { it.occurrences = compte[it.def.cle] ?: 0 }
    }

    /** Ajoute une valeur à masquer (saisie dans la table, ou mot touché sur la page). */
    fun ajouter(type: String, valeur: String) {
        val v = valeur.trim().trim('.', ',', ';', ':', '(', ')', '«', '»', '"')
        if (v.length < 2 || pages.isEmpty()) return
        val existante = entree(valeurNormale(v))
        if (existante != null) {
            existante.masquee = true
            return
        }
        viewModelScope.launch {
            val defs = withContext(Dispatchers.Default) {
                detecteur.definitions(listOf(Trouve(type, v, 0, 0)), entrees.map { it.def })
            }
            val nouvelle = defs.last()
            entrees += Entree(nouvelle)
            val bd = withContext(Dispatchers.Default) { detecteur.balayer(pages, entrees.map { it.def }) }
            appliquer(bd)
            message = "« $v » masqué partout (${nouvelle.code}, ${entree(nouvelle.cle)?.occurrences ?: 0} fois)."
        }
    }

    /** Mot touché sur la page (coordonnées en points) : démasqué s'il l'était, masqué sinon. */
    fun toucher(page: Int, x: Float, y: Float) {
        val p = pages.getOrNull(page) ?: return
        val i = p.mots.indexOfFirst { x >= it.x0 - 2 && x <= it.x1 + 2 && y >= it.y0 - 2 && y <= it.y1 + 2 }
        if (i < 0) return
        val bande = bandes[page].orEmpty().firstOrNull { i in it.mots }
        if (bande != null) {
            entree(bande.cle)?.let { it.masquee = !it.masquee }
        } else {
            ajouter("AUTRE", p.mots[i].texte)
        }
    }

    fun zoomer(facteur: Float, deplacement: Float, largeurVue: Float) {
        zoom = (zoom * facteur).coerceIn(1f, 4f)
        decalage = (decalage + deplacement).coerceIn(-(largeurVue * zoom - largeurVue), 0f)
    }

    fun exporter(uri: Uri) {
        val doc = document ?: return
        viewModelScope.launch {
            travail = "Export…"
            val masquees = entrees.filter { it.masquee }.associate { it.def.cle to it.def.code }
            val res = withContext(Dispatchers.IO) {
                runCatching {
                    getApplication<Application>().contentResolver.openOutputStream(uri)!!.use { s ->
                        exporterPdf(doc, pages, bandes, masquees, s) { t -> viewModelScope.launch { travail = t } }
                    }
                }
            }
            travail = null
            message = res.fold({ "PDF anonymisé enregistré (${masquees.size} donnée(s) masquée(s))." },
                { "L'export a échoué : ${it.message}" })
        }
    }

    /** Table de correspondance (à garder à part : elle contient les vraies valeurs). */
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
