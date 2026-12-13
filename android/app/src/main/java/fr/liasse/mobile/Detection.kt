package fr.liasse.mobile

import java.text.Normalizer

/**
 * Détection des données personnelles par règles (reprises de l'application pour ordinateur, anonymiser.py) :
 * personnes après une civilité, sociétés avec leur forme juridique, adresses, codes postaux et villes,
 * IBAN, SIRET / SIREN, n° de sécurité sociale, téléphones, e-mails, références de contrats…
 * Une valeur trouvée une fois est ensuite masquée partout dans le document (« balayage »).
 *
 * Ce fichier n'utilise rien d'Android : il est vérifié par les tests (src/test).
 */

/** Un mot d'une page, en points PDF (origine en haut à gauche). */
data class Mot(val texte: String, val x0: Float, val y0: Float, val x1: Float, val y1: Float)

/** Texte d'une page reconstitué à partir de ses mots (une ligne par ligne du document). */
class TextePage(val numero: Int, val mots: List<Mot>) {
    val texte: String
    private val debuts: IntArray

    init {
        val sb = StringBuilder()
        debuts = IntArray(mots.size)
        mots.forEachIndexed { i, m ->
            if (i > 0) sb.append(if (memeLigne(mots[i - 1], m)) " " else "\n")
            debuts[i] = sb.length
            sb.append(m.texte)
        }
        texte = sb.toString()
    }

    /** Indices des mots qui touchent le passage [d, f[ du texte. */
    fun motsEntre(d: Int, f: Int): List<Int> =
        mots.indices.filter { debuts[it] < f && debuts[it] + mots[it].texte.length > d }

    companion object {
        fun memeLigne(a: Mot, b: Mot): Boolean {
            val h = minOf(a.y1 - a.y0, b.y1 - b.y0).coerceAtLeast(1f)
            return kotlin.math.abs((a.y0 + a.y1) / 2 - (b.y0 + b.y1) / 2) < h * 0.5f && b.x0 > a.x0 - 1f
        }
    }
}

/** Valeur trouvée par une règle. */
data class Trouve(val type: String, val valeur: String, val page: Int, val debut: Int)

/** Ligne de la table de correspondance (valeur réelle et son code, ex. « P1 »). */
data class Definition(val cle: String, val type: String, val valeur: String, val code: String)

/** Mots masqués ensemble sur une page, rattachés à une ligne de la table. */
data class Bande(val cle: String, val page: Int, val mots: List<Int>)

val CODES = mapOf(
    "PERSONNE" to "P", "ORGANISATION" to "S", "LIEU" to "L", "ADRESSE" to "A", "CP_VILLE" to "V", "EMAIL" to "E",
    "TELEPHONE" to "T", "IBAN" to "B", "CARTE" to "CB", "SIRET" to "N", "SIREN" to "NS", "NIR" to "SS",
    "DATE_NAISSANCE" to "DN", "LIEU_NAISSANCE" to "LN", "NATIONALITE" to "NA", "TVA" to "TV", "REFERENCE" to "R",
    "MATRICULE" to "M", "PIECE_IDENTITE" to "ID", "NUMERO_FISCAL" to "F", "TELEDECLARANT" to "TD", "AUTRE" to "X",
)

val NOMS_TYPES = mapOf(
    "PERSONNE" to "Personne", "ORGANISATION" to "Société / organisation", "LIEU" to "Lieu", "ADRESSE" to "Adresse",
    "CP_VILLE" to "Code postal et ville", "EMAIL" to "E-mail", "TELEPHONE" to "Téléphone", "IBAN" to "IBAN",
    "CARTE" to "Carte bancaire", "SIRET" to "SIRET", "SIREN" to "SIREN", "NIR" to "N° de sécurité sociale",
    "DATE_NAISSANCE" to "Date de naissance", "LIEU_NAISSANCE" to "Lieu de naissance", "NATIONALITE" to "Nationalité",
    "TVA" to "N° de TVA", "REFERENCE" to "Référence", "MATRICULE" to "Matricule", "PIECE_IDENTITE" to "Pièce d'identité",
    "NUMERO_FISCAL" to "N° fiscal", "TELEDECLARANT" to "N° télédéclarant", "AUTRE" to "Ajouté à la main",
)

