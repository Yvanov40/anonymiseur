package fr.liasse.mobile

import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.util.zip.ZipFile
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Lecture du texte des formats courants (Word, PowerPoint, Excel, OpenDocument, texte, RTF)
 * sans dépendance Android : le résultat est ensuite mis en page en PDF (Conversion.kt).
 * La mise en page est simplifiée : seul le texte compte pour l'anonymisation.
 */
data class Bloc(
    val texte: String,
    val gras: Boolean = false,
    val taille: Float = 11f,
    /** commence une nouvelle page (diapositive, feuille de calcul…) */
    val nouvellePage: Boolean = false,
)

data class Contenu(val blocs: List<Bloc>, val paysage: Boolean = false)

class FormatNonPrisEnCharge(message: String) : Exception(message)

enum class Genre(val libelle: String) {
    PDF("PDF"), WORD("Word"), POWERPOINT("PowerPoint"), EXCEL("Excel"), OPENDOCUMENT("OpenDocument"),
    TEXTE("texte"), HTML("page web"), RTF("RTF"), IMAGE("image"), ANCIEN_OFFICE("ancien Office"), INCONNU("inconnu")
}

object Formats {
    private const val LIMITE = 80L * 1024 * 1024  // garde-fou contre les archives piégées

    private val IMAGES = setOf("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic", "heif", "tif", "tiff")

    /** Devine le format d'après le contenu (prioritaire), puis l'extension et le type MIME. */
    fun genre(debut: ByteArray, nom: String, mime: String?, fichier: File? = null): Genre {
        fun commence(vararg o: Int) = debut.size >= o.size && o.indices.all { (debut[it].toInt() and 0xFF) == o[it] }
        val ext = nom.substringAfterLast('.', "").lowercase()
        val m = mime.orEmpty().lowercase()
        if (commence(0x25, 0x50, 0x44, 0x46)) return Genre.PDF  // %PDF
        if (commence(0xD0, 0xCF, 0x11, 0xE0)) return Genre.ANCIEN_OFFICE
        if (commence(0x50, 0x4B, 0x03, 0x04) && fichier != null) {
            val noms = runCatching { ZipFile(fichier).use { z -> z.entries().asSequence().map { it.name }.toSet() } }.getOrDefault(emptySet())
            return when {
                "word/document.xml" in noms -> Genre.WORD
                "ppt/presentation.xml" in noms -> Genre.POWERPOINT
                "xl/workbook.xml" in noms -> Genre.EXCEL
                "content.xml" in noms -> Genre.OPENDOCUMENT
                else -> Genre.INCONNU
            }
        }
        if (commence(0xFF, 0xD8, 0xFF) || commence(0x89, 0x50, 0x4E, 0x47) || commence(0x47, 0x49, 0x46, 0x38) ||
            commence(0x42, 0x4D) || (debut.size >= 12 && String(debut, 8, 4, Charsets.ISO_8859_1) == "WEBP") ||
            (debut.size >= 12 && String(debut, 4, 4, Charsets.ISO_8859_1) == "ftyp" && ext in IMAGES) ||
            commence(0x49, 0x49, 0x2A, 0x00) || commence(0x4D, 0x4D, 0x00, 0x2A)
        ) return Genre.IMAGE
        if (String(debut, Charsets.ISO_8859_1).startsWith("{\\rtf")) return Genre.RTF
        return when {
            ext == "pdf" || m == "application/pdf" -> Genre.PDF
            ext in setOf("doc", "xls", "ppt") -> Genre.ANCIEN_OFFICE
            ext in IMAGES || m.startsWith("image/") -> Genre.IMAGE
            ext in setOf("htm", "html", "xhtml") || m == "text/html" -> Genre.HTML
            ext == "rtf" || m.contains("rtf") -> Genre.RTF
            ext in setOf("txt", "csv", "tsv", "md", "markdown", "log", "json", "xml") || m.startsWith("text/") -> {
                if (String(debut, Charsets.ISO_8859_1).trimStart().lowercase().let { it.startsWith("<!doctype html") || it.startsWith("<html") })
                    Genre.HTML else Genre.TEXTE
            }
            else -> Genre.INCONNU
        }
    }

