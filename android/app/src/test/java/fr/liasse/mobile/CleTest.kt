package fr.liasse.mobile

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Clé de pseudonymes : même format que Liasse sur ordinateur (noms fictifs). */
class CleTest {
    private val detecteur = Detecteur(emptyList(), emptyList())

    @Test
    fun cleDOrdinateurRelueEtNumerotationQuiSuit() {
        val ordinateur = """
            {"avertissement": "…", "etiquettes": {
              "[PERSONNE_1]": {"valeur": "Paul Vernet", "code": "P1"},
              "[PERSONNE_1b]": {"valeur": "VERNET", "code": "P1"},
              "[PERSONNE_3]": {"valeur": "Claire Fontanel", "code": "P3"},
              "[IBAN_1]": {"valeur": "FR76 3000 6000 0112 3456 7890 189", "code": "B1"}},
             "table": {"PERSONNE|Paul Vernet": "[PERSONNE_1]"}, "alias": {}, "onglets": {}, "caviardes": {"ancien.pdf": {"pages": 1, "bandes": []}}}
        """.trimIndent()
        val defs = Cle.lire(ordinateur)
        assertEquals(listOf("B1", "P1", "P1", "P3"), defs.map { it.code })
        // une nouvelle personne prend P4 (après le plus grand code), pas P3
        val suite = detecteur.definitions(listOf(Trouve("PERSONNE", "Jean Mercier", 0, 0)), defs)
        assertEquals("P4", suite.last().code)

        val texte = Cle.ecrire(suite, mapOf("bail_caviarde.pdf" to Export(2, listOf(Position(0, 10f, 20f, 80f, 32f, "Jean Mercier")), "ab12")), ordinateur)
        val j = JSONObject(texte)
        val etiquettes = j.getJSONObject("etiquettes")
        assertEquals("Jean Mercier", etiquettes.getJSONObject("[PERSONNE_4]").getString("valeur"))
        assertEquals("P4", etiquettes.getJSONObject("[PERSONNE_4]").getString("code"))
        assertEquals(5, etiquettes.length())  // 4 anciennes + Jean Mercier
        assertEquals("[PERSONNE_1b]", j.getJSONObject("table").getString("PERSONNE|VERNET"))
        assertEquals("[IBAN_1]", j.getJSONObject("table").getString("IBAN|fr7630006000011234567890189"))
        val cav = j.getJSONObject("caviardes")
        assertTrue(cav.has("ancien.pdf"))
        val bande = cav.getJSONObject("bail_caviarde.pdf").getJSONArray("bandes").getJSONArray(0)
        assertEquals(0, bande.getInt(0))
        assertEquals("Jean Mercier", bande.getString(5))
        assertEquals(2, cav.getJSONObject("bail_caviarde.pdf").getInt("pages"))
        assertEquals("ab12", cav.getJSONObject("bail_caviarde.pdf").getString("empreinte"))
    }

    @Test
    fun nouvelleCleDuTelephone() {
        val defs = detecteur.definitions(listOf(Trouve("PERSONNE", "Paul Vernet", 0, 0), Trouve("EMAIL", "p.vernet@exemple.fr", 0, 5)))
        val j = JSONObject(Cle.ecrire(defs, emptyMap()))
        assertEquals("p.vernet@exemple.fr", j.getJSONObject("etiquettes").getJSONObject("[EMAIL_1]").getString("valeur"))
        assertEquals("[PERSONNE_1]", j.getJSONObject("table").getString("PERSONNE|Paul Vernet"))
        // relue : mêmes codes
        assertEquals(defs.map { it.code }.sorted(), Cle.lire(j.toString()).map { it.code }.sorted())
    }
}