val TYPES_NUMEROS = setOf(
    "NUMERO_FISCAL", "TELEDECLARANT", "SIRET", "SIREN", "IBAN", "NIR", "CARTE", "TELEPHONE", "TVA",
    "PIECE_IDENTITE", "MATRICULE",
)

/** Retire les accents en gardant exactement la même longueur (les positions restent valables). */
fun sansAccents(texte: String): String {
    if (texte.all { it.code < 128 }) return texte
    val sb = StringBuilder(texte.length)
    for (c in texte) {
        if (c.code < 128) sb.append(c) else sb.append(Normalizer.normalize(c.toString(), Normalizer.Form.NFD)[0])
    }
    return sb.toString()
}

/** Forme comparable d'une valeur : sans accents, minuscules, espaces simples. */
fun valeurNormale(texte: String): String =
    sansAccents(texte).lowercase().replace(Regex("\\s+"), " ").trim(' ', '.', ',', ';', ':', '(', ')', '«', '»', '"', '\'')

fun luhnOk(chiffres: String): Boolean {
    val d = chiffres.filter { it.isDigit() }.map { it - '0' }
    if (d.isEmpty()) return false
    var total = 0
    d.reversed().forEachIndexed { i, n0 ->
        var n = n0
        if (i % 2 == 1) {
            n *= 2
            if (n > 9) n -= 9
        }
        total += n
    }
    return total % 10 == 0
}

fun nirOk(valeur: String): Boolean {
    val v = valeur.replace(Regex("\\s"), "").uppercase().replace("2A", "19").replace("2B", "18")
    if (v.length != 15 || !v.all { it.isDigit() }) return v.length == 13
    return 97 - (v.substring(0, 13).toLong() % 97) == v.substring(13).toLong()
}

private const val MAJ = "[A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ]"
private const val MOT = "[A-Za-zÀ-ÿ'\\-]"
private const val MOT_REF = "(?:contrat|avenant|police|dossier|client|adh[ée]rent|soci[ée]taire|abonn[ée]|abonnement|" +
    "souscripteur|sinistre|commande|bon\\s+de\\s+commande|compte\\s+client|r[ée]f[ée]rence|r[ée]f\\.?)"
private const val NUM_REF = "(?:n\\s?[°ºo]\\.?|num[ée]ro|no\\.)"
private const val FIN_REF = "(?![A-Z0-9\\-/_]|[ ]\\d{2}|[.,]\\d)" +
    "(?!\\s*(?:€|euros?\\b|eur\\b|%|mois\\b|ans?\\b|ann[ée]es?\\b|jours?\\b|semaines?\\b|heures?\\b|h\\b|" +
    "ht\\b|ttc\\b|m2|m²|km\\b|pages?\\b|exemplaires?\\b|unit[ée]s?\\b))"
private const val VALEUR_REF = "(?<v>[A-Z0-9](?:[A-Z0-9\\-/_.]|[ ](?=\\d{2}))*[A-Z0-9])$FIN_REF"
private val DATE_SEULE = Regex("""\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}""")
private val MOTS_ENTREPRISE = Regex(
    """(?iu)sir[ée]n|siret|\br\.?\s?c\.?\s?s\b|immatricul|registre|identifiant|identification|n°\s*tva|tva intra|kbis|soci[ée]t[ée]""",
)
private val MONTANTS = Regex("""(?<![\w])\d{1,3}(?:[   .]\d{3})+(?:,\d+)?(?![\w])|(?<![\w])\d{3,}(?![\w])""")

private fun referenceOk(v: String): Boolean = v.trim().count { it.isDigit() } >= 3 && !DATE_SEULE.matches(v.trim())

/** Une règle : type, motif (groupe « v » = partie masquée, sinon tout), contrôle éventuel. */
class Regle(val type: String, motif: String, val controle: ((String, String, Int, Int) -> Boolean)? = null) {
    // \w et \b reconnaissent les lettres accentuées : d'office sous Android (ICU, qui refuse « (?U) »),
    // avec « (?U) » sur un ordinateur (essais)
    val regex = Regex(if (SOUS_ANDROID) motif else "(?U)$motif")
}

