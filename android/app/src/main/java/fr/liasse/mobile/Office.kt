package fr.liasse.mobile

import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.OutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream
import javax.xml.parsers.DocumentBuilderFactory
import javax.xml.transform.OutputKeys
import javax.xml.transform.TransformerFactory
import javax.xml.transform.dom.DOMSource
import javax.xml.transform.stream.StreamResult

/**
 * Export anonymisé dans le format d'origine (Word, Excel, PowerPoint) : chaque valeur masquée est remplacée par son
 * code entre crochets ([P1], [E2]…), comme Liasse sur ordinateur, qui sait donc le remettre en clair avec la clé.
 * La mise en forme est gardée : seul le texte des paragraphes change (une valeur coupée entre deux mises en forme
 * est bien retrouvée). Auteurs, dernier modificateur et société sont effacés des propriétés du fichier.
 */
object Office {
    private const val LIMITE = 80L * 1024 * 1024

    /** Un motif (sur le texte sans accents) et son remplacement, dans l'ordre de priorité (valeurs longues d'abord). */
    data class Remplacement(val motif: Regex, val code: String)

    fun extension(genre: Genre): String? = when (genre) {
        Genre.WORD -> "docx"
        Genre.EXCEL -> "xlsx"
        Genre.POWERPOINT -> "pptx"
        else -> null
    }

    fun mime(genre: Genre): String = when (genre) {
        Genre.WORD -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        Genre.EXCEL -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else -> "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    }

    /** Remplacements faits dans un texte : (début, fin, code), sans chevauchement. */
    fun reperer(texte: String, remplacements: List<Remplacement>): List<Triple<Int, Int, String>> {
        val simple = sansAccents(texte)
        val pris = BooleanArray(texte.length)
        val trouves = mutableListOf<Triple<Int, Int, String>>()
        for (r in remplacements) {
            for (m in r.motif.findAll(simple)) {
                val d = m.range.first
                val f = m.range.last + 1
                if (f <= d || (d until f).any { pris[it] }) continue
                (d until f).forEach { pris[it] = true }
                trouves += Triple(d, f, r.code)
            }
        }
        return trouves.sortedBy { it.first }
    }

    fun remplacer(texte: String, remplacements: List<Remplacement>): Pair<String, Int> {
        val t = reperer(texte, remplacements)
        if (t.isEmpty()) return texte to 0
        val sb = StringBuilder(texte)
        for ((d, f, code) in t.asReversed()) sb.replace(d, f, code)
        return sb.toString() to t.size
    }

    /** Écrit la copie anonymisée de [source] dans [sortie]. Renvoie le nombre de remplacements. */
    fun exporter(source: File, genre: Genre, remplacements: List<Remplacement>, sortie: OutputStream): Int {
        var total = 0
        ZipFile(source).use { zip ->
            var lu = 0L
            ZipOutputStream(sortie).use { z ->
                for (entree in zip.entries().asSequence()) {
                    if (entree.isDirectory) continue
                    var octets = zip.getInputStream(entree).use { it.readBytes() }
                    lu += octets.size
                    if (lu > LIMITE) throw IllegalArgumentException("document trop volumineux")
                    val nom = entree.name
                    if (aTraiter(nom, genre)) {
                        val (nouveau, n) = traiterXml(octets, nom, remplacements)
                        octets = nouveau
                        total += n
                    }
                    z.putNextEntry(ZipEntry(nom))
                    z.write(octets)
                    z.closeEntry()
                }
            }
        }
        return total
    }

    private fun aTraiter(nom: String, genre: Genre): Boolean {
        if (nom.endsWith(".rels")) return true  // cibles des liens (mailto:…)
        if (!nom.endsWith(".xml")) return false
        if (nom.startsWith("docProps/")) return true
        return when (genre) {
            Genre.WORD -> nom.startsWith("word/") && !nom.startsWith("word/theme/") && !nom.endsWith("styles.xml") &&
                !nom.endsWith("fontTable.xml") && !nom.endsWith("settings.xml") && !nom.endsWith("numbering.xml")
            Genre.EXCEL -> nom == "xl/sharedStrings.xml" || nom.startsWith("xl/worksheets/") || nom.startsWith("xl/comments") ||
                nom.startsWith("xl/threadedComments/") || nom.startsWith("xl/persons/") || nom.startsWith("xl/drawings/")
            else -> nom.startsWith("ppt/slides/") || nom.startsWith("ppt/notesSlides/") || nom.startsWith("ppt/comments/") ||
                nom == "ppt/commentAuthors.xml" || nom.startsWith("ppt/authors") || nom.startsWith("ppt/diagrams/")
        }
    }

    private val PARAGRAPHES = setOf("p", "si", "is")
    private val TEXTES = setOf("t", "delText", "instrText")
    private val VIDES = setOf("creator", "lastModifiedBy", "Company", "Manager", "keywords", "description")

    private fun enfants(e: Node): Sequence<Node> = generateSequence(e.firstChild) { it.nextSibling }

    private fun traiterXml(octets: ByteArray, nom: String, remplacements: List<Remplacement>): Pair<ByteArray, Int> {
        val f = DocumentBuilderFactory.newInstance().apply {
            isNamespaceAware = true
            isExpandEntityReferences = false
            runCatching { setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) }
        }
        val doc = runCatching { f.newDocumentBuilder().parse(octets.inputStream()) }.getOrNull() ?: return octets to 0
        val racine = doc.documentElement
        var total = 0
        var change = false
        fun texte(e: Element, nouveau: String) {
            if (e.textContent != nouveau) { e.textContent = nouveau; change = true }
        }
        fun attribut(e: Element, nom: String, valeur: String, ns: String? = null) {
            val ancien = if (ns != null) e.getAttributeNS(ns, nom.substringAfter(':')) else e.getAttribute(nom)
            if (ancien == valeur) return
            if (ns != null) e.setAttributeNS(ns, nom, valeur) else e.setAttribute(nom, valeur)
            change = true
        }
        if (nom.endsWith(".rels")) {
            for (rel in elements(racine).filter { it.localName == "Relationship" && it.getAttribute("TargetMode") == "External" }) {
                val (t, n) = remplacer(rel.getAttribute("Target"), remplacements)
                if (n > 0) { attribut(rel, "Target", t); total += n }
            }
        } else if (nom.startsWith("docProps/")) {
            for (e in elements(racine)) {
                if (e.localName in VIDES) texte(e, "")
                else if (e.localName == "title" || e.localName == "subject") {
                    val (t, n) = remplacer(e.textContent, remplacements)
                    if (n > 0) { texte(e, t); total += n }
                }
            }
            // propriétés personnalisées (custom.xml) : valeurs de texte
            if (nom.endsWith("custom.xml")) {
                for (e in elements(racine).filter { it.localName == "lpwstr" }) {
                    val (t, n) = remplacer(e.textContent, remplacements)
                    if (n > 0) { texte(e, t); total += n }
                }
            }
        } else {
            // paragraphes : textes regroupés par paragraphe le plus proche (une valeur coupée par la mise en forme
            // est retrouvée), le texte remplacé va dans le premier morceau touché
            val groupes = LinkedHashMap<Node, MutableList<Element>>()
            val seuls = mutableListOf<Element>()
            for (e in elements(racine)) {
                if (e.localName !in TEXTES) continue
                if (e.localName != "t") { seuls += e; continue }
                var p: Node? = e.parentNode
                while (p != null && p is Element && p.localName !in PARAGRAPHES) p = p.parentNode
                if (p is Element) groupes.getOrPut(p) { mutableListOf() } += e else seuls += e
            }
            for (segments in groupes.values + seuls.map { mutableListOf(it) }) total += remplacerSegments(segments, remplacements)
            if (total > 0) change = true
            // auteurs des commentaires, des révisions et des personnes
            for (e in elements(racine)) {
                if (e.hasAttributeNS(W, "author")) attribut(e, "w:author", "Anonyme", W)
                if (e.hasAttributeNS(W, "initials")) attribut(e, "w:initials", "A", W)
                if (e.localName == "cmAuthor" || e.localName == "author" && e.hasAttribute("name")) {
                    if (e.hasAttribute("name")) attribut(e, "name", "Anonyme")
                    if (e.hasAttribute("initials")) attribut(e, "initials", "A")
                }
                if (e.localName == "person" && e.hasAttribute("displayName")) attribut(e, "displayName", "Anonyme")
                if (e.localName == "author" && !e.hasAttribute("name") && nom.startsWith("xl/comments")) texte(e, "Anonyme")
            }
        }
        // rien à changer : l'original est gardé octet pour octet (aucun risque d'altérer la mise en forme)
        if (!change) return octets to 0
        val sortie = ByteArrayOutputStream()
        doc.xmlStandalone = true
        TransformerFactory.newInstance().newTransformer().apply {
            setOutputProperty(OutputKeys.ENCODING, "UTF-8")
            setOutputProperty(OutputKeys.INDENT, "no")
        }.transform(DOMSource(doc), StreamResult(sortie))
        return sortie.toByteArray() to total
    }

