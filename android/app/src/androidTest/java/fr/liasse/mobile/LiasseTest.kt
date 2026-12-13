package fr.liasse.mobile

import android.graphics.Bitmap
import android.net.Uri
import android.os.SystemClock
import android.view.InputDevice
import android.view.MotionEvent
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import kotlinx.coroutines.launch
import androidx.lifecycle.viewModelScope
import org.junit.runner.RunWith
import java.io.File

/** Essais sur un vrai Android (téléphone virtuel de la fabrication GitHub), avec des documents fictifs. */
@RunWith(AndroidJUnit4::class)
class LiasseTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val ctx = instrumentation.targetContext

    @Before
    fun preparer() {
        PDFBoxResourceLoader.init(ctx)
    }

    private fun copie(nom: String): File {
        val f = File(ctx.cacheDir, nom)
        instrumentation.context.assets.open(nom).use { e -> f.outputStream().use { e.copyTo(it) } }
        return f
    }

    private fun detecteur() = Detecteur(
        ctx.assets.open("mots_courants.txt").bufferedReader().readLines(),
        ctx.assets.open("villes.txt").bufferedReader().readLines(),
    )

    @Test
    fun contratDetecteEtExporte() {
        val doc = DocumentPdf(copie("contrat.pdf"), "contrat")
        assertEquals(2, doc.nbPages)
        val pages = doc.lireMots {}
        assertTrue(pages[0].texte, pages[0].texte.contains("Paul VERNET"))
        val d = detecteur()
        val defs = d.definitions(d.detecter(pages))
        val valeurs = defs.map { it.valeur }
        assertTrue(valeurs.toString(), "Paul VERNET" in valeurs)
        assertTrue(valeurs.toString(), "Claire FONTANEL" in valeurs)
        assertTrue(valeurs.toString(), defs.any { it.type == "IBAN" })
        val bandes = d.balayer(pages, defs)
        // page 2 : « Vernet » et « Fontanel » seuls, « BOIS DORE » sont masqués aussi
        val masques2 = bandes[1].orEmpty().flatMap { it.mots }.map { pages[1].mots[it].texte }
        assertTrue(masques2.toString(), "Vernet" in masques2 && "Fontanel" in masques2 && "DORE" in masques2)

        val sortie = File(ctx.cacheDir, "contrat_caviarde.pdf")
        val positions = sortie.outputStream().use {
            exporterPdf(doc, pages, bandes, defs.associate { d -> d.cle to d.code }, it,
                zones = mapOf(1 to listOf(android.graphics.RectF(60f, 700f, 300f, 760f))))
        }
        // positions des bandes pour la clé (remise en clair sur ordinateur)
        assertTrue(positions.toString(), positions.any { it.page == 0 && it.valeur.contains("VERNET") })
        // texte sous la zone tracée au doigt : gardé aussi dans la clé
        val sousZone = pages[1].mots.filter { it.x0 < 300f && it.x1 > 60f && it.y0 < 760f && it.y1 > 700f }
        if (sousZone.isNotEmpty()) assertTrue(positions.toString(), positions.any { p -> p.page == 1 && sousZone.first().texte in p.valeur })
        PDDocument.load(sortie).use { p ->
            assertEquals(2, p.numberOfPages)
            assertTrue(p.documentInformation.title.isNullOrEmpty())
            val texte = PDFTextStripper().getText(p)
            // texte non masqué : cherchable et copiable ; texte masqué : absent
            assertTrue(texte, texte.contains("présent bail"))
            assertFalse(texte, texte.contains("VERNET", ignoreCase = true))
            assertFalse(texte, texte.contains("Fontanel", ignoreCase = true))
            assertFalse(texte, texte.contains("Glycines", ignoreCase = true))
            assertFalse(texte, texte.contains("FR76"))
        }
        // relu par l'OCR (image seule) : les codes sont dessinés sur les bandes
        val image = DocumentPdf(sortie, "relu").image(0, 1700)
        val ocr = com.google.mlkit.vision.text.TextRecognition.getClient(com.google.mlkit.vision.text.latin.TextRecognizerOptions.DEFAULT_OPTIONS)
        val lu = com.google.android.gms.tasks.Tasks.await(ocr.process(com.google.mlkit.vision.common.InputImage.fromBitmap(image, 0))).text
        assertFalse(lu, lu.contains("VERNET", ignoreCase = true))
        assertTrue(lu, lu.contains("P1"))

        // surlignage enregistré dans une copie : vraie annotation
        val surligne = File(ctx.cacheDir, "contrat_surligne.pdf")
        val k = pages[0].mots.indexOfFirst { it.texte.startsWith("bailleur") }
        surligne.outputStream().use { enregistrerSurlignages(doc.fichier, listOf(Surlignage(0, rectanglesMots(pages[0], listOf(k)))), it) }
        PDDocument.load(surligne).use { p ->
            val a = p.getPage(0).annotations
            assertEquals(1, a.size)
            assertEquals("Highlight", a[0].subtype)
            assertTrue(a[0].normalAppearanceStream != null)
        }
        doc.fermer()
    }

    @Test
    fun scanLuParOcr() {
        val doc = DocumentPdf(copie("scan.pdf"), "scan")
        val pages = doc.lireMots {}
        assertTrue(pages[0].texte, pages[0].texte.contains("VERNET"))
        val d = detecteur()
        val types = d.detecter(pages).map { it.type }
        assertTrue(types.toString(), "PERSONNE" in types && "TELEPHONE" in types && "EMAIL" in types)
        doc.fermer()
    }

    private fun attendre(scenario: ActivityScenario<MainActivity>, secondes: Int, condition: (AppVM) -> Boolean) {
        repeat(secondes * 4) {
            var ok = false
            scenario.onActivity { ok = condition(it.vm) }
            if (ok) return
            Thread.sleep(250)
        }
        throw AssertionError("délai dépassé")
    }

    private fun capture(nom: String) {
        instrumentation.waitForIdleSync()
        Thread.sleep(800)
        val image = instrumentation.uiAutomation.takeScreenshot() ?: return
        val dossier = File(ctx.getExternalFilesDir(null), "captures").apply { mkdirs() }
        File(dossier, "$nom.png").outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test
    fun ecrans() {
        val f = copie("contrat.pdf")
        ActivityScenario.launch(MainActivity::class.java).use { s ->
            s.onActivity { a ->
                a.vm.choisirAmbiance("papier")
                a.vm.reglages.noterRecent(Recent("content://exemple/bail.pdf", "Bail Vernet - Fontanel", System.currentTimeMillis() - 3_600_000, 2))
                a.vm.rafraichirRecents()
            }
            capture("1_accueil")
            s.onActivity { it.vm.ouvrir(Uri.fromFile(f)) }
            attendre(s, 30) { it.document != null && it.travail == null && it.lecture == null }
            Thread.sleep(2500)  // images des pages
            capture("2_lecture")
            // recherche
            s.onActivity { it.vm.ouvrirRecherche(); it.vm.chercher("loyer") }
            attendre(s, 10) { it.resultats.isNotEmpty() }
            capture("3_recherche")
            // sélection d'une ligne puis surlignage
            s.onActivity { a ->
                val vm = a.vm
                vm.fermerRecherche()
                val p = vm.pages[0]
                val d = p.mots.indexOfFirst { it.texte.startsWith("bailleur") }
                val m0 = p.mots[d]
                val m1 = p.mots[minOf(d + 4, p.mots.size - 1)]
                vm.debutGeste(0, (m0.x0 + m0.x1) / 2, (m0.y0 + m0.y1) / 2)
                vm.continuerGeste(0, (m1.x0 + m1.x1) / 2, (m1.y0 + m1.y1) / 2)
            }
            capture("4_selection")
            s.onActivity { it.vm.surlignerSelection() }
            attendre(s, 5) { it.surlignages.isNotEmpty() }
            s.onActivity { a -> assertTrue(a.vm.texteSelection().isEmpty()) }
            s.onActivity { it.vm.choisirMode(Mode.ANONYMISER) }
            attendre(s, 60) { it.pages.isNotEmpty() && it.travail == null && it.entrees.isNotEmpty() }
            // mot touché : « bailleur » devient masqué partout ; une zone tracée au doigt
            s.onActivity { a ->
                val vm = a.vm
                val p = vm.pages[0]
                val m = p.mots.first { it.texte.startsWith("bailleur") }
                vm.toucher(0, (m.x0 + m.x1) / 2, (m.y0 + m.y1) / 2)
                vm.outilZone = true
                vm.debutGeste(0, 70f, 640f)
                vm.continuerGeste(0, 260f, 690f)
                vm.finirGeste()
                vm.outilZone = false
            }
            attendre(s, 10) { vm -> vm.entrees.any { it.def.type == "AUTRE" } && vm.zones.isNotEmpty() }
            capture("5_anonymiser")
            s.onActivity { it.vm.voirDessous = true }
            capture("6_voir_dessous")
            s.onActivity { it.vm.voirDessous = false; it.vm.choisirAmbiance("minuit") }
            Thread.sleep(600)
            capture("7_theme_minuit")
            s.onActivity { it.vm.choisirAmbiance("papier") }
            // document Word converti puis anonymisé
            val w = copie("contrat.docx")
            s.onActivity { it.vm.ouvrir(Uri.fromFile(w)) }
            attendre(s, 60) { it.document?.nom == "contrat" && it.travail == null && it.lecture == null && it.entrees.isNotEmpty() }
            Thread.sleep(2500)
            capture("8_word_converti")
            s.onActivity { it.vm.choisirMode(Mode.LECTURE) }
            val ph = copie("photo.jpg")
            s.onActivity { it.vm.ouvrir(Uri.fromFile(ph)) }
            attendre(s, 60) { it.document?.nom == "photo" && it.travail == null && it.lecture == null }
            Thread.sleep(2500)
            capture("9_photo_convertie")
        }
    }

    @Test
    fun conversionsAnonymisees() {
        val d = detecteur()
        // Word : texte, tableau, en-tête lus puis masqués à l'export
        val pdf = File(ctx.cacheDir, "word.pdf")
        assertEquals(Genre.WORD, Conversion.versPdf(copie("contrat.docx"), "contrat.docx", null, pdf))
        val doc = DocumentPdf(pdf, "contrat")
        val pages = doc.lireMots {}
        val texte = pages.joinToString("\n") { it.texte }
        assertTrue(texte, texte.contains("Paul VERNET") && texte.contains("Claire FONTANEL") && texte.contains("Cabinet DURAND"))
        val defs = d.definitions(d.detecter(pages))
        val valeurs = defs.map { it.valeur }
        assertTrue(valeurs.toString(), "Paul VERNET" in valeurs && "Claire FONTANEL" in valeurs)
        assertTrue(valeurs.toString(), defs.any { it.type == "IBAN" } && defs.any { it.type == "EMAIL" })
        val sortie = File(ctx.cacheDir, "word_caviarde.pdf")
        sortie.outputStream().use { exporterPdf(doc, pages, d.balayer(pages, defs), defs.associate { x -> x.cle to x.code }, it) }
        PDDocument.load(sortie).use { p ->
            val t = PDFTextStripper().getText(p)
            assertTrue(t, t.contains("Contrat de prestation"))
            assertFalse(t, t.contains("VERNET", ignoreCase = true))
            assertFalse(t, t.contains("FONTANEL", ignoreCase = true))
            assertFalse(t, t.contains("FR76"))
        }
        doc.fermer()
        // même document exporté en Word (XML relu et réécrit par l'analyseur d'Android) : codes à la place des valeurs
        val word = File(ctx.cacheDir, "contrat_anonymise.docx")
        val n = word.outputStream().use { Office.exporter(copie("contrat.docx"), Genre.WORD, d.remplacements(defs), it) }
        val tw = Formats.docx(word).blocs.joinToString("\n") { it.texte }
        val p1 = defs.first { it.valeur == "Paul VERNET" }.code
        assertTrue("$n : $tw", n >= 4 && tw.contains("[$p1]") && tw.contains("Contrat de prestation"))
        assertFalse(tw, tw.contains("VERNET", ignoreCase = true) || tw.contains("FONTANEL", ignoreCase = true) || tw.contains("FR76"))

        // photo : convertie en page image, lue par OCR
        val img = File(ctx.cacheDir, "photo.pdf")
        assertEquals(Genre.IMAGE, Conversion.versPdf(copie("photo.jpg"), "photo.jpg", "image/jpeg", img))
        val photo = DocumentPdf(img, "photo")
        val lu = photo.lireMots {}[0].texte
        assertTrue(lu, lu.contains("FONTANEL"))
        val types = d.detecter(photo.lireMots {}).map { it.type }
        // la conversion doit produire une page lue par l'OCR (la qualité de lecture dépend de la photo)
        assertTrue("$types / $lu", "TELEPHONE" in types && "ADRESSE" in types)
        photo.fermer()

        // ancien format : message clair
        val vieux = File(ctx.cacheDir, "vieux.doc").apply { writeBytes(byteArrayOf(0xD0.toByte(), 0xCF.toByte(), 0x11, 0xE0.toByte(), 0, 0, 0, 0)) }
        val e = runCatching { Conversion.versPdf(vieux, "vieux.doc", null, File(ctx.cacheDir, "v.pdf")) }.exceptionOrNull()
        assertTrue(e.toString(), e is FormatNonPrisEnCharge)
    }

    // ---------------------------------------------------------------- doigt simulé

    private fun toucher(action: Int, x: Float, y: Float, debut: Long) {
        val e = MotionEvent.obtain(debut, SystemClock.uptimeMillis(), action, x, y, 0)
        e.source = InputDevice.SOURCE_TOUCHSCREEN
        instrumentation.uiAutomation.injectInputEvent(e, true)
        e.recycle()
    }

    private fun glisser(x0: Float, y0: Float, x1: Float, y1: Float) {
        val debut = SystemClock.uptimeMillis()
        toucher(MotionEvent.ACTION_DOWN, x0, y0, debut)
        for (k in 1..12) {
            toucher(MotionEvent.ACTION_MOVE, x0 + (x1 - x0) * k / 12, y0 + (y1 - y0) * k / 12, debut)
            Thread.sleep(16)
        }
        toucher(MotionEvent.ACTION_UP, x1, y1, debut)
        instrumentation.waitForIdleSync()
        Thread.sleep(700)  // fin de l'élan
    }

    /** Deux doigts qui s'écartent horizontalement autour de (cx, cy). */
    private fun pincer(cx: Float, cy: Float, de: Float, a: Float) {
        val debut = SystemClock.uptimeMillis()
        val props = Array(2) { MotionEvent.PointerProperties().apply { id = it; toolType = MotionEvent.TOOL_TYPE_FINGER } }
        fun envoyer(action: Int, ecart: Float, n: Int = 2) {
            val coords = Array(n) { k -> MotionEvent.PointerCoords().apply { x = cx + (if (k == 0) -ecart else ecart); y = cy; pressure = 1f; size = 1f } }
            val e = MotionEvent.obtain(debut, SystemClock.uptimeMillis(), action, n, props.copyOf(n).requireNoNulls(), coords, 0, 0, 1f, 1f, 0, 0, 0, 0)
            e.source = InputDevice.SOURCE_TOUCHSCREEN
        instrumentation.uiAutomation.injectInputEvent(e, true)
            e.recycle()
        }
        envoyer(MotionEvent.ACTION_DOWN, de, 1)
        envoyer(MotionEvent.ACTION_POINTER_DOWN or (1 shl MotionEvent.ACTION_POINTER_INDEX_SHIFT), de)
        for (k in 1..15) { envoyer(MotionEvent.ACTION_MOVE, de + (a - de) * k / 15); Thread.sleep(16) }
        envoyer(MotionEvent.ACTION_POINTER_UP or (1 shl MotionEvent.ACTION_POINTER_INDEX_SHIFT), a)
        envoyer(MotionEvent.ACTION_UP, a, 1)
        instrumentation.waitForIdleSync()
        Thread.sleep(300)
    }

    @Test
    fun navigationAuDoigt() {
        val f = copie("contrat.pdf")
        ActivityScenario.launch(MainActivity::class.java).use { s ->
            s.onActivity { it.vm.choisirMode(Mode.LECTURE); it.vm.ouvrir(Uri.fromFile(f)) }
            attendre(s, 30) { it.document != null && it.travail == null && it.lecture == null }
            Thread.sleep(1500)
            var l = 0; var h = 0
            s.onActivity { a -> l = a.window.decorView.width; h = a.window.decorView.height }
            val cx = l / 2f
            val cy = h * 0.55f
            // pincer : zoom autour des doigts
            pincer(cx, cy, 80f, 260f)
            var zoom = 1f
            s.onActivity { zoom = it.vm.zoom }
            assertTrue("zoom $zoom", zoom > 1.8f)
            // un seul doigt vers la gauche : la page agrandie suit (avant, il fallait deux doigts)
            var avant = 0f
            s.onActivity { avant = it.vm.decalage }
            // vers le côté où il reste de la place
            val versDroite = avant < -50f
            if (versDroite) glisser(cx - 150f, cy, cx + 150f, cy) else glisser(cx + 150f, cy, cx - 150f, cy)
            var apres = 0f
            var surlignages = 0
            var selection: Any? = null
            s.onActivity { apres = it.vm.decalage; surlignages = it.vm.surlignages.size; selection = it.vm.selection }
            assertTrue("décalage $avant -> $apres", if (versDroite) apres > avant + 100f else apres < avant - 100f)
            assertEquals(0, surlignages)  // le glissé n'est pas pris pour un appui sur un mot
            assertEquals(null, selection)
            // un doigt vers le haut : la liste défile, avec élan
            var y0 = 0
            s.onActivity { y0 = it.vm.liste.firstVisibleItemIndex * 100000 + it.vm.liste.firstVisibleItemScrollOffset }
            glisser(cx, h * 0.75f, cx, h * 0.35f)
            var y1 = 0
            s.onActivity { y1 = it.vm.liste.firstVisibleItemIndex * 100000 + it.vm.liste.firstVisibleItemScrollOffset }
            assertTrue("défilement $y0 -> $y1 (doigt : ${h * 0.4f})", y1 - y0 >= h * 0.4f * 0.85f)
            capture("10_zoom_doigt")
            // double appui : retour à la largeur de l'écran
            val t = SystemClock.uptimeMillis()
            toucher(MotionEvent.ACTION_DOWN, cx, cy, t); toucher(MotionEvent.ACTION_UP, cx, cy, t)
            Thread.sleep(90)
            val t2 = SystemClock.uptimeMillis()
            toucher(MotionEvent.ACTION_DOWN, cx, cy, t2); toucher(MotionEvent.ACTION_UP, cx, cy, t2)
            instrumentation.waitForIdleSync()
            Thread.sleep(400)
            s.onActivity { zoom = it.vm.zoom }
            assertEquals(1f, zoom, 0.01f)
        }
    }

    /** Clé : empreinte du PDF exporté, et clé complétée toute seule à l'export suivant. */
    @Test
    fun cleCompleteeALExport() {
        val f = copie("contrat.pdf")
        val cle = File(ctx.cacheDir, "cle_essai.json").apply { delete() }
        ActivityScenario.launch(MainActivity::class.java).use { s ->
            s.onActivity { it.vm.choisirMode(Mode.ANONYMISER); it.vm.ouvrir(Uri.fromFile(f)) }
            attendre(s, 60) { it.document != null && it.travail == null && it.lecture == null && it.entrees.isNotEmpty() }
            // clé enregistrée avant tout export
            s.onActivity { it.vm.exporterCle(Uri.fromFile(cle)) }
            attendre(s, 20) { cle.exists() && cle.length() > 0 }
            assertFalse(cle.readText().contains("empreinte"))
            // export : la clé est complétée sans rien faire
            val pdf = File(ctx.cacheDir, "contrat_caviarde.pdf").apply { delete() }
            s.onActivity { it.vm.exporter(Uri.fromFile(pdf)) }
            attendre(s, 60) { it.travail == null && pdf.length() > 0 && cle.readText().contains("empreinte") }
            val j = org.json.JSONObject(cle.readText())
            val entree = j.getJSONObject("caviardes").getJSONObject("contrat_caviarde.pdf")
            val attendu = java.security.MessageDigest.getInstance("SHA-256").digest(pdf.readBytes()).joinToString("") { "%02x".format(it) }
            assertEquals(attendu, entree.getString("empreinte"))
            val bandes = entree.getJSONArray("bandes")
            val valeurs = (0 until bandes.length()).map { bandes.getJSONArray(it).getString(5) }
            assertTrue(valeurs.toString(), valeurs.any { "VERNET" in it } && valeurs.any { "FONTANEL" in it })
            assertTrue(j.getJSONObject("etiquettes").length() > 3)
        }
    }

    @Test
    fun plusieursDocumentsAnonymisesEnsemble() {
        val pdf = copie("contrat.pdf")
        val pptx = copie("reunion.pptx")
        val xlsx = copie("clients.xlsx")
        val sortie = File(ctx.cacheDir, "tous").apply { deleteRecursively(); mkdirs() }
        val cle = File(ctx.cacheDir, "cle_tous.json").apply { delete() }
        ActivityScenario.launch(MainActivity::class.java).use { s ->
            s.onActivity { it.vm.choisirMode(Mode.ANONYMISER); it.vm.ouvrir(listOf(Uri.fromFile(pdf), Uri.fromFile(pptx), Uri.fromFile(xlsx))) }
            attendre(s, 120) { it.onglets.size == 3 && it.travail == null && it.entrees.any { e -> e.def.valeur == "Paul VERNET" } }
            capture("plusieurs_documents.png")
            var code = ""
            s.onActivity { a ->
                val vm = a.vm
                // une seule ligne pour Paul VERNET, comptée dans les trois documents
                val e = vm.entrees.single { it.def.valeur == "Paul VERNET" }
                code = e.def.code
                assertTrue("occurrences ${e.occurrences}", e.occurrences >= 3)
                assertEquals(vm.onglets.last(), vm.actif)
                // le PowerPoint affiché a ses propres bandes ; changer d'onglet garde l'état de chacun
                assertTrue(vm.bandes.values.flatten().any { it.cle == e.def.cle })
                vm.afficher(vm.onglets.first())
                assertEquals("contrat", vm.document?.nom)
                assertTrue(vm.bandes.values.flatten().any { it.cle == e.def.cle })
                assertEquals(vm.onglets[0] to 0, vm.premiereApparition(e.def.cle)?.let { it.first to it.second })
                vm.exporterCle(Uri.fromFile(cle))
            }
            attendre(s, 20) { cle.exists() && cle.length() > 0 }
            // tout exporter : chaque document dans son format, la clé complétée pour le PDF
            var phrase: String? = null
            s.onActivity { a ->
                a.vm.viewModelScope.launch {
                    phrase = a.vm.exporterTousVers { nom, _ -> val f = File(sortie, nom); Pair({ f.outputStream() }, Uri.fromFile(f)) }
                }
            }
            attendre(s, 120) { phrase != null && it.travail == null }
            assertTrue(phrase, phrase!!.startsWith("3 document(s)"))
            val noms = sortie.list()!!.sorted()
            assertEquals(listOf("clients_anonymise.xlsx", "contrat_caviarde.pdf", "reunion_anonymise.pptx"), noms)
            val tp = Formats.pptx(File(sortie, "reunion_anonymise.pptx")).blocs.joinToString("\n") { it.texte }
            val tx = Formats.xlsx(File(sortie, "clients_anonymise.xlsx")).blocs.joinToString("\n") { it.texte }
            assertTrue(tp, tp.contains("[$code]") && !tp.contains("VERNET"))
            assertTrue(tx, tx.contains("[$code]") && !tx.contains("VERNET"))
            PDDocument.load(File(sortie, "contrat_caviarde.pdf")).use { p ->
                val t = PDFTextStripper().getText(p)
                assertFalse(t, t.contains("VERNET", ignoreCase = true))
            }
            // clé : même code pour la valeur, et bandes du PDF pour la remise en clair
            val j = org.json.JSONObject(cle.readText())
            val etiquettes = j.getJSONObject("etiquettes")
            assertTrue(etiquettes.keys().asSequence().any { k ->
                etiquettes.getJSONObject(k).let { it.optString("valeur") == "Paul VERNET" && it.optString("code") == code }
            })
            assertTrue(j.getJSONObject("caviardes").has("contrat_caviarde.pdf"))
            // fermer un document : les autres restent, la table suit
            s.onActivity { a ->
                a.vm.fermerDocument()
                assertEquals(2, a.vm.onglets.size)
                assertTrue(a.vm.document != null)
            }
            attendre(s, 60) { it.travail == null && it.entrees.any { e -> e.def.valeur == "Paul VERNET" } }
        }
    }
}
