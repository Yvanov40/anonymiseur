package fr.liasse.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class DetectionTest {
    private val detecteur = Detecteur(
        File("src/main/assets/mots_courants.txt").readLines(),
        File("src/main/assets/villes.txt").readLines(),
    )

    /** Page fictive : un mot par mot du texte, une ligne par ligne. */
    private fun page(texte: String, numero: Int = 0): TextePage {
        val mots = mutableListOf<Mot>()
        texte.lines().forEachIndexed { l, ligne ->
            var x = 10f
            for (m in ligne.split(" ").filter { it.isNotEmpty() }) {
                mots += Mot(m, x, 20f + l * 14f, x + m.length * 5f, 30f + l * 14f)
                x += m.length * 5f + 4f
            }
        }
        return TextePage(numero, mots)
    }

    private fun valeurs(texte: String) = detecteur.detecter(listOf(page(texte))).map { it.type to it.valeur }

    @Test
    fun texteReconstitue() {
        val p = page("Bonjour Madame\nLigne deux")
        assertEquals("Bonjour Madame\nLigne deux", p.texte)
        assertEquals(listOf(1, 2), p.motsEntre(9, 17))
    }

    @Test
    fun reglesPrincipales() {
        val v = valeurs(
            """
            Entre Monsieur Paul VERNET, demeurant 12 rue des Glycines 33000 Bordeaux,
            et la SCI LES TILLEULS, immatriculée au RCS sous le numéro 732 829 320,
            courriel paul.vernet@exemple.fr, téléphone 06 12 34 56 78,
            IBAN FR76 3000 6000 0112 3456 7890 189, contrat n° 45871236.
            """.trimIndent(),
        )
        assertTrue(v.toString(), ("PERSONNE" to "Paul VERNET") in v)
        assertTrue(v.toString(), v.any { it.first == "ADRESSE" && it.second.startsWith("12 rue des Glycines") })
        assertTrue(v.toString(), ("ORGANISATION" to "LES TILLEULS") in v)
        assertTrue(v.toString(), v.any { it.first == "SIREN" && it.second.replace(" ", "") == "732829320" })
        assertTrue(v.toString(), ("EMAIL" to "paul.vernet@exemple.fr") in v)
        assertTrue(v.toString(), ("TELEPHONE" to "06 12 34 56 78") in v)
        assertTrue(v.toString(), v.any { it.first == "IBAN" })
        assertTrue(v.toString(), ("REFERENCE" to "45871236") in v)
    }

    @Test
    fun pasDeFauxPositifs() {
        val v = valeurs("Le présent bail est consenti pour une durée de neuf années entières et consécutives.\nTotal 41890 Revenus")
        assertTrue(v.toString(), v.isEmpty())
        assertTrue(detecteur.fauxPositif("Le Président"))
        assertFalse(detecteur.fauxPositif("Vernet"))
    }

    @Test
    fun balayageEtCodes() {
        val p1 = page("Madame Claire FONTANEL signe le bail.\nFONTANEL")
        val p2 = page("Annexe : Mme Fontanel et la SARL BOIS DORE.", 1)
        val trouves = detecteur.detecter(listOf(p1, p2))
        val defs = detecteur.definitions(trouves)
        assertEquals(defs.toString(), "P1", defs.first { it.valeur == "Claire FONTANEL" }.code)
        assertEquals("S1", defs.first { it.type == "ORGANISATION" }.code)
        val bandes = detecteur.balayer(listOf(p1, p2), defs)
        // « FONTANEL » seul (page 1, ligne 2) et « Fontanel » (page 2) sont masqués aussi
        val motsP1 = bandes[0]!!.flatMap { it.mots }.map { p1.mots[it].texte }
        assertTrue(motsP1.toString(), motsP1.count { it.startsWith("FONTANEL") } == 2)
        val motsP2 = bandes[1]!!.flatMap { it.mots }.map { p2.mots[it].texte }
        assertTrue(motsP2.toString(), "Fontanel" in motsP2)
        assertTrue(motsP2.toString(), "DORE." in motsP2)
    }

    @Test
    fun controles() {
        assertTrue(luhnOk("732829320"))
        assertFalse(luhnOk("732829321"))
        assertTrue(nirOk("1 85 05 78 006 084 91"))
        assertEquals("ecole", sansAccents("école"))
    }
}