    private const val W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

    private fun elements(racine: Element): List<Element> {
        val liste = mutableListOf<Element>()
        val pile = ArrayDeque<Node>()
        pile.addLast(racine)
        while (pile.isNotEmpty()) {
            val n = pile.removeLast()
            if (n is Element) liste += n
            enfants(n).toList().asReversed().forEach { pile.addLast(it) }
        }
        return liste
    }

    /** Remplace dans des morceaux de texte consécutifs ; le code va dans le morceau où commence la valeur. */
    private fun remplacerSegments(segments: List<Element>, remplacements: List<Remplacement>): Int {
        val textes = segments.map { it.textContent ?: "" }
        val complet = textes.joinToString("")
        val trouves = reperer(complet, remplacements)
        if (trouves.isEmpty()) return 0
        val nouveaux = textes.map { StringBuilder(it) }
        val debuts = IntArray(textes.size)
        var pos = 0
        for (i in textes.indices) { debuts[i] = pos; pos += textes[i].length }
        for ((d, f, code) in trouves.asReversed()) {
            for (i in textes.indices.reversed()) {
                val a = debuts[i]
                val b = a + textes[i].length
                if (b <= d || a >= f) continue
                val de = maxOf(d, a) - a
                val jusque = minOf(f, b) - a
                nouveaux[i].replace(de, jusque, if (d in a until b) code else "")
            }
        }
        for (i in segments.indices) {
            if (nouveaux[i].toString() != textes[i]) {
                segments[i].textContent = nouveaux[i].toString()
                segments[i].setAttributeNS("http://www.w3.org/XML/1998/namespace", "xml:space", "preserve")
            }
        }
        return trouves.size
    }
}
