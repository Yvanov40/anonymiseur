package fr.liasse.mobile

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.os.Build
import android.text.Html
import android.media.ExifInterface
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font
import com.tom_roush.pdfbox.pdmodel.graphics.image.JPEGFactory
import java.io.File

/**
 * Conversion en PDF des documents qui n'en sont pas, pour pouvoir les lire et les anonymiser.
 * Le texte est remis en page simplement (polices standard) ; les images deviennent une page
 * lue ensuite par l'OCR.
 */
object Conversion {

    /** Convertit [source] en PDF dans [sortie]. Renvoie le genre reconnu. */
    fun versPdf(source: File, nom: String, mime: String?, sortie: File): Genre {
        val debut = source.inputStream().use { e -> ByteArray(16).let { b -> val n = e.read(b); if (n <= 0) ByteArray(0) else b.copyOf(n) } }
        val genre = Formats.genre(debut, nom, mime, source)
        when (genre) {
            Genre.PDF -> source.copyTo(sortie, overwrite = true)
            Genre.WORD -> mettreEnPage(Formats.docx(source), sortie)
            Genre.POWERPOINT -> mettreEnPage(Formats.pptx(source), sortie)
            Genre.EXCEL -> mettreEnPage(Formats.xlsx(source), sortie)
            Genre.OPENDOCUMENT -> mettreEnPage(Formats.odf(source), sortie)
            Genre.TEXTE -> mettreEnPage(Formats.texte(source.readBytes()), sortie)
            Genre.RTF -> mettreEnPage(Formats.rtf(source.readBytes()), sortie)
            Genre.HTML -> mettreEnPage(html(Formats.decoder(source.readBytes())), sortie)
            Genre.IMAGE -> image(source, sortie)
            Genre.ANCIEN_OFFICE -> throw FormatNonPrisEnCharge(
                "Ancien format Office (.doc, .xls, .ppt) : enregistrez-le en .docx, .xlsx ou .pptx, " +
                    "ou utilisez Liasse sur ordinateur."
            )
            Genre.INCONNU -> throw FormatNonPrisEnCharge("Format non reconnu. Formats acceptés : PDF, Word, PowerPoint, Excel, OpenDocument, images, texte.")
        }
        return genre
    }

    private fun html(source: String): Contenu {
        val sans = source.replace(Regex("(?is)<(script|style|head)\\b.*?</\\1>"), " ")
        val texte = Html.fromHtml(sans, Html.FROM_HTML_MODE_LEGACY).toString()
        return Contenu(texte.split('\n').map { Bloc(it.replace(Regex("[\\s\\u00A0\\uFFFC]+"), " ").trim()) })
    }

    // ---------- mise en page du texte ----------

    private const val MARGE = 50f

    /** Remplace ce que la police standard ne sait pas écrire. */
    private fun ecrivable(texte: String, police: PDType1Font, cache: MutableMap<Char, Boolean>): String {
        val sb = StringBuilder(texte.length)
        for (c0 in texte) {
            val c = when (c0) {
                ' ', ' ', ' ', ' ', '\t' -> ' '
                '‐', '‑', '−' -> '-'
                '′' -> '\''
                else -> c0
            }
            if (c.isISOControl()) continue
            val ok = cache.getOrPut(c) { runCatching { police.encode(c.toString()); police.getStringWidth(c.toString()) >= 0 }.getOrDefault(false) }
            sb.append(if (ok) c else Normaliser.simple(c))
        }
        return sb.toString()
    }

    private object Normaliser {
        fun simple(c: Char): String {
            val d = java.text.Normalizer.normalize(c.toString(), java.text.Normalizer.Form.NFD).filter { it.code < 128 }
            return d.ifEmpty { "?" }
        }
    }