private val SOUS_ANDROID = System.getProperty("java.vm.name").orEmpty().contains("Dalvik", ignoreCase = true)

class Detecteur(motsCourants: Collection<String>, villes: Collection<String>) {
    private val courants = motsCourants.map { sansAccents(it.trim().lowercase()) }.filter { it.isNotEmpty() }.toHashSet()
    private val villes = villes.map { it.trim().lowercase() }.filter { it.isNotEmpty() }.toHashSet()

    /** Vrai si le texte n'est fait que de mots courants (donc pas un nom propre). */
    fun fauxPositif(texte: String): Boolean {
        val t = texte.lowercase().trim(' ', '.', ',', ':', ';', '\'', '’', '«', '»', '"', '(', ')', '[', ']', '-', '–')
        if (t.length < 2 || sansAccents(t) in courants) return true
        val mots = Regex("[\\p{L}\\d'’-]+").findAll(t).map { it.value }.toList()
        return mots.isEmpty() || mots.all { sansAccents(it) in courants || it.length < 2 || it.all(Char::isDigit) }
    }

    /** « 33000 Bordeaux » oui ; « 41890 Revenus » (montant d'un tableau) non. */
    fun villePlausible(texte: String): Boolean {
        val ville = texte.replace(Regex("^\\d{5}\\s+"), "").trim()
        val premier = ville.split(' ', '-').first()
        if (ville.lowercase() in villes || premier.lowercase() in villes) return true
        if (fauxPositif(ville) || fauxPositif(premier)) return false
        if (Regex("\\w-\\w").containsMatchIn(ville) && ville.count { it.isUpperCase() } >= 2) return true
        if (ville == ville.uppercase() && ville.count { it.isLetter() } >= 3) return true
        return true
    }

    /** SIREN / SIRET sans mot-clé : clé exacte, et pas un montant au milieu d'un tableau. */
    private fun numeroEntrepriseOk(v: String, texte: String, d: Int, f: Int): Boolean {
        if (!luhnOk(v)) return false
        if (MOTS_ENTREPRISE.containsMatchIn(texte.substring(maxOf(0, d - 90), minOf(texte.length, f + 60)))) return true
        if (Regex("\\d[   ]$").containsMatchIn(texte.substring(maxOf(0, d - 2), d))) return false
        val autour = texte.substring(maxOf(0, d - 160), d) + " " + texte.substring(f, minOf(texte.length, f + 160))
        return MONTANTS.findAll(autour).count() < 3
    }

    private val pasFaux: (String, String, Int, Int) -> Boolean = { v, _, _, _ -> !fauxPositif(v) }

