package fr.liasse.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class FormatsTest {
    private fun ressource(nom: String): File {
        val f = File.createTempFile("liasse", nom)
        javaClass.getResourceAsStream("/$nom")!!.use { e -> f.outputStream().use { e.copyTo(it) } }
        return f
    }

    private fun texte(c: Contenu) = c.blocs.joinToString("\n") { it.texte }

    private fun genre(f: File, nom: String) = Formats.genre(f.readBytes().copyOf(16), nom, null, f)

    @Test
    fun word() {
        val f = ressource("contrat.docx")
        assertEquals(Genre.WORD, genre(f, "sans_extension"))
        val c = Formats.docx(f)
        val t = texte(c)
        assertTrue(t, t.contains("Cabinet DURAND"))            // en-tête
        assertTrue(t, t.contains("Paul VERNET, demeurant 12 rue des Glycines"))
        assertTrue(t, t.contains("Claire FONTANEL"))           // tableau
        assertTrue(t, t.contains("FR76 3000 6000 0112 3456 7890 189"))
        assertTrue(t, t.contains("Page confidentielle"))       // pied de page
        assertTrue(c.blocs.first { it.texte == "Contrat de prestation" }.gras)
    }

    @Test
    fun powerpoint() {
        val f = ressource("reunion.pptx")
        assertEquals(Genre.POWERPOINT, genre(f, "x.pptx"))
        val c = Formats.pptx(f)
        val t = texte(c)
        assertTrue(t, t.contains("Présents : Paul VERNET et Claire FONTANEL"))
        assertTrue(t, t.contains("Rappeler Paul VERNET"))     // notes
        assertTrue(t.indexOf("Réunion projet") < t.indexOf("BOIS DORE"))
        assertEquals(1, c.blocs.count { it.nouvellePage })
        assertTrue(c.paysage)
    }

    @Test
    fun excel() {
        val f = ressource("clients.xlsx")
        assertEquals(Genre.EXCEL, genre(f, "x.xlsx"))
        val t = texte(Formats.xlsx(f))
        assertTrue(t, t.contains("Paul VERNET  |  Toulouse  |  1250.5"))
        assertTrue(t, t.contains("Claire FONTANEL  |  Albi  |  980"))
    }

    @Test
    fun opendocument() {
        val f = File.createTempFile("liasse", ".odt")
        ZipOutputStream(f.outputStream()).use { z ->
            z.putNextEntry(ZipEntry("mimetype")); z.write("application/vnd.oasis.opendocument.text".toByteArray())
            z.putNextEntry(ZipEntry("content.xml"))
            z.write("""<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">
<office:body><office:text>
<text:h>Attestation</text:h>
<text:p>Je soussigné<text:s/>Paul<text:s text:c="2"/>VERNET,<text:line-break/>né à Albi.</text:p>
<table:table table:name="T"><table:table-row><table:table-cell><text:p>Témoin</text:p></table:table-cell>
<table:table-cell><text:p>Claire FONTANEL</text:p></table:table-cell></table:table-row></table:table>
</office:text></office:body></office:document-content>""".toByteArray())
        }
        assertEquals(Genre.OPENDOCUMENT, genre(f, "x.odt"))
        val c = Formats.odf(f)
        val t = texte(c)
        assertTrue(t, t.contains("Je soussigné Paul VERNET,\nné à Albi."))
        assertTrue(t, t.contains("Témoin  |  Claire FONTANEL"))
        assertTrue(c.blocs[0].gras)
    }

    @Test
    fun texteEtRtf() {
        assertEquals("Prénom ; Nom", Formats.decoder("Prénom ; Nom".toByteArray(charset("windows-1252"))))
        assertEquals("Prénom", Formats.decoder("﻿Prénom".toByteArray()))
        val rtf = "{\\rtf1\\ansi{\\fonttbl{\\f0 Arial;}}\\f0 Madame Claire FONTANEL\\par n\\'e9e \\u233?\\u224? Albi}"
        assertEquals(Genre.RTF, Formats.genre(rtf.toByteArray().copyOf(16), "a.rtf", null))
        val t = texte(Formats.rtf(rtf.toByteArray(Charsets.ISO_8859_1)))
        assertTrue(t, t.contains("Madame Claire FONTANEL\nnée éà Albi"))
        assertTrue(t, !t.contains("Arial"))
    }

    @Test
    fun genres() {
        assertEquals(Genre.PDF, Formats.genre("%PDF-1.7".toByteArray(), "x.docx", null))
        assertEquals(Genre.IMAGE, Formats.genre(byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 0), "x", null))
        assertEquals(Genre.ANCIEN_OFFICE, Formats.genre(byteArrayOf(0xD0.toByte(), 0xCF.toByte(), 0x11, 0xE0.toByte()), "x.doc", null))
        assertEquals(Genre.TEXTE, Formats.genre("Nom;Ville".toByteArray(), "x.csv", null))
        assertEquals(Genre.HTML, Formats.genre("<!DOCTYPE html><p>".toByteArray(), "x.txt", "text/plain"))
        assertEquals(Genre.INCONNU, Formats.genre(byteArrayOf(1, 2, 3), "x.bin", null))
    }
}
