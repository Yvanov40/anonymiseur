package fr.liasse.mobile

import org.json.JSONArray
import org.json.JSONObject

/** Bande d'un PDF exporté, pour la remise en clair : page, rectangle (points) et vraie valeur. */
data class Position(val page: Int, val x0: Float, val y0: Float, val x1: Float, val y1: Float, val valeur: String)

/** PDF exporté : nombre de pages, bandes, et empreinte SHA-256 du fichier (retrouvé même renommé). */
data class Export(val pages: Int, val positions: List<Position>, val empreinte: String = "")

/**
 * Clé de pseudonymes au format de Liasse pour ordinateur (« cle_pseudonymes_NE_PAS_PARTAGER.json ») :
 * mêmes codes d'un document à l'autre, et remise en clair sur l'ordinateur des PDF exportés du téléphone.
 */
object Cle {
    const val NOM = "cle_pseudonymes_NE_PAS_PARTAGER.json"
    private val ETIQUETTE = Regex("""\[(.+)_(\d+)([a-z]?)]""")

    /** [PERSONNE_1b] -> [PERSONNE_1] (même valeur, autre écriture). */
    fun baseEtiquette(e: String): String = e.replace(Regex("""_(\d+)[a-z]]$"""), "_$1]")

    fun numero(code: String): Int = code.dropWhile { !it.isDigit() }.takeWhile { it.isDigit() }.toIntOrNull() ?: 0

    /** Définitions (valeur et code) contenues dans une clé ; les autres écritures d'une même valeur gardent son code. */
    fun lire(texte: String): List<Definition> {
        val racine = JSONObject(texte.removePrefix("﻿"))
        val etiquettes = racine.optJSONObject("etiquettes") ?: throw IllegalArgumentException("ce fichier n'est pas une clé de Liasse")
        val liste = mutableListOf<Definition>()
        for (etiquette in etiquettes.keys().asSequence().sorted()) {
            val m = ETIQUETTE.matchEntire(etiquette) ?: continue
            val type = m.groupValues[1]
            val info = etiquettes.optJSONObject(etiquette) ?: continue
            val valeur = info.optString("valeur").trim()
            val cle = valeurNormale(valeur)
            if (cle.isEmpty() || liste.any { it.cle == cle }) continue
            val code = info.optString("code").ifBlank { (CODES[type] ?: type.take(2)) + m.groupValues[2] }
            liste += Definition(cle, type, valeur, code)
        }
        return liste
    }

    private fun cleTable(d: Definition): String {
        val propre = d.valeur.trim().replace(Regex("\\s+"), " ")
        return if (d.type in TYPES_NUMEROS && propre.count { it.isDigit() } >= 9) {
            "${d.type}|" + propre.lowercase().filter { it.isLetterOrDigit() }
        } else "${d.type}|$propre"
    }

    /**
     * Clé complétée : l'ancienne (reprise ou déjà enregistrée) + les valeurs de ce document + la position des bandes
     * de chaque PDF exporté (« caviardes »), pour pouvoir le remettre en clair avec Liasse sur ordinateur.
     */
    fun ecrire(definitions: List<Definition>, caviardes: Map<String, Export>, ancienne: String? = null): String {
        val racine = ancienne?.let { runCatching { JSONObject(it.removePrefix("﻿")) }.getOrNull() } ?: JSONObject()
        val etiquettes = racine.optJSONObject("etiquettes") ?: JSONObject()
        val table = racine.optJSONObject("table") ?: JSONObject()
        val valeurs = etiquettes.keys().asSequence().associateWith { valeurNormale(etiquettes.getJSONObject(it).optString("valeur")) }
        for (d in definitions) {
            val n = numero(d.code)
            if (n == 0) continue
            val base = "[${d.type}_$n]"
            // même valeur déjà dans la clé : même étiquette ; autre écriture d'un même code : [TYPE_nb], [TYPE_nc]…
            var etiquette = valeurs.entries.firstOrNull { (e, v) -> v == d.cle && baseEtiquette(e) == base }?.key
            if (etiquette == null) {
                etiquette = (listOf(base) + ('b'..'z').map { base.dropLast(1) + it + "]" }).first { !etiquettes.has(it) }
                etiquettes.put(etiquette, JSONObject().put("valeur", d.valeur).put("code", d.code))
            }
            table.put(cleTable(d), etiquette)
        }
        val cav = racine.optJSONObject("caviardes") ?: JSONObject()
        for ((nom, contenu) in caviardes) {
            val bandes = JSONArray()
            for (p in contenu.positions) {
                bandes.put(JSONArray().put(p.page).put(arrondi(p.x0)).put(arrondi(p.y0)).put(arrondi(p.x1)).put(arrondi(p.y1)).put(p.valeur))
            }
            val entree = JSONObject().put("pages", contenu.pages).put("bandes", bandes)
            if (contenu.empreinte.isNotEmpty()) entree.put("empreinte", contenu.empreinte)
            cav.put(nom, entree)
        }
        racine.put("avertissement", "Ce fichier contient les VRAIES données. Ne jamais le partager ni l'envoyer.")
        racine.put("etiquettes", etiquettes)
        racine.put("table", table)
        if (!racine.has("alias")) racine.put("alias", JSONObject())
        if (!racine.has("onglets")) racine.put("onglets", JSONObject())
        racine.put("caviardes", cav)
        return racine.toString(1)
    }

    private fun arrondi(v: Float): Double = Math.round(v * 100.0) / 100.0
}