    // ---------- XML ----------

    private fun xml(entree: InputStream): org.w3c.dom.Document {
        val f = DocumentBuilderFactory.newInstance()
        f.isNamespaceAware = true
        f.isExpandEntityReferences = false
        // pas d'entités externes (fichiers piégés)
        runCatching { f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) }
        runCatching { f.setFeature("http://xml.org/sax/features/external-general-entities", false) }
        runCatching { f.setFeature("http://xml.org/sax/features/external-parameter-entities", false) }
        return f.newDocumentBuilder().parse(entree)
    }

    private fun lire(z: ZipFile, nom: String): ByteArray? {
        val e = z.getEntry(nom) ?: return null
        z.getInputStream(e).use { s ->
            val sortie = ByteArrayOutputStream()
            val tampon = ByteArray(65536)
            var total = 0L
            while (true) {
                val n = s.read(tampon)
                if (n < 0) break
                total += n
                if (total > LIMITE) throw FormatNonPrisEnCharge("Fichier trop volumineux une fois décompressé.")
                sortie.write(tampon, 0, n)
            }
            return sortie.toByteArray()
        }
    }

    private fun xmlZip(z: ZipFile, nom: String) = lire(z, nom)?.let { xml(it.inputStream()) }

    private val Node.nomLocal: String get() = localName ?: nodeName.substringAfter(':')

    private fun Node.enfants(): List<Node> {
        val l = childNodes
        return (0 until l.length).map { l.item(it) }
    }

    private fun Node.elements(): List<Element> = enfants().filterIsInstance<Element>()

    private fun Element.attr(nom: String): String? =
        (0 until attributes.length).map { attributes.item(it) }.firstOrNull { (it.localName ?: it.nodeName.substringAfter(':')) == nom }?.nodeValue

    private fun Node.descendants(nom: String): List<Element> {
        val r = mutableListOf<Element>()
        fun parcourir(n: Node) {
            for (e in n.elements()) {
                if (e.nomLocal == nom) r += e
                if (e.nomLocal != "Fallback") parcourir(e)
            }
        }
        parcourir(this)
        return r
    }

    private fun nettoyer(s: String) = s.replace(Regex("[ \\t\\u00A0\\u202F]+"), " ").trim()

    // ---------- Word (.docx) ----------

    fun docx(fichier: File): Contenu = ZipFile(fichier).use { z ->
        val blocs = mutableListOf<Bloc>()
        val noms = z.entries().asSequence().map { it.name }.toList()
        // en-têtes, corps, notes, pieds de page : tout le texte peut contenir des noms
        noms.filter { it.matches(Regex("word/header\\d*\\.xml")) }.sorted().forEach { n ->
            xmlZip(z, n)?.let { d -> blocsWord(d.documentElement, blocs, 9f) }
        }
        val doc = xmlZip(z, "word/document.xml") ?: throw FormatNonPrisEnCharge("Document Word illisible.")
        val corps = doc.documentElement.descendants("body").firstOrNull() ?: doc.documentElement
        blocsWord(corps, blocs, 11f)
        for (n in listOf("word/footnotes.xml", "word/endnotes.xml")) {
            xmlZip(z, n)?.let { d -> blocsWord(d.documentElement, blocs, 9f) }
        }
        noms.filter { it.matches(Regex("word/footer\\d*\\.xml")) }.sorted().forEach { n ->
            xmlZip(z, n)?.let { d -> blocsWord(d.documentElement, blocs, 9f) }
        }
        noms.filter { it.matches(Regex("word/comments\\d*\\.xml")) }.forEach { n ->
            xmlZip(z, n)?.let { d ->
                val avant = blocs.size
                blocsWord(d.documentElement, blocs, 9f)
                if (blocs.size > avant) blocs.add(avant, Bloc("Commentaires", gras = true, taille = 10f))
            }
        }
        Contenu(blocs)
    }

    private fun texteRunsWord(p: Element): String {
        val sb = StringBuilder()
        fun parcourir(n: Node) {
            for (e in n.elements()) {
                when (e.nomLocal) {
                    "t", "delText", "instrText" -> if (e.nomLocal != "instrText") sb.append(e.textContent)
                    "tab", "ptab" -> sb.append(' ')
                    "br", "cr" -> sb.append('\n')
                    "noBreakHyphen" -> sb.append('-')
                    "Fallback", "pPr", "rPr" -> {}
                    "p" -> { if (sb.isNotEmpty()) sb.append('\n'); parcourir(e) }  // zone de texte
                    else -> parcourir(e)
                }
            }
        }
        parcourir(p)
        return sb.toString()
    }

    private fun paragrapheTitre(p: Element): Boolean {
        val style = p.descendants("pStyle").firstOrNull()?.attr("val").orEmpty().lowercase()
        if (style.startsWith("heading") || style.startsWith("titre") || style == "title" || style.startsWith("berschrift")) return true
        val runs = p.elements().filter { it.nomLocal == "r" && it.descendants("t").isNotEmpty() }
        return runs.isNotEmpty() && runs.all { r ->
            r.descendants("rPr").firstOrNull()?.elements()?.any { it.nomLocal == "b" && it.attr("val") !in setOf("0", "false") } == true
        }
    }

    private fun blocsWord(racine: Node, blocs: MutableList<Bloc>, taille: Float) {
        for (e in racine.elements()) {
            when (e.nomLocal) {
                "p" -> {
                    val texte = texteRunsWord(e).lines().joinToString("\n") { nettoyer(it) }.trim('\n')
                    val sautPage = e.descendants("br").any { it.attr("type") == "page" } ||
                        e.descendants("pageBreakBefore").isNotEmpty()
                    if (texte.isNotBlank()) {
                        val titre = paragrapheTitre(e)
                        blocs += Bloc(texte, gras = titre, taille = if (titre) taille + 2 else taille, nouvellePage = sautPage && blocs.isNotEmpty())
                    } else if (sautPage && blocs.isNotEmpty()) {
                        blocs += Bloc("", nouvellePage = true)
                    }
                }
                "tbl" -> for (ligne in e.elements().filter { it.nomLocal == "tr" }) {
                    val cellules = ligne.elements().filter { it.nomLocal == "tc" || it.nomLocal == "sdt" }.map { c ->
                        c.descendants("p").joinToString(" ") { nettoyer(texteRunsWord(it).replace('\n', ' ')) }.trim()
                    }
                    val t = cellules.filter { it.isNotEmpty() }.joinToString("  |  ")
                    if (t.isNotBlank()) blocs += Bloc(t, taille = taille - 1)
                }
                "sectPr", "Fallback" -> {}
                else -> blocsWord(e, blocs, taille)  // sdt, customXml, txbxContent…
            }
        }
    }

    // ---------- PowerPoint (.pptx) ----------

    fun pptx(fichier: File): Contenu = ZipFile(fichier).use { z ->
        val diapos = ordreDiapos(z)
        if (diapos.isEmpty()) throw FormatNonPrisEnCharge("Présentation sans diapositive.")
        val blocs = mutableListOf<Bloc>()
        diapos.forEachIndexed { i, nom ->
            val d = xmlZip(z, nom) ?: return@forEachIndexed
            blocs += Bloc("Diapositive ${i + 1}", taille = 8f, nouvellePage = i > 0)
            for (forme in d.documentElement.descendants("sp") + d.documentElement.descendants("graphicFrame")) {
                val ph = forme.descendants("ph").firstOrNull()?.attr("type").orEmpty()
                val titre = ph == "title" || ph == "ctrTitle"
                for (p in forme.descendants("p")) {
                    val sb = StringBuilder()
                    fun parcourir(n: Node) {
                        for (e in n.elements()) when (e.nomLocal) {
                            "t" -> sb.append(e.textContent)
                            "br" -> sb.append('\n')
                            "tab" -> sb.append(' ')
                            "pPr", "rPr", "endParaRPr", "Fallback" -> {}
                            else -> parcourir(e)
                        }
                    }
                    parcourir(p)
                    val t = sb.toString().lines().joinToString("\n") { nettoyer(it) }.trim('\n')
                    if (t.isNotBlank()) blocs += Bloc(t, gras = titre, taille = if (titre) 20f else 13f)
                }
            }
            // notes de l'orateur
            val rels = lire(z, nom.replace("slides/", "slides/_rels/") + ".rels")?.let { xml(it.inputStream()) }
            val notes = rels?.documentElement?.descendants("Relationship")
                ?.firstOrNull { it.attr("Type").orEmpty().endsWith("/notesSlide") }?.attr("Target")
            if (notes != null) {
                val chemin = File("ppt/slides/$notes").normalize().path.replace('\\', '/')
                xmlZip(z, chemin)?.let { nd ->
                    val textes = nd.documentElement.descendants("sp")
                        .filter { s -> s.descendants("ph").firstOrNull()?.attr("type") == "body" }
                        .flatMap { it.descendants("p") }
                        .map { p -> nettoyer(p.descendants("t").joinToString("") { it.textContent }) }
                        .filter { it.isNotBlank() }
                    if (textes.isNotEmpty()) blocs += Bloc("Notes : " + textes.joinToString("\n"), taille = 10f)
                }
            }
        }
        Contenu(blocs, paysage = true)
    }

    private fun ordreDiapos(z: ZipFile): List<String> {
        val pres = xmlZip(z, "ppt/presentation.xml")
        val rels = xmlZip(z, "ppt/_rels/presentation.xml.rels")
        val cibles = rels?.documentElement?.descendants("Relationship")?.associate { it.attr("Id") to it.attr("Target") }.orEmpty()
        val ordre = pres?.documentElement?.descendants("sldId")?.mapNotNull { s -> cibles[s.attr("id")] }
            ?.map { t -> if (t.startsWith("/")) t.removePrefix("/") else "ppt/$t" }
            ?.filter { z.getEntry(it) != null }.orEmpty()
        if (ordre.isNotEmpty()) return ordre
        return z.entries().asSequence().map { it.name }.filter { it.matches(Regex("ppt/slides/slide\\d+\\.xml")) }
            .sortedBy { it.filter(Char::isDigit).toIntOrNull() ?: 0 }.toList()
    }

    // ---------- Excel (.xlsx) ----------

    fun xlsx(fichier: File): Contenu = ZipFile(fichier).use { z ->
        val partages = xmlZip(z, "xl/sharedStrings.xml")?.documentElement?.elements()?.filter { it.nomLocal == "si" }?.map { si ->
            si.descendants("t").filter { t -> generateSequence(t.parentNode) { it.parentNode }.none { it.nomLocal == "rPh" } }
                .joinToString("") { it.textContent }
        }.orEmpty()
        val classeur = xmlZip(z, "xl/workbook.xml") ?: throw FormatNonPrisEnCharge("Classeur Excel illisible.")
        val rels = xmlZip(z, "xl/_rels/workbook.xml.rels")
        val cibles = rels?.documentElement?.descendants("Relationship")?.associate { it.attr("Id") to it.attr("Target") }.orEmpty()
        val blocs = mutableListOf<Bloc>()
        classeur.documentElement.descendants("sheet").forEachIndexed { i, feuille ->
            val cible = cibles[feuille.attr("id")] ?: "worksheets/sheet${i + 1}.xml"
            val chemin = if (cible.startsWith("/")) cible.removePrefix("/") else "xl/$cible"
            val d = xmlZip(z, chemin) ?: return@forEachIndexed
            blocs += Bloc(feuille.attr("name") ?: "Feuille ${i + 1}", gras = true, taille = 12f, nouvellePage = blocs.isNotEmpty())
            for (ligne in d.documentElement.descendants("row")) {
                val valeurs = ligne.elements().filter { it.nomLocal == "c" }.mapNotNull { c ->
                    val v = c.elements().firstOrNull { it.nomLocal == "v" }?.textContent
                    val t = when (c.attr("t")) {
                        "s" -> v?.trim()?.toIntOrNull()?.let { partages.getOrNull(it) }
                        "inlineStr" -> c.descendants("t").joinToString("") { it.textContent }
                        "b" -> if (v == "1") "VRAI" else "FAUX"
                        else -> v?.let { nombre(it) }
                    }
                    t?.let { nettoyer(it) }?.takeIf { it.isNotEmpty() }
                }
                if (valeurs.isNotEmpty()) blocs += Bloc(valeurs.joinToString("  |  "), taille = 9f)
            }
        }
        if (blocs.isEmpty()) throw FormatNonPrisEnCharge("Classeur vide.")
        Contenu(blocs, paysage = true)
    }

    /** 1234.5 au lieu de 1234.4999999999 ; les grands entiers (numéros) restent entiers. */
    private fun nombre(v: String): String {
        val d = v.toDoubleOrNull() ?: return v
        if (d == Math.rint(d) && kotlin.math.abs(d) < 1e15) return d.toLong().toString()
        return java.math.BigDecimal(d).round(java.math.MathContext(12)).stripTrailingZeros().toPlainString()
    }

    // ---------- OpenDocument (.odt, .ods, .odp) ----------

    fun odf(fichier: File): Contenu = ZipFile(fichier).use { z ->
        val d = xmlZip(z, "content.xml") ?: throw FormatNonPrisEnCharge("Document OpenDocument illisible.")
        val type = lire(z, "mimetype")?.toString(Charsets.US_ASCII).orEmpty()
        val blocs = mutableListOf<Bloc>()
        fun texte(n: Node): String {
            val sb = StringBuilder()
            fun parcourir(m: Node) {
                for (c in m.enfants()) when {
                    c.nodeType == Node.TEXT_NODE -> sb.append(c.nodeValue)
                    c is Element -> when (c.nomLocal) {
                        "s" -> sb.append(" ".repeat(c.attr("c")?.toIntOrNull()?.coerceIn(1, 20) ?: 1))
                        "tab" -> sb.append(' ')
                        "line-break" -> sb.append('\n')
                        "note-citation", "annotation" -> {}
                        else -> parcourir(c)
                    }
                }
            }
            parcourir(n)
            return sb.toString().lines().joinToString("\n") { nettoyer(it) }.trim('\n')
        }
        fun parcourir(n: Node) {
            for (e in n.elements()) when (e.nomLocal) {
                "h" -> texte(e).takeIf { it.isNotBlank() }?.let { blocs += Bloc(it, gras = true, taille = 13f) }
                "p" -> texte(e).takeIf { it.isNotBlank() }?.let { blocs += Bloc(it) }
                "table" -> {
                    if (type.contains("spreadsheet")) blocs += Bloc(e.attr("name") ?: "Feuille", gras = true, taille = 12f, nouvellePage = blocs.isNotEmpty())
                    for (ligne in e.descendants("table-row")) {
                        val cellules = ligne.elements().filter { it.nomLocal == "table-cell" }
                            .map { c -> c.elements().filter { it.nomLocal == "p" || it.nomLocal == "h" }.joinToString(" ") { texte(it).replace('\n', ' ') }.trim() }
                            .filter { it.isNotEmpty() }
                        if (cellules.isNotEmpty()) blocs += Bloc(cellules.joinToString("  |  "), taille = 9f)
                    }
                }
                "page" -> {
                    blocs += Bloc("Diapositive", taille = 8f, nouvellePage = blocs.isNotEmpty())
                    parcourir(e)
                }
                "annotation", "tracked-changes" -> {}
                else -> parcourir(e)
            }
        }
        parcourir(d.documentElement)
        Contenu(blocs, paysage = type.contains("presentation") || type.contains("spreadsheet"))
    }

    // ---------- texte brut, RTF ----------

    fun decoder(octets: ByteArray): String {
        if (octets.size >= 2 && (octets[0].toInt() and 0xFF) == 0xFF && (octets[1].toInt() and 0xFF) == 0xFE)
            return String(octets, 2, octets.size - 2, Charsets.UTF_16LE)
        if (octets.size >= 2 && (octets[0].toInt() and 0xFF) == 0xFE && (octets[1].toInt() and 0xFF) == 0xFF)
            return String(octets, 2, octets.size - 2, Charsets.UTF_16BE)
        return try {
            Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(octets)).toString().removePrefix("﻿")
        } catch (_: Exception) {
            String(octets, charset("windows-1252"))
        }
    }

    fun texte(octets: ByteArray): Contenu =
        Contenu(decoder(octets).replace("\r\n", "\n").split('\n').map { Bloc(it.replace('\t', ' ').trimEnd(), taille = 10f) })

    fun rtf(octets: ByteArray): Contenu {
        val s = String(octets, Charsets.ISO_8859_1)
        val sb = StringBuilder()
        val ignorer = ArrayDeque<Boolean>()
        var ignore = false
        var sauter = 0  // caractères de repli après \uN
        var i = 0
        val cp1252 = charset("windows-1252")
        val groupesIgnores = setOf("fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer", "listtable",
            "listoverridetable", "rsidtbl", "generator", "themedata", "colorschememapping", "datastore", "latentstyles", "xmlnstbl")
        while (i < s.length) {
            val c = s[i]
            when (c) {
                '{' -> { ignorer.addLast(ignore); i++ }
                '}' -> { ignore = ignorer.removeLastOrNull() ?: false; i++ }
                '\\' -> {
                    i++
                    if (i >= s.length) break
                    val d = s[i]
                    when {
                        d == '\'' -> {
                            val h = s.substring(i + 1, minOf(i + 3, s.length)).toIntOrNull(16)
                            if (!ignore && h != null) { if (sauter > 0) sauter-- else sb.append(String(byteArrayOf(h.toByte()), cp1252)) }
                            i += 3
                        }
                        d == '*' -> { ignore = true; i++ }
                        d.isLetter() -> {
                            val debut = i
                            while (i < s.length && s[i].isLetter()) i++
                            val mot = s.substring(debut, i)
                            val nDebut = i
                            if (i < s.length && (s[i] == '-' || s[i].isDigit())) { i++; while (i < s.length && s[i].isDigit()) i++ }
                            val param = s.substring(nDebut, i).toIntOrNull()
                            if (i < s.length && s[i] == ' ') i++
                            if (mot in groupesIgnores) ignore = true
                            if (!ignore) when (mot) {
                                "par", "line", "row", "sect", "page" -> sb.append('\n')
                                "tab", "cell" -> sb.append(' ')
                                "u" -> if (param != null) { sb.append((if (param < 0) param + 65536 else param).toChar()); sauter = 1 }
                                "emdash" -> sb.append('—')
                                "endash" -> sb.append('–')
                                "lquote" -> sb.append('‘')
                                "rquote" -> sb.append('’')
                                "ldblquote" -> sb.append('“')
                                "rdblquote" -> sb.append('”')
                                "bullet" -> sb.append('•')
                            }
                        }
                        else -> { if (!ignore) sb.append(if (d == '~') ' ' else d); i++ }
                    }
                }
                '\r', '\n' -> i++
                else -> { if (!ignore) { if (sauter > 0) sauter-- else sb.append(c) }; i++ }
            }
        }
        return Contenu(sb.toString().split('\n').map { Bloc(nettoyer(it)) })
    }
}
