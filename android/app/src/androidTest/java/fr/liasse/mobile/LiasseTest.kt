package fr.liasse.mobile

import android.graphics.Bitmap
import android.net.Uri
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
        sortie.outputStream().use { exporterPdf(doc, pages, bandes, defs.associate { it.cle to it.code }, it) {} }
        PDDocument.load(sortie).use { p ->
            assertEquals(2, p.numberOfPages)
            assertEquals("", PDFTextStripper().getText(p).trim())  // que des images : aucun texte d'origine
        }
        // relu par l'OCR : les noms ont disparu, les codes sont là
        val relu = DocumentPdf(sortie, "relu").lireMots {}.joinToString("\n") { it.texte }
        assertFalse(relu, relu.contains("VERNET", ignoreCase = true))
        assertFalse(relu, relu.contains("Glycines", ignoreCase = true))
        assertTrue(relu, relu.contains("P1"))
        assertTrue(relu, relu.contains("présent bail"))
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
            capture("1_accueil")
            s.onActivity { it.vm.ouvrir(Uri.fromFile(f)) }
            attendre(s, 20) { it.document != null && it.travail == null }
            Thread.sleep(2500)  // images des pages
            capture("2_lecture")
            s.onActivity { it.vm.choisirMode(Mode.ANONYMISER) }
            attendre(s, 60) { it.pages.isNotEmpty() && it.travail == null }
            capture("3_anonymiser")
            // mot touché : « bailleur » (ligne 6) devient masqué partout
            s.onActivity { a ->
                val vm = a.vm
                val p = vm.pages[0]
                val m = p.mots.first { it.texte.startsWith("bailleur") }
                vm.toucher(0, (m.x0 + m.x1) / 2, (m.y0 + m.y1) / 2)
            }
            attendre(s, 10) { vm -> vm.entrees.any { it.def.type == "AUTRE" } }
            s.onActivity { it.vm.voirDessous = true }
            capture("4_voir_dessous")
        }
    }
}