    fun mettreEnPage(contenu: Contenu, sortie: File) {
        val format = if (contenu.paysage) PDRectangle(PDRectangle.A4.height, PDRectangle.A4.width) else PDRectangle.A4
        PDDocument().use { doc ->
            doc.documentInformation.producer = "Liasse"
            val normale = PDType1Font.HELVETICA
            val grasse = PDType1Font.HELVETICA_BOLD
            val caches = mapOf(normale to mutableMapOf<Char, Boolean>(), grasse to mutableMapOf())
            val largeurUtile = format.width - 2 * MARGE
            var flux: PDPageContentStream? = null
            var y = 0f
            var pageVide = true
            fun nouvellePage() {
                flux?.close()
                val p = PDPage(format)
                doc.addPage(p)
                flux = PDPageContentStream(doc, p)
                y = format.height - MARGE
                pageVide = true
            }
            nouvellePage()
            for (bloc in contenu.blocs) {
                if (bloc.nouvellePage && !pageVide) nouvellePage()
                val police = if (bloc.gras) grasse else normale
                val taille = bloc.taille
                val interligne = taille * 1.3f
                fun largeur(s: String) = police.getStringWidth(s) / 1000f * taille
                val texte = ecrivable(bloc.texte, police, caches.getValue(police))
                if (texte.isBlank()) { y -= interligne * 0.6f; continue }
                if (bloc.gras && y - interligne * 3 < MARGE) nouvellePage()  // pas de titre seul en bas de page
                for (ligneSource in texte.split('\n')) {
                    // découpe en lignes qui tiennent dans la largeur
                    val lignes = mutableListOf<String>()
                    var courante = ""
                    for (mot in ligneSource.split(' ').filter { it.isNotEmpty() }) {
                        var m = mot
                        while (largeur(m) > largeurUtile) {  // mot très long (adresse, lien…)
                            if (courante.isNotEmpty()) { lignes += courante; courante = "" }
                            var k = m.length
                            while (k > 1 && largeur(m.substring(0, k)) > largeurUtile) k--
                            lignes += m.substring(0, k)
                            m = m.substring(k)
                        }
                        val essai = if (courante.isEmpty()) m else "$courante $m"
                        if (largeur(essai) <= largeurUtile) courante = essai
                        else { lignes += courante; courante = m }
                    }
                    if (courante.isNotEmpty() || lignes.isEmpty()) lignes += courante
                    for (l in lignes) {
                        if (y - interligne < MARGE) nouvellePage()
                        y -= interligne
                        if (l.isNotEmpty()) {
                            flux!!.beginText()
                            flux!!.setFont(police, taille)
                            flux!!.newLineAtOffset(MARGE, y + taille * 0.25f)
                            flux!!.showText(l)
                            flux!!.endText()
                            pageVide = false
                        }
                    }
                }
                y -= taille * 0.5f
            }
            flux?.close()
            doc.save(sortie)
        }
    }

    // ---------- images ----------

    private const val COTE_MAX = 2400

    private fun decoder(source: File): Bitmap {
        val bmp: Bitmap = if (Build.VERSION.SDK_INT >= 28) {
            // ImageDecoder applique l'orientation EXIF et lit le HEIC
            ImageDecoder.decodeBitmap(ImageDecoder.createSource(source)) { dec, info, _ ->
                val (l, h) = info.size.width to info.size.height
                val f = maxOf(l, h).toFloat() / COTE_MAX
                if (f > 1f) dec.setTargetSize((l / f).toInt().coerceAtLeast(1), (h / f).toInt().coerceAtLeast(1))
                dec.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            }
        } else {
            val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(source.path, o)
            var echelle = 1
            while (maxOf(o.outWidth, o.outHeight) / (echelle * 2) >= COTE_MAX) echelle *= 2
            val b = BitmapFactory.decodeFile(source.path, BitmapFactory.Options().apply { inSampleSize = echelle })
                ?: throw FormatNonPrisEnCharge("Image illisible.")
            val angle = runCatching {
                when (ExifInterface(source.path).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1)) {
                    ExifInterface.ORIENTATION_ROTATE_90 -> 90
                    ExifInterface.ORIENTATION_ROTATE_180 -> 180
                    ExifInterface.ORIENTATION_ROTATE_270 -> 270
                    else -> 0
                }
            }.getOrDefault(0)
            if (angle != 0) Bitmap.createBitmap(b, 0, 0, b.width, b.height, Matrix().apply { postRotate(angle.toFloat()) }, true) else b
        }
        // fond blanc (PNG transparents), sans les métadonnées de l'appareil photo
        val propre = Bitmap.createBitmap(bmp.width, bmp.height, Bitmap.Config.ARGB_8888)
        Canvas(propre).apply { drawColor(Color.WHITE); drawBitmap(bmp, 0f, 0f, null) }
        return propre
    }

    private fun image(source: File, sortie: File) {
        val bmp = decoder(source)
        PDDocument().use { doc ->
            doc.documentInformation.producer = "Liasse"
            // page A4 dans le sens de l'image, image ajustée avec une petite marge
            val format = if (bmp.width > bmp.height) PDRectangle(PDRectangle.A4.height, PDRectangle.A4.width) else PDRectangle.A4
            val page = PDPage(format)
            doc.addPage(page)
            val marge = 20f
            val f = minOf((format.width - 2 * marge) / bmp.width, (format.height - 2 * marge) / bmp.height)
            val l = bmp.width * f
            val h = bmp.height * f
            val img = JPEGFactory.createFromImage(doc, bmp, 0.9f)
            PDPageContentStream(doc, page).use { it.drawImage(img, (format.width - l) / 2, (format.height - h) / 2, l, h) }
            doc.save(sortie)
        }
    }
}