    val regles: List<Regle> = listOf(
        Regle("EMAIL", """[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"""),
        Regle("NUMERO_FISCAL", """(?i)(?:num[ée]ro|n°|identifiant)\s+fiscal[^\d\n]{0,30}(?<v>\d(?: ?\d){12})(?!\d)"""),
        Regle("NUMERO_FISCAL", """(?i)\bSPI\b\s*:?\s*(?<v>\d(?: ?\d){12})(?!\d)"""),
        Regle("TELEDECLARANT", """(?i)(?:n°|num[ée]ro)\s+(?:de\s+)?(?:t[ée]l[ée])?d[ée]clarant[^\d\n]{0,10}(?<v>\d(?: ?\d){7,15})"""),
        // « société civile LES FAUVETTES » : nom en CAPITALES après « société … »
        Regle(
            "ORGANISATION",
            """(?i:soci[ée]t[ée])(?:[ \t]+(?i:civile(?:[ \t]+immobili[èe]re|[ \t]+de[ \t]+moyens)?|""" +
                """par[ \t]+actions[ \t]+simplifi[ée]e(?:[ \t]+unipersonnelle)?|anonyme|""" +
                """[àa][ \t]+responsabilit[ée][ \t]+limit[ée]e|en[ \t]+nom[ \t]+collectif|d[ée]nomm[ée]e))?[ \t]+""" +
                """[«"“]?[ \t]*(?<v>(?:LES|LE|LA|L'|DES|DU|DE)?[ \t]*[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9'’&\-]+""" +
                """(?:[ \t]+(?:&|ET|DE|DES|DU|LA|LE|LES)?[ \t]*[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9'’&\-]+){0,4})(?![a-zà-ÿ])""",
        ) { v, _, _, _ -> !fauxPositif(v) && !Regex("[\\d ]+").matches(v) && v.replace(Regex("\\W"), "").length >= 3 },
        // « SAINT-PALAIS-SUR-MER (17420) »
        Regle(
            "CP_VILLE",
            """\b(?<v>[A-ZÀ-Ý][A-Za-zÀ-ÿ'’]+(?:[ \-](?:sur|sous|en|de|du|des|la|le|les|lès|aux|[A-ZÀ-Ý][A-Za-zÀ-ÿ'’]+)){0,5}""" +
                """[ \t]*\((?:0[1-9]|[1-8]\d|9[0-8])\d{3}\))""",
        ) { v, _, _, _ -> villePlausible(v.replace(Regex("\\s*\\(.*"), "")) },
        // Nom de société après sa forme juridique (« SCI LES TILLEULS », « SARL Dupont & Fils »)
        Regle(
            "ORGANISATION",
            """\b(?:SCI|SCCV|SCPI|SCP|SCM|SCEA|SCOP|SCIC|SCA|SCS|SC|SARLU|SARL|SASU|SAS|SELARL|SELASU|SELAS|SELAFA|""" +
                """SELCA|SELEURL|SPFPL|EURL|SNC|GAEC|EARL|GIE|SEM|SEP|SA)[ \t]+""" +
                """(?<v>(?:(?:DES|DU|DE|LES|LA|LE|L'|D'|ET|&)[ \t]+)?[A-ZÀ-Ý0-9][\w'’\-]*""" +
                """(?:[ \t]+(?:(?:des|du|de|les|la|le|et|&|DES|DU|DE|LES|LA|LE|ET)[ \t]+)?""" +
                """(?!\d+(?:\s?(?:bis|ter))?,?\s+(?i:rue|avenue|av\.|bd|boulevard|place|chemin|all[ée]e|impasse|route|quai|cours)\b)""" +
                """(?!(?i:monsieur|madame|mademoiselle|messieurs|mme|mlle|ma[iî]tre|docteur|dr|me|m)\b\.?)""" +
                """[A-ZÀ-Ý0-9][\w'’\-]*){0,5})""",
        ) { v, _, _, _ -> !fauxPositif(v) && !Regex("[\\d ]+").matches(v) },
        // Holdings : « QWX HOLDING », « holding QWX »
        Regle("ORGANISATION", """(?<![\w'’])(?<v>(?:[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9&'’\-]*[ \t]+){1,3}(?:HOLDING|Holding)S?)(?![\w])""") { v, _, _, _ ->
            !fauxPositif(v.replace(Regex("(?i)\\s*holdings?$"), ""))
        },
        Regle("ORGANISATION", """(?i:holding)[ \t]+(?<v>[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9&'’\-]+(?:[ \t]+[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9&'’\-]+){0,2})(?![a-zà-ÿ])""") { v, _, _, _ ->
            !fauxPositif(v) && v.replace(Regex("\\W"), "").length >= 2
        },
        // Nom après une civilité, même en capitales (« Monsieur Paul VERNET »)
        Regle(
            "PERSONNE",
            """\b(?:Monsieur|Madame|Mademoiselle|MONSIEUR|MADAME|MADEMOISELLE|M\.|Mme|Mlle|Mr|Me|Ma[iî]tre|MA[IÎ]TRE|""" +
                """Dr\.?|DR\.?|Docteur|DOCTEUR|Pr\.?|PR\.?|Professeur|PROFESSEUR)[ \t]+""" +
                """(?<v>[A-ZÀ-Ý][A-Za-zÀ-ÿ'’\-]+(?:[ \t]+(?:(?:de|du|des|d'|le|la|van|von|ben|el)[ \t]+)?""" +
                """[A-ZÀ-Ý][A-Za-zÀ-ÿ'’\-]+){0,3})""",
            pasFaux,
        ),
        // Signature « NOM Prénom » seule sur sa ligne
        Regle(
            "PERSONNE",
            """(?m)^[ \t]*(?<v>[A-ZÀ-Ý]{2,}(?:[-' ][A-ZÀ-Ý]{2,})?(?:[ \t]+[A-ZÀ-Ý][a-zà-ÿ]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?){1,3})[ \t]*$""",
        ) { v, _, _, _ -> !fauxPositif(v.split(" ").first()) && !fauxPositif(v) },
        Regle(
            "SIREN",
            """(?i)(?:SIRET|SIREN|R\.?C\.?S\.?|registre du commerce[^\n]{0,70}?|immatricul[ée]+[^\n]{0,90}?)""" +
                """\s*(?:sous le )?(?:n[°o]|num[ée]ro)?\s*:?\s*(?<v>(?:[A-Z]\s)?\d{3}\s?\d{3}\s?\d{3}(?:\s?\d{5})?)\b""",
        ),
        Regle("IBAN", """\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,3})?\b"""),
        Regle("NIR", """(?i)(?:s[ée]curit[ée]\s+sociale|n°\s*s[ée]cu|n°\s*ss|\bNIR\b)\s*:?\s*(?<v>[12](?: ?[\dAB]){12,14})"""),
        Regle("NIR", """\b[12] ?\d{2} ?(?:0[1-9]|1[0-2]|[2-9]\d) ?(?:\d{2}|2[AB]) ?\d{3} ?\d{3}(?: ?\d{2})?\b""") { v, _, _, _ -> nirOk(v) },
        Regle("TVA", """\bFR\s?[0-9A-Z]{2}\s?\d{3}\s?\d{3}\s?\d{3}\b"""),
        Regle("SIRET", """(?<![\d.,])\d{3} ?\d{3} ?\d{3} ?\d{5}(?![\d]|[.,]\d)""", ::numeroEntrepriseOk),
        Regle("SIRET", """(?<![\d|])(?:\d[ \t|]{1,4}){13}\d(?![\d|])""") { v, _, _, _ -> luhnOk(v) },
        Regle("SIREN", """(?<![\d.,])(?:\d{9}|\d{3} \d{3} \d{3})(?![\d]|[.,]\d| \d)""", ::numeroEntrepriseOk),
        Regle(
            "CARTE",
            """(?<![\d.,])(?:\d{4}([ \-]?)\d{4}\1\d{4}\1\d{4}(?:\1\d{1,3})?|\d{4}[ \-]?\d{6}[ \-]?\d{5})(?![\d]|[.,]\d)""",
        ) { v, _, _, _ -> luhnOk(v) },
        Regle("TELEPHONE", """(?:(?:\+|00)33 ?(?:\(0\) ?)?|(?<!\d)0)[1-9](?:[ .\-]?\d{2}){4}(?!\d)"""),
        Regle(
            "ADRESSE",
            """(?i)\b\d{1,4}(?:\s?[-–à]\s?\d{1,4})?(?:\s?(?:bis|ter))?,?[ \t]+(?:rue|avenue|av\.|boulevard|bd|place|chemin|all[ée]e|impasse|route|quai|cours|square|r[ée]sidence|lotissement)""" +
                """[ \t]+[A-Za-zÀ-ÿ'’\- ]{0,50}[A-Za-zÀ-ÿ]""",
        ),
        Regle(
            "CP_VILLE",
            """(?<![\d\-–] )(?<![\d.,\-–])\b(?:0[1-9]|[1-8]\d|9[0-8])\d{3}[ \t]+$MAJ$MOT+""" +
                """(?:[ \-](?!SIRE|RCS|TVA|T[ée]l|Fax|Email|Tél)$MAJ$MOT+){0,3}""",
        ) { v, _, _, _ -> villePlausible(v) },
        Regle("DATE_NAISSANCE", """(?i)(?:n[ée]e?|n[ée]\(e\))\s+le\s+\d{1,2}(?:er)?[\s/.\-](?:\d{1,2}|[a-zéû]+)[\s/.\-]\d{2,4}"""),
        Regle("DATE_NAISSANCE", """(?i)date\s+de\s+naissance\s*:?\s*(?<v>\d{1,2}(?:er)?[\s/.\-](?:\d{1,2}|[a-zéû]+)[\s/.\-]\d{2,4})"""),
        Regle("LIEU_NAISSANCE", """(?:n[ée]e?|n[ée]\(e\))\s+(?:le\s+\S+\s+)?(?:à|a)\s+(?<v>$MAJ$MOT+(?:[\s\-]$MAJ$MOT+)*(?:\s?\(\d{2,3}\))?)"""),
        Regle("NATIONALITE", """(?i)nationalit[ée]\s*:?\s*(?:de\s+)?(?<v>[A-Za-zÀ-ÿ\-]{4,})"""),
        // Contrats : la valeur est masquée, le libellé reste lisible
        Regle("REFERENCE", """(?i)$MOT_REF(?:\s+[A-Za-zÀ-ÿ'’]+){0,3}?\s*$NUM_REF\s*:?\s*$VALEUR_REF""") { v, _, _, _ -> referenceOk(v) },
        Regle(
            "REFERENCE",
            """(?i)$NUM_REF\s*(?:d[eu]\s+|d['’]\s*)?(?:l['’]\s*|la\s+|votre\s+)?$MOT_REF(?:\s+(?:est|:)\s*(?:le\s+|la\s+)?|\s*:?\s*)$VALEUR_REF""",
        ) { v, _, _, _ -> referenceOk(v) },
        Regle("REFERENCE", """(?i)(?:(?:r[ée]f[ée]rence|r[ée]f\.?|identifiant|id|code)\s+)?$MOT_REF\s*:\s*$VALEUR_REF""") { v, _, _, _ -> referenceOk(v) },
        Regle(
            "REFERENCE",
            """(?i)(?:contrat|police|dossier|adh[ée]rent|soci[ée]taire|sinistre)\s+(?<v>(?=[A-Z0-9\-/]*\d{5})[A-Z0-9][A-Z0-9\-/_.]*[A-Z0-9])\b$FIN_REF""",
        ) { v, _, _, _ -> referenceOk(v) },
        Regle(
            "MATRICULE",
            """(?i)(?:matricule|(?:n[°o]|num[ée]ro|identifiant|id)\s+(?:de\s+)?(?:salari[ée]|employ[ée]|agent|personnel))""" +
                """\s*(?:n[°o])?\s*:?\s*(?<v>[A-Z0-9][A-Z0-9\-]{2,})""",
        ),
        Regle(
            "PIECE_IDENTITE",
            """(?i)(?:carte\s+(?:nationale\s+)?d'?\s?identit[ée]|CNI|passeport|titre\s+de\s+s[ée]jour|permis\s+de\s+conduire|permis)""" +
                """[^\n\d]{0,25}?(?<v>(?=[A-Z0-9]*\d)[A-Z0-9]{8,14})\b""",
        ),
    )

