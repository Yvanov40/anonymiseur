package fr.liasse.mobile

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import com.tom_roush.pdfbox.text.TextPosition
import java.io.File
import java.io.OutputStream

/** Un PDF ouvert : affichage des pages (PdfRenderer d'Android) et lecture de ses mots. */
class DocumentPdf(val fichier: File, val nom: String) {
    private val descripteur = ParcelFileDescriptor.open(fichier, ParcelFileDescriptor.MODE_READ_ONLY)
    private val rendu = PdfRenderer(descripteur)
    val nbPages: Int = rendu.pageCount

    /** Taille de chaque page en points (1/72 de pouce). */
    val tailles: List<Pair<Float, Float>> = (0 until nbPages).map { i ->
        synchronized(rendu) { rendu.openPage(i).use { it.width.toFloat() to it.height.toFloat() } }
    }

    /** Image de la page, largeur en pixels. */
    fun image(page: Int, largeur: Int): Bitmap {
        val (l, h) = tailles[page]
        val w = largeur.coerceIn(50, 4000)
        val bmp = Bitmap.createBitmap(w, (w * h / l).toInt().coerceAtLeast(1), Bitmap.Config.ARGB_8888)
        bmp.eraseColor(Color.WHITE)
        synchronized(rendu) {
            rendu.openPage(page).use { it.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY) }
        }
        return bmp
    }

    fun fermer() {
        runCatching { synchronized(rendu) { rendu.close() } }
        runCatching { descripteur.close() }
    }

    /** Mots de chaque page : texte du PDF, ou lecture de l'image (OCR) pour les scans. */
    fun lireMots(progression: (String) -> Unit): List<TextePage> {
        val textes = MutableList(nbPages) { emptyList<Mot>() }
        runCatching {
            PDDocument.load(fichier).use { doc ->
                for (i in 0 until minOf(nbPages, doc.numberOfPages)) {
                    progression("Lecture du texte, page ${i + 1} sur $nbPages…")
                    textes[i] = motsTexte(doc, i)
                }
            }
        }
        val ocr by lazy { TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS) }
        for (i in 0 until nbPages) {
            if (textes[i].size >= 3) continue
            progression("Lecture du scan (OCR), page ${i + 1} sur $nbPages…")
            textes[i] = runCatching { motsOcr(ocr, i) }.getOrDefault(emptyList())
        }
        return textes.mapIndexed { i, m -> TextePage(i, m) }
    }

    private fun motsTexte(doc: PDDocument, page: Int): List<Mot> {
        val mots = mutableListOf<Mot>()
        val lecteur = object : PDFTextStripper() {
            override fun writeString(text: String?, positions: MutableList<TextPosition>?) {
                val lettres = positions ?: return
                var courant = StringBuilder()
                var x0 = 0f; var y0 = 0f; var x1 = 0f; var y1 = 0f
                fun finir() {
                    val t = courant.toString().trim()
                    if (t.isNotEmpty()) mots += Mot(t, x0, y0, x1, y1)
                    courant = StringBuilder()
                }
                for (p in lettres) {
                    val c = p.unicode ?: continue
                    val h = maxOf(p.heightDir, p.fontSizeInPt * 0.7f, 4f)
                    val gauche = p.xDirAdj
                    val haut = p.yDirAdj - h
                    val bas = p.yDirAdj + h * 0.22f
                    if (c.isBlank() || (courant.isNotEmpty() && gauche - x1 > maxOf(p.widthOfSpace, 1f) * 0.6f)) {
                        finir()
                        if (c.isBlank()) continue
                    }
                    if (courant.isEmpty()) {
                        x0 = gauche; y0 = haut; x1 = gauche + p.widthDirAdj; y1 = bas
                    } else {
                        x1 = maxOf(x1, gauche + p.widthDirAdj); y0 = minOf(y0, haut); y1 = maxOf(y1, bas)
                    }
                    courant.append(c)
                }
                finir()
            }
        }
        lecteur.sortByPosition = true
        lecteur.startPage = page + 1
        lecteur.endPage = page + 1
        lecteur.getText(doc)
        return mots
    }

    private fun motsOcr(ocr: com.google.mlkit.vision.text.TextRecognizer, page: Int): List<Mot> {
        val (l, _) = tailles[page]
        val largeur = (l * 3f).toInt().coerceAtMost(2600)  // environ 220 points par pouce
        val bmp = image(page, largeur)
        val echelle = largeur / l
        val texte = Tasks.await(ocr.process(InputImage.fromBitmap(bmp, 0)))
        bmp.recycle()
        val mots = mutableListOf<Mot>()
        for (bloc in texte.textBlocks) for (ligne in bloc.lines) for (el in ligne.elements) {
            val r = el.boundingBox ?: continue
            mots += Mot(el.text, r.left / echelle, r.top / echelle, r.right / echelle, r.bottom / echelle)
        }
        return mots
    }
}

/** Rectangles (en points) d'une bande : un par ligne de mots consécutifs. */
fun rectangles(page: TextePage, bande: Bande): List<RectF> {
    val rects = mutableListOf<RectF>()
    var dernier: Mot? = null
    for (i in bande.mots.sorted()) {
        val m = page.mots[i]
        val r = rects.lastOrNull()
        if (r != null && dernier != null && TextePage.memeLigne(dernier, m)) {
            r.union(m.x0, m.y0, m.x1, m.y1)
        } else {
            rects += RectF(m.x0, m.y0, m.x1, m.y1)
        }
        dernier = m
    }
    rects.forEach { it.inset(-1.2f, -0.8f) }
    return rects
}

/**
 * PDF anonymisé : chaque page est redessinée en image avec les bandes noires et leur code (« P1 »).
 * Rien du texte d'origine ne subsiste sous les bandes.
 */
fun exporterPdf(
    doc: DocumentPdf,
    pages: List<TextePage>,
    bandes: Map<Int, List<Bande>>,
    codes: Map<String, String>,
    sortie: OutputStream,
    progression: (String) -> Unit,
) {
    val pdf = PdfDocument()
    val noir = Paint().apply { color = Color.BLACK; style = Paint.Style.FILL }
    val ecriture = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE; typeface = Typeface.DEFAULT_BOLD }
    val lisse = Paint(Paint.FILTER_BITMAP_FLAG)
    try {
        for (i in 0 until doc.nbPages) {
            progression("Export, page ${i + 1} sur ${doc.nbPages}…")
            val (l, h) = doc.tailles[i]
            val echelle = 170f / 72f
            val bmp = doc.image(i, (l * echelle).toInt())
            val c = Canvas(bmp)
            val e = bmp.width / l
            val page = pages.getOrNull(i)
            if (page != null) {
                for (b in bandes[i].orEmpty()) {
                    val code = codes[b.cle] ?: continue
                    for (r in rectangles(page, b)) {
                        val rp = RectF(r.left * e, r.top * e, r.right * e, r.bottom * e)
                        c.drawRect(rp, noir)
                        ecriture.textSize = rp.height() * 0.72f
                        val largeurCode = ecriture.measureText(code)
                        if (largeurCode < rp.width() - 2) {
                            c.drawText(code, rp.centerX() - largeurCode / 2, rp.centerY() + ecriture.textSize * 0.36f, ecriture)
                        }
                    }
                }
            }
            val p = pdf.startPage(PdfDocument.PageInfo.Builder(l.toInt(), h.toInt(), i + 1).create())
            p.canvas.drawBitmap(bmp, null, RectF(0f, 0f, l, h), lisse)
            pdf.finishPage(p)
            bmp.recycle()
        }
        pdf.writeTo(sortie)
    } finally {
        pdf.close()
    }
}
