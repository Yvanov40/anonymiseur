package fr.liasse.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream

class OfficeTest {
    private fun ressource(nom: String): File {
        val f = File.createTempFile("liasse", nom)
        javaClass.getResourceAsStream("/$nom")!!.use { e -> f.outputStream().use { e.copyTo(it) } }
        return f
    }

    private fun motif(valeur: String) =
        Regex("(?<![\\p{L}\\d])" + valeur.split(" ").joinToString("\\s+") { Regex.escape(it) } + "(?![\\p{L}\\d])", RegexOption.IGNORE_CASE)

    private val remplacements = listOf(
        Office.Remplacement(motif("Paul VERNET"), "[P1]"),
        Office.Remplacement(motif("Claire FONTANEL"), "[P2]"),
        Office.Remplacement(motif("VERNET"), "[P1]"),
        Office.Remplacement(motif("FR76 3000 6000 0112 3456 7890 189"), "[B1]"),
        Office.Remplacement(motif("12 rue des Glycines"), "[A1]"),
    )

    private fun exporter(source: File, genre: Genre, ext: String): Pair<File, Int> {
        val sortie = File.createTempFile("liasse_anonyme", ".$ext")
        val n = sortie.outputStream().use { Office.exporter(source, genre, remplacements, it) }
        return sortie to n
    }

    private fun texte(c: Contenu) = c.blocs.joinToString("\n") { it.texte }

    @Test
    fun word() {
        val (f, n) = exporter(ressource("contrat.docx"), Genre.WORD, "docx")
        val t = texte(Formats.docx(f))
        assertTrue(n >= 4)
        assertFalse(t, t.contains("VERNET") || t.contains("FONTANEL") || t.contains("Glycines") || t.contains("FR76"))
        assertTrue(t, t.contains("[P1], demeurant [A1]"))
        assertTrue(t, t.contains("Cabinet DURAND"))   // non masqué : inchangé
        assertEquals("Contrat de prestation", Formats.docx(f).blocs.first { it.gras }.texte)  // mise en forme gardée
    }

    @Test
    fun valeurCoupeeParLaMiseEnForme() {
        // « Paul VER » en gras puis « NET » normal, auteur de révision et lien mailto
        val f = File.createTempFile("liasse", ".docx")
        val w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        ZipOutputStream(f.outputStream()).use { z ->
            fun ajouter(nom: String, xml: String) { z.putNextEntry(ZipEntry(nom)); z.write(xml.toByteArray()); z.closeEntry() }
            ajouter("[Content_Types].xml", "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\"/>")
            ajouter("word/document.xml", """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
                <w:document xmlns:w="$w"><w:body>
                <w:p><w:r><w:t xml:space="preserve">Bonjour </w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>Paul VER</w:t></w:r><w:r><w:t>NET, merci.</w:t></w:r></w:p>
                <w:p><w:ins w:author="Paul VERNET" w:id="1"><w:r><w:t>ajout</w:t></w:r></w:ins></w:p>
                </w:body></w:document>""")
            ajouter("word/_rels/document.xml.rels", """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
                <Relationship Id="rId9" Type="hyperlink" Target="mailto:paul.vernet@exemple.fr?subject=Paul VERNET" TargetMode="External"/></Relationships>""")
            ajouter("docProps/core.xml", """<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
                xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:creator>Paul VERNET</dc:creator><dc:title>Dossier Paul VERNET</dc:title></cp:coreProperties>""")
            ajouter("word/media/image1.png", "PNG")
        }
        val (sortie, n) = exporter(f, Genre.WORD, "docx")
        val t = texte(Formats.docx(sortie))
        assertTrue(t, t.contains("Bonjour [P1], merci."))
        ZipFile(sortie).use { z ->
            fun lu(nom: String) = z.getInputStream(z.getEntry(nom)).readBytes().toString(Charsets.UTF_8)
            val doc = lu("word/document.xml")
            assertTrue(doc, doc.contains("<w:b/>"))           // gras gardé sur le morceau où commence le nom
            assertFalse(doc, doc.contains("VERNET"))          // ni dans le texte ni comme auteur de révision
            assertTrue(doc, doc.contains("Anonyme"))
            assertFalse(lu("word/_rels/document.xml.rels").contains("Paul VERNET"))
            val core = lu("docProps/core.xml")
            assertFalse(core, core.contains("VERNET"))
            assertTrue(core, core.contains("Dossier [P1]"))
            assertEquals("PNG", lu("word/media/image1.png"))  // le reste est recopié tel quel
        }
        assertTrue(n >= 3)
    }

    @Test
    fun powerpointEtExcel() {
        val (p, np) = exporter(ressource("reunion.pptx"), Genre.POWERPOINT, "pptx")
        val tp = texte(Formats.pptx(p))
        assertTrue(np >= 3)
        assertTrue(tp, tp.contains("Présents : [P1] et [P2]"))
        assertTrue(tp, tp.contains("Rappeler [P1]"))         // notes
        assertFalse(tp, tp.contains("VERNET"))
        assertTrue(Formats.pptx(p).paysage)

        val (x, nx) = exporter(ressource("clients.xlsx"), Genre.EXCEL, "xlsx")
        val tx = texte(Formats.xlsx(x))
        assertTrue(nx >= 2)
        assertTrue(tx, tx.contains("[P1]  |  Toulouse  |  1250.5"))
        assertTrue(tx, tx.contains("[P2]  |  Albi  |  980"))
    }

    @Test
    fun rienAMasquer() {
        val source = ressource("reunion.pptx")
        val sortie = File.createTempFile("liasse", ".pptx")
        val n = sortie.outputStream().use { Office.exporter(source, Genre.POWERPOINT, emptyList(), it) }
        assertEquals(0, n)
        assertEquals(Formats.pptx(source).blocs.map { it.texte }, Formats.pptx(sortie).blocs.map { it.texte })
    }
}