    /** Toutes les valeurs trouvées par les règles, sans chevauchement (la plus longue l'emporte). */
    fun detecter(pages: List<TextePage>): List<Trouve> {
        val resultat = mutableListOf<Trouve>()
        for (p in pages) {
            val zones = mutableListOf<Triple<IntRange, String, String>>()
            for (r in regles) {
                for (m in r.regex.findAll(p.texte)) {
                    val g = runCatching { m.groups["v"] }.getOrNull() ?: m.groups[0]!!
                    val brut = g.value
                    val valeur = brut.trim().trimEnd('.', ',', ';', ':')
                    if (valeur.length < 2) continue
                    val d = g.range.first + brut.indexOf(valeur.first())
                    val f = d + valeur.length
                    if (r.controle != null && !r.controle.invoke(valeur, p.texte, d, f)) continue
                    zones += Triple(d until f, r.type, valeur)
                }
            }
            val gardees = mutableListOf<Triple<IntRange, String, String>>()
            for (z in zones.sortedWith(compareBy({ it.first.first }, { -it.first.last }))) {
                if (gardees.none { it.first.first <= z.first.last && z.first.first <= it.first.last }) gardees += z
            }
            gardees.forEach { resultat += Trouve(it.second, it.third, p.numero, it.first.first) }
        }
        return resultat
    }

