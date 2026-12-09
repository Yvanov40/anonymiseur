package fr.liasse.mobile

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/** Document ouvert récemment (lien vers le fichier d'origine, gardé avec la permission de le relire). */
data class Recent(val uri: String, val nom: String, val date: Long, val pages: Int)

/** Réglages gardés sur le téléphone : thème, documents récents, page où l'on s'était arrêté. */
class Reglages(ctx: Context) {
    private val p = ctx.getSharedPreferences("liasse", Context.MODE_PRIVATE)

    var ambiance: String
        get() = p.getString("ambiance", "papier") ?: "papier"
        set(v) = p.edit().putString("ambiance", v).apply()

    /** Thème sombre automatique quand le téléphone passe en sombre (le thème clair choisi revient ensuite). */
    var suivreSysteme: Boolean
        get() = p.getBoolean("suivre_systeme", true)
        set(v) = p.edit().putBoolean("suivre_systeme", v).apply()

    fun recents(): List<Recent> = runCatching {
        val a = JSONArray(p.getString("recents", "[]"))
        (0 until a.length()).map { i ->
            val o = a.getJSONObject(i)
            Recent(o.getString("uri"), o.getString("nom"), o.getLong("date"), o.optInt("pages"))
        }
    }.getOrDefault(emptyList())

    fun noterRecent(r: Recent): List<Recent> {
        val liste = (listOf(r) + recents().filter { it.uri != r.uri && it.nom != r.nom }).take(12)
        ecrire(liste)
        return liste
    }

    fun retirerRecent(uri: String): List<Recent> {
        val liste = recents().filter { it.uri != uri }
        ecrire(liste)
        return liste
    }

    private fun ecrire(liste: List<Recent>) {
        val a = JSONArray()
        liste.forEach { a.put(JSONObject().put("uri", it.uri).put("nom", it.nom).put("date", it.date).put("pages", it.pages)) }
        p.edit().putString("recents", a.toString()).apply()
    }

    fun page(document: String): Int = p.getInt("page:$document", 0)

    fun noterPage(document: String, page: Int) {
        p.edit().putInt("page:$document", page).apply()
    }
}
