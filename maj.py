"""Mises à jour : vérifier s'il existe une version plus récente sur la page Releases et la signaler.
Le téléchargement passe par le navigateur et l'installation est lancée par l'utilisateur lui-même
(« mode prudent » : un programme qui télécharge puis exécute un installateur en silence est souvent bloqué,
voire supprimé, par les antivirus des ordinateurs professionnels).

Seule la question « quelle est la dernière version ? » est posée à GitHub : aucun document, aucun nom,
aucune donnée de l'ordinateur n'est envoyé. La vérification automatique se désactive dans
« Personnaliser ».
"""
import json
import os
import re
import ssl
import sys
import urllib.request

DEPOT = "Yvanov40/anonymiseur"
API = f"https://api.github.com/repos/{DEPOT}/releases/latest"
PAGE = f"https://github.com/{DEPOT}/releases/latest"
AGENT = "Liasse-mise-a-jour"


def numero(texte):
    """« v24 », « 30/11/2026 - v24 », « 24 » -> 24."""
    m = re.search(r"v?(\d+)\s*$", str(texte or "").strip())
    return int(m.group(1)) if m else None


def version_installee():
    from version import NUMERO
    return numero(NUMERO)


def contexte_ssl():
    """Certificats du système (Windows, Linux) ; sinon ceux de certifi (Mac, application emballée)."""
    ctx = ssl.create_default_context()
    try:
        if ctx.cert_store_stats().get("x509_ca", 0) == 0 and not os.environ.get("SSL_CERT_FILE"):
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        pass
    return ctx


def _ouvrir(url, timeout):
    requete = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(requete, timeout=timeout, context=contexte_ssl())


def fichier_pour_ce_systeme(fichiers):
    """Le fichier d'installation qui convient à cet ordinateur parmi ceux de la publication."""
    # Windows : « Installer-Liasse-NN.exe » (la copie « Installer-Anonymiseur-NN.exe » ne sert qu'aux versions
    # installées avant le changement de nom)
    for f in sorted(fichiers, key=lambda f: "Liasse" not in f.get("name", "")):
        nom = f.get("name", "")
        if sys.platform.startswith("win") and re.fullmatch(r"Installer-(Liasse|Anonymiseur)-\d+\.exe", nom):
            return f
        if sys.platform == "darwin" and nom.endswith("-Mac.dmg"):
            return f
    return None


def derniere_version(timeout=8):
    """{"numero", "nom", "page", "fichier"} de la dernière publication, ou None si injoignable."""
    with _ouvrir(API, timeout) as r:
        donnees = json.loads(r.read().decode("utf-8"))
    n = numero(donnees.get("tag_name"))
    if n is None:
        return None
    return {"numero": n, "nom": donnees.get("name") or donnees.get("tag_name"),
            "page": donnees.get("html_url") or PAGE,
            "fichier": fichier_pour_ce_systeme(donnees.get("assets") or [])}


def nouvelle_version(timeout=8):
    """La dernière publication si elle est plus récente que celle installée, sinon None."""
    info = derniere_version(timeout)
    installee = version_installee()
    if info and installee is not None and info["numero"] > installee:
        return info
    return None


def lien_telechargement(info):
    """Adresse à ouvrir dans le navigateur : le fichier d'installation de cet ordinateur, sinon la page."""
    fichier = info.get("fichier") or {}
    return fichier.get("browser_download_url") or info.get("page") or PAGE