    /** Lignes de la table : une par valeur distincte, codes numérotés par type dans l'ordre du document. */
    fun definitions(trouves: List<Trouve>, existantes: List<Definition> = emptyList()): List<Definition> {
        val liste = existantes.toMutableList()
        // numérotation qui reprend après le plus grand code existant (clé reprise d'un autre document : P1…P7 -> P8)
        val compteurs = mutableMapOf<String, Int>()
        existantes.forEach { d ->
            val n = d.code.dropWhile { !it.isDigit() }.takeWhile { it.isDigit() }.toIntOrNull() ?: 0
            compteurs[d.type] = maxOf(compteurs[d.type] ?: 0, n)
        }
        for (t in trouves.sortedWith(compareBy({ it.page }, { it.debut }))) {
            val cle = valeurNormale(t.valeur)
            if (cle.isEmpty() || liste.any { it.cle == cle }) continue
            val n = (compteurs[t.type] ?: 0) + 1
            compteurs[t.type] = n
            liste += Definition(cle, t.type, t.valeur, (CODES[t.type] ?: "X") + n)
        }
        return liste
    }

    /** Motifs qui retrouvent une valeur partout (sans tenir compte des accents, de la casse ni des espaces). */
    fun motifs(d: Definition): List<Regex> {
        val liste = mutableListOf<Regex>()
        if (d.type in TYPES_NUMEROS) {
            val signes = d.valeur.filter { !it.isWhitespace() && it != '.' && it != '-' }
            if (signes.length >= 4) {
                liste += Regex("(?<![\\p{L}\\d])" + signes.map { Regex.escape(sansAccents(it.toString())) }.joinToString("[ .\\-]?") + "(?![\\p{L}\\d])", RegexOption.IGNORE_CASE)
            }
            return liste
        }
        val mots = sansAccents(d.valeur).split(Regex("\\s+")).filter { it.isNotEmpty() }
        if (mots.isEmpty()) return liste
        liste += Regex("(?<![\\p{L}\\d])" + mots.joinToString("\\s+") { Regex.escape(it) } + "(?![\\p{L}\\d])", RegexOption.IGNORE_CASE)
        // « Paul VERNET » : « VERNET » ou « Vernet » seul est aussi masqué (prénom courant ou mot banal exclus)
        if (d.type == "PERSONNE" && mots.size >= 2) {
            for (m in d.valeur.split(Regex("\\s+"))) {
                if (m.length >= 3 && m.first().isUpperCase() && !fauxPositif(m)) {
                    liste += Regex("(?<![\\p{L}\\d])" + Regex.escape(sansAccents(m)) + "(?![\\p{L}\\d])", RegexOption.IGNORE_CASE)
                }
            }
        }
        return liste
    }

