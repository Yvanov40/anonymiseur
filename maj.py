"""Mises à jour intégrées : vérifier s'il existe une version plus récente sur la page Releases,
la télécharger (empreinte SHA-256 vérifiée) et lancer son installation par-dessus.

Seule la question « quelle est la dernière version ? » est posée à GitHub : aucun document, aucun nom,
aucune donnée de l'ordinateur n'est envoyé. La vérification automatique se désactive dans
« Personnaliser ».
"""
import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path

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


def dossier_telechargements():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                            ("Data4", wintypes.BYTE * 8)]
            u = uuid.UUID("{374DE290-123F-4565-9164-39C4925E467B}")  # FOLDERID_Downloads
            g = GUID(u.fields[0], u.fields[1], u.fields[2], (wintypes.BYTE * 8)(*u.bytes[8:]))
            chemin = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(chemin)) == 0:
                resultat = Path(chemin.value)
                ctypes.windll.ole32.CoTaskMemFree(chemin)
                return resultat
        except Exception:  # noqa: BLE001
            pass
    for nom in ("Downloads", "Téléchargements"):
        if (Path.home() / nom).is_dir():
            return Path.home() / nom
    return Path.home()


def telecharger(fichier, dossier=None, progression=None, timeout=30):
    """Télécharge le fichier d'installation ; progression(fait, total) est appelée en cours de route.
    L'empreinte SHA-256 publiée par GitHub est vérifiée. Renvoie le chemin du fichier."""
    dossier = Path(dossier or dossier_telechargements())
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / fichier["name"]
    partiel = cible.with_name(cible.name + ".partiel")
    total = int(fichier.get("size") or 0)
    empreinte = hashlib.sha256()
    fait = 0
    with _ouvrir(fichier["browser_download_url"], timeout) as r, open(partiel, "wb") as sortie:
        total = int(r.headers.get("Content-Length") or total)
        while True:
            bloc = r.read(256 * 1024)
            if not bloc:
                break
            sortie.write(bloc)
            empreinte.update(bloc)
            fait += len(bloc)
            if progression:
                progression(fait, total)
    attendu = (fichier.get("digest") or "").removeprefix("sha256:")
    if (total and fait != total) or (attendu and empreinte.hexdigest() != attendu):
        partiel.unlink(missing_ok=True)
        raise ValueError("fichier téléchargé incomplet ou abîmé : réessayez")
    os.replace(partiel, cible)
    return cible


def lancer_installation(chemin):
    """Windows : l'installateur remplace la version actuelle puis relance l'Anonymiseur (le programme
    doit se fermer juste après). Mac : l'image disque s'ouvre ; glisser l'application dans Applications."""
    chemin = Path(chemin)
    if sys.platform.startswith("win"):
        subprocess.Popen([str(chemin), "/SILENT", "/SP-", "/NOCANCEL", "/NORESTART"], close_fds=True)
        return "installation"
    subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(chemin)])
    return "ouvert"