    /** Remplacements pour l'export Word / Excel / PowerPoint : valeur -> [code], les plus longues d'abord. */
    fun remplacements(definitions: List<Definition>): List<Office.Remplacement> =
        definitions.sortedByDescending { it.valeur.length }.flatMap { d -> motifs(d).map { Office.Remplacement(it, "[${d.code}]") } }

    /** Bandes de chaque page : chaque mot est rattaché à une seule ligne de la table (la plus longue d'abord). */
    fun balayer(pages: List<TextePage>, definitions: List<Definition>): Map<Int, List<Bande>> {
        val resultat = mutableMapOf<Int, MutableList<Bande>>()
        val ordre = definitions.sortedByDescending { it.valeur.length }
        val motifs = ordre.associateWith { motifs(it) }
        for (p in pages) {
            val texte = sansAccents(p.texte)
            val pris = BooleanArray(p.mots.size)
            for (d in ordre) {
                for (rx in motifs[d].orEmpty()) {
                    for (m in rx.findAll(texte)) {
                        val mots = p.motsEntre(m.range.first, m.range.last + 1).filter { !pris[it] }
                        if (mots.isEmpty()) continue
                        mots.forEach { pris[it] = true }
                        resultat.getOrPut(p.numero) { mutableListOf() } += Bande(d.cle, p.numero, mots)
                    }
                }
            }
        }
        return resultat
    }
}
