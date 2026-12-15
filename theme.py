"""Apparence de l'Anonymiseur : réglages personnalisables, palette et éléments graphiques modernes
(cartes arrondies avec ombre portée, boutons arrondis, interrupteurs, sélecteurs).

Les formes sont dessinées avec Pillow (contours lissés, ombres floutées) puis affichées par Tk :
aucune bibliothèque d'interface supplémentaire n'est nécessaire.
"""
import json
import os
import sys
import tkinter as tk
from pathlib import Path

from echelle import px

MAC = sys.platform == "darwin"
WINDOWS = sys.platform.startswith("win")

# ------------------------------------------------------------------ réglages

# Couleurs proposées : (nom affiché, accent principal, accent secondaire)
PALETTES = {
    "nuit": ("Nuit et or", "#0e2d39", "#a77d2f"),
    "ocean": ("Océan", "#1565c0", "#00897b"),
    "indigo": ("Indigo", "#4f46e5", "#db2777"),
    "foret": ("Forêt", "#2e6b3f", "#b08d3c"),
    "bordeaux": ("Bordeaux", "#8e2443", "#c9a227"),
    "ardoise": ("Ardoise", "#334155", "#0ea5e9"),
    "corail": ("Corail", "#d9480f", "#2f4858"),
    "prune": ("Prune", "#6b2d5c", "#e0a100"),
}
# Thèmes complets : toutes les couleurs de la fenêtre (fonds, cartes, colonne, texte, bordures, zone du document)
# et des accents assortis. La couleur principale peut ensuite être changée (« Couleur principale »).
AMBIANCES = {
    "papier": dict(nom="Papier", sombre=False, fond="#f3f1ec", carte="#ffffff", carte_haute="#faf8f4",
                   bordure="#e4dfd5", texte="#1d2733", discret="#5f6570", rail="#ebe8e1", document="#e4e1da",
                   accent="#0e2d39", second="#a77d2f"),
    "porcelaine": dict(nom="Porcelaine", sombre=False, fond="#eef1f5", carte="#ffffff", carte_haute="#f7f9fc",
                       bordure="#dde3eb", texte="#141c27", discret="#5f6b7a", rail="#e5e9ef", document="#dfe4eb",
                       accent="#2456d6", second="#0e9f8f"),
    "sable": dict(nom="Sable", sombre=False, fond="#efe7d8", carte="#fdf9f1", carte_haute="#f8f1e4",
                  bordure="#e2d5bf", texte="#3a2d20", discret="#6c5c47", rail="#e7dcc9", document="#e2d6c1",
                  accent="#8a4a26", second="#4f7a5a"),
    "sauge": dict(nom="Sauge", sombre=False, fond="#e9eee8", carte="#fcfdfb", carte_haute="#f4f7f2",
                  bordure="#d4ddd2", texte="#1c2a21", discret="#53635a", rail="#dfe6dd", document="#d9e0d6",
                  accent="#2f6b45", second="#a0782e"),
    "graphite": dict(nom="Graphite", sombre=True, fond="#131519", carte="#1c1f25", carte_haute="#24282f",
                     bordure="#2f343d", texte="#e8eaed", discret="#99a1ac", rail="#17191e", document="#0e1013",
                     accent="#8ab4f8", second="#e2b45a"),
    "minuit": dict(nom="Minuit", sombre=True, fond="#0c1424", carte="#131e33", carte_haute="#1a2842",
                   bordure="#26375a", texte="#e5ebf6", discret="#91a2bf", rail="#0f192c", document="#08101d",
                   accent="#5fb0ff", second="#f2c36b"),
    "moka": dict(nom="Moka", sombre=True, fond="#191512", carte="#231e1a", carte_haute="#2c2621",
                 bordure="#3b332c", texte="#f0e7dd", discret="#ab9c8c", rail="#1d1915", document="#120f0c",
                 accent="#e3a659", second="#7fb39a"),
    "contraste": dict(nom="Contraste élevé", sombre=False, fond="#ffffff", carte="#ffffff", carte_haute="#ffffff",
                      bordure="#000000", texte="#000000", discret="#2b2b2b", rail="#f0f0f0", document="#d0d0d0",
                      accent="#0030c0", second="#a00000"),
}
AMBIANCE_SOMBRE_AUTO = "graphite"  # thème pris quand le système passe en sombre (« suivre le système »)

POLICES = {
    "moderne": ("Segoe UI Variable Text", "Segoe UI", "SF Pro Text", ".AppleSystemUIFont", "Helvetica Neue",
                "Inter", "Noto Sans", "Ubuntu", "DejaVu Sans", "Arial"),
    "elegante": ("Garamond", "EB Garamond", "Adobe Garamond Pro", "Cormorant Garamond", "Georgia",
                 "Times New Roman", "DejaVu Serif"),
}
TAILLES = {"normale": 1.0, "grande": 1.15, "tres_grande": 1.3}
ARRONDIS = {"carres": 3, "doux": 12, "ronds": 20}

DEFAUT = {
    "ambiance": "papier",     # thème complet (voir AMBIANCES)
    "suivre_systeme": False,  # thème sombre quand Windows / macOS est en mode sombre
    "mode": "clair",          # (ancien réglage, repris une fois : clair, sombre, auto)
    "palette": "theme",       # couleur principale : « theme » = celle du thème, sinon une de PALETTES
    "accent_perso": None,     # couleur choisie à la main (remplace l'accent de la palette)
    "dossier_export": None,   # dernier dossier d’export choisi
    "police": "moderne",
    "taille": "normale",
    "arrondis": "doux",
    "ombres": True,
    "maj_auto": True,         # rechercher une mise à jour au démarrage
    "derniere_verification": 0,
    "onglet": "anonymiser",   # fonction affichée au démarrage (la dernière utilisée)
    "pdf_recents": [],        # lecteur PDF : derniers fichiers ouverts
    "pdf_positions": {},      # lecteur PDF : page et zoom de chaque fichier, rouvert au même endroit
    "pdf_vue": {},            # lecteur PDF : affichage (ajustement, double page, mode nuit…)
    "signatures": [],         # lecteur PDF : signatures enregistrées (images PNG dans le dossier des réglages)
}


def dossier_reglages():
    if os.environ.get("ANONYMISEUR_REGLAGES"):  # autotest : ne touche pas aux réglages de l'utilisateur
        return Path(os.environ["ANONYMISEUR_REGLAGES"])
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "Anonymiseur"


def charger():
    reglages = dict(DEFAUT)
    try:
        lus = json.loads((dossier_reglages() / "apparence.json").read_text(encoding="utf-8"))
        reglages.update({k: v for k, v in lus.items() if k in DEFAUT})
        if "ambiance" not in lus:  # réglages d'avant les thèmes complets
            reglages["ambiance"] = "graphite" if lus.get("mode") == "sombre" else "papier"
            reglages["suivre_systeme"] = lus.get("mode") == "auto"
            if lus.get("palette", "nuit") == "nuit":
                reglages["palette"] = "theme"
    except Exception:  # noqa: BLE001 — premier lancement ou fichier abîmé : réglages d'origine
        pass
    return reglages


def enregistrer(reglages):
    try:
        f = dossier_reglages() / "apparence.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(reglages, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def systeme_sombre():
    """Vrai si Windows ou macOS est réglé en mode sombre."""
    try:
        if WINDOWS:
            import winreg
            cle = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            return winreg.QueryValueEx(cle, "AppsUseLightTheme")[0] == 0
        if MAC:
            import subprocess
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True,
                               timeout=2)
            return "dark" in r.stdout.lower()
    except Exception:  # noqa: BLE001
        pass
    return False


# ------------------------------------------------------------------ couleurs

def rvb(couleur):
    couleur = couleur.lstrip("#")
    return tuple(int(couleur[i:i + 2], 16) for i in (0, 2, 4))


def hexa(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def melange(a, b, t):
    """Couleur entre a (t=0) et b (t=1)."""
    ca, cb = rvb(a), rvb(b)
    return hexa(ca[i] + (cb[i] - ca[i]) * t for i in range(3))


def luminance(c):
    def canal(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(v) for v in rvb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class Theme:
    """Toutes les couleurs, polices et tailles, calculées à partir des réglages."""

    def __init__(self, reglages, racine=None):
        self.reglages = reglages
        cle = reglages.get("ambiance") if reglages.get("ambiance") in AMBIANCES else "papier"
        if reglages.get("suivre_systeme") and not AMBIANCES[cle]["sombre"] and systeme_sombre():
            cle = AMBIANCE_SOMBRE_AUTO
        self.ambiance = cle
        a = AMBIANCES[cle]
        sombre = self.sombre = a["sombre"]
        self.contraste_eleve = cle == "contraste"
        self.fond, self.carte, self.carte_haute = a["fond"], a["carte"], a["carte_haute"]
        self.bordure, self.texte, self.discret = a["bordure"], a["texte"], a["discret"]
        self.rail, self.document = a["rail"], a["document"]
        accent, second = a["accent"], a["second"]
        if reglages.get("palette") in PALETTES:
            _, accent, second = PALETTES[reglages["palette"]]
        if reglages.get("accent_perso"):
            accent = reglages["accent_perso"]
        self.accent_bandeau = accent  # le bandeau garde la couleur d'origine (texte blanc dessus)
        if sombre:
            # accent très foncé (bleu nuit, ardoise) : en mode sombre, la couleur secondaire passe devant
            if luminance(accent) < 0.06 and luminance(second) > luminance(accent):
                accent, second = second, accent
        # accent peu lisible sur les cartes : éclairci (thème sombre) ou foncé (thème clair)
        vers = "#ffffff" if sombre else "#000000"
        for _ in range(12):
            if contraste(accent, self.carte) >= 3.2:
                break
            accent = melange(accent, vers, 0.12)
        for _ in range(12):
            if contraste(second, self.carte) >= 3.0:
                break
            second = melange(second, vers, 0.12)
        self.accent, self.second = accent, second
        self.accent_survol = melange(accent, "#000000" if not sombre else "#ffffff", 0.14)
        self.second_survol = melange(second, "#000000" if not sombre else "#ffffff", 0.14)
        self.sur_accent = "#ffffff" if contraste("#ffffff", accent) >= contraste("#111111", accent) else "#111111"
        self.sur_second = "#ffffff" if contraste("#ffffff", second) >= contraste("#111111", second) else "#111111"
        self.accent_doux = melange(accent, self.carte, 0.86)
        self.accent_doux_survol = melange(accent, self.carte, 0.76)
        self.neutre = melange(self.texte, self.carte, 0.92)       # boutons discrets
        self.neutre_survol = melange(self.texte, self.carte, 0.86)
        self.inactif_fond = melange(self.texte, self.carte, 0.94)
        self.inactif_texte = melange(self.texte, self.carte, 0.55)
        self.vert, self.ambre, self.rouge = ("#5cc28a", "#f0b153", "#ef7b6c") if sombre else \
            ("#2f7d4f", "#a65f12", "#b23a2a")
        self.vert_doux = melange(self.vert, self.carte, 0.88)
        self.ambre_doux = melange(self.ambre, self.carte, 0.88)
        self.rouge_doux = melange(self.rouge, self.carte, 0.88)
        self.info_doux = melange(self.texte, self.carte, 0.95)
        if sombre and luminance(self.accent_bandeau) > 0.25:  # accent clair : bandeau assombri
            self.accent_bandeau = melange(self.accent_bandeau, "#000000", 0.35)
        self.bandeau_haut = self.accent_bandeau
        self.bandeau_bas = melange(self.accent_bandeau, "#000000", 0.38) if sombre else \
            melange(self.accent_bandeau, second, 0.35)
        self.sur_bandeau = "#ffffff" if contraste("#ffffff", self.accent_bandeau) >= 3 else "#111111"
        self.rayon = ARRONDIS.get(reglages["arrondis"], 12)
        self.ombres = bool(reglages["ombres"]) and not self.contraste_eleve
        # séparateurs fins et champs de saisie
        self.trait = melange(self.bordure, self.carte, 0.35)
        self.champ = melange(self.carte_haute, self.texte, 0.035) if not sombre else melange(self.carte, "#000000", 0.25)
        self.champ_bord = self.bordure if not self.contraste_eleve else "#000000"
        self.selection = melange(self.accent, self.carte, 0.7)
        self.taille = TAILLES.get(reglages["taille"], 1.0)
        self.police = "TkDefaultFont"
        if racine is not None:
            from tkinter import font as tkfont
            installees = {f.lower(): f for f in tkfont.families(racine)}
            liste = POLICES.get(reglages["police"], POLICES["moderne"])
            self.police = next((installees[p.lower()] for p in liste if p.lower() in installees), "TkDefaultFont")
        self.elegante = reglages["police"] == "elegante"

    def f(self, taille, *style):
        """Police à la bonne taille (réglage « taille du texte » compris)."""
        bonus = 1 if self.elegante else 0  # le Garamond paraît plus petit à taille égale
        return (self.police, round((taille + bonus) * self.taille)) + style


# ------------------------------------------------------------------ dessin (Pillow)

_cache = {}
_gabarits = {}  # petits modèles de cartes, jamais vidés (quelques Ko chacun)
SUR = 3  # suréchantillonnage : contours bien lisses


def _rect_arrondi(taille, rayon, couleur, bord=None, epaisseur=1):
    from PIL import Image, ImageDraw
    l, h = taille
    img = Image.new("RGBA", (l * SUR, h * SUR), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = max(0, min(rayon * SUR, l * SUR // 2, h * SUR // 2))
    d.rounded_rectangle((0, 0, l * SUR - 1, h * SUR - 1), radius=r, fill=couleur,
                        outline=bord, width=epaisseur * SUR if bord else 0)
    return img.resize((l, h), Image.LANCZOS)


def _etirer(img, l, h, k):
    """Agrandit un gabarit en « 9 parts » : coins intacts, bandes centrales d'un pixel étirées."""
    from PIL import Image
    tl, th_ = img.size
    if l > tl:
        large = Image.new(img.mode, (l, th_))
        large.paste(img.crop((0, 0, k, th_)), (0, 0))
        large.paste(img.crop((k, 0, k + 1, th_)).resize((l - 2 * k, th_), Image.NEAREST), (k, 0))
        large.paste(img.crop((tl - k, 0, tl, th_)), (l - k, 0))
        img = large
    if h > th_:
        haut = Image.new(img.mode, (l, h))
        haut.paste(img.crop((0, 0, l, k)), (0, 0))
        haut.paste(img.crop((0, k, l, k + 1)).resize((l, h - 2 * k), Image.NEAREST), (0, k))
        haut.paste(img.crop((0, th_ - k, l, th_)), (0, h - k))
        img = haut
    return img


def image_carte(l, h, th, couleur=None, fond=None, ombre=True, bord=True, rayon=None):
    """Fond d'une carte : rectangle arrondi + ombre douce, posé sur la couleur du parent.

    Le flou de l'ombre coûte cher sur une grande image : on dessine une seule fois un petit
    gabarit par style, puis chaque taille s'obtient en étirant ses bandes centrales."""
    couleur = couleur or th.carte
    fond = fond or th.fond
    rayon = px(th.rayon if rayon is None else rayon)
    ombre = ombre and th.ombres
    cle = ("carte", l, h, couleur, fond, ombre, bord, rayon, th.sombre)
    if cle in _cache:
        return _cache[cle]
    m = marge_ombre(th) if ombre else 0
    k = m + rayon + (3 * px(7) + px(3) if ombre else 0) + 3
    if l > 2 * k + 1 or h > 2 * k + 1:
        gl, gh = min(l, 2 * k + 1), min(h, 2 * k + 1)
        cg = ("gabarit", gl, gh) + cle[3:]
        if cg not in _gabarits:
            _gabarits[cg] = _dessiner_carte(gl, gh, th, couleur, fond, ombre, bord, rayon, m)
        resultat = _etirer(_gabarits[cg], l, h, k)
    else:
        resultat = _dessiner_carte(l, h, th, couleur, fond, ombre, bord, rayon, m)
    if len(_cache) > 300:
        _cache.clear()
    _cache[cle] = resultat
    return resultat


def _dessiner_carte(l, h, th, couleur, fond, ombre, bord, rayon, m):
    from PIL import Image, ImageFilter
    img = Image.new("RGBA", (l, h), rvb(fond) + (255,))
    if ombre and l > 2 * m and h > 2 * m:
        flou = px(7)
        calque = Image.new("RGBA", (l, h), (0, 0, 0, 0))
        forme = _rect_arrondi((l - 2 * m, h - 2 * m), rayon, (0, 0, 0, 110 if th.sombre else 46))
        calque.alpha_composite(forme, (m, m + px(3)))
        calque = calque.filter(ImageFilter.GaussianBlur(flou))
        img.alpha_composite(calque)
    if l > 2 * m and h > 2 * m:
        bordure = rvb(th.bordure) + (255,) if bord else None
        img.alpha_composite(_rect_arrondi((l - 2 * m, h - 2 * m), rayon, rvb(couleur) + (255,), bordure), (m, m))
    return img.convert("RGB")


def marge_ombre(th):
    return px(10) if th.ombres else px(1)


def image_pilule(l, h, couleur, fond, rayon, bord=None):
    from PIL import Image
    cle = ("pilule", l, h, couleur, fond, rayon, bord)
    if cle not in _cache:
        img = Image.new("RGBA", (l, h), rvb(fond) + (255,))
        img.alpha_composite(_rect_arrondi((l, h), rayon, rvb(couleur) + (255,),
                                          rvb(bord) + (255,) if bord else None))
        _cache[cle] = img.convert("RGB")
    return _cache[cle]


def image_interrupteur(actif, th, fond):
    from PIL import Image, ImageDraw
    l, h = px(38), px(22)
    cle = ("inter", actif, th.accent, th.neutre_survol, fond, l, h)
    if cle in _cache:
        return _cache[cle]
    piste = th.accent if actif else melange(th.texte, th.carte, 0.75)
    img = Image.new("RGBA", (l, h), rvb(fond) + (255,))
    img.alpha_composite(_rect_arrondi((l, h), h // 2, rvb(piste) + (255,)))
    grand = Image.new("RGBA", (l * SUR, h * SUR), (0, 0, 0, 0))
    d = ImageDraw.Draw(grand)
    marge = 3 * SUR
    diam = h * SUR - 2 * marge
    x = l * SUR - marge - diam if actif else marge
    d.ellipse((x, marge, x + diam, marge + diam), fill=(255, 255, 255, 255))
    img.alpha_composite(grand.resize((l, h), Image.LANCZOS))
    _cache[cle] = img.convert("RGB")
    return _cache[cle]


def image_pastille(couleur, fond, taille, choisie, anneau):
    from PIL import Image, ImageDraw
    cle = ("pastille", couleur, fond, taille, choisie, anneau)
    if cle not in _cache:
        s = taille * SUR
        img = Image.new("RGBA", (s, s), rvb(fond) + (255,))
        d = ImageDraw.Draw(img)
        if choisie:
            d.ellipse((0, 0, s - 1, s - 1), fill=rvb(anneau) + (255,))
            d.ellipse((3 * SUR, 3 * SUR, s - 1 - 3 * SUR, s - 1 - 3 * SUR), fill=rvb(fond) + (255,))
        d.ellipse((5 * SUR, 5 * SUR, s - 1 - 5 * SUR, s - 1 - 5 * SUR), fill=rvb(couleur) + (255,))
        _cache[cle] = img.resize((taille, taille), Image.LANCZOS).convert("RGB")
    return _cache[cle]


def image_degrade(l, h, haut, bas):
    """Dégradé diagonal (bandeau)."""
    from PIL import Image
    cle = ("degrade", l, h, haut, bas)
    if cle not in _cache:
        a, b = rvb(haut), rvb(bas)
        petit = Image.new("RGB", (64, 16))
        for x in range(64):
            for y in range(16):
                t = min(1.0, (x / 63) * 0.75 + (y / 15) * 0.25)
                petit.putpixel((x, y), tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)))
        _cache[cle] = petit.resize((max(1, l), max(1, h)), Image.BILINEAR)
    return _cache[cle]


def image_apercu(cle, l, h, choisi, anneau, fond_parent, rayon=10):
    """Miniature d'un thème : colonne, carte avec lignes de texte, bouton et pastille de la couleur principale."""
    from PIL import Image, ImageDraw
    a = AMBIANCES[cle]
    cle_cache = ("apercu", cle, l, h, choisi, anneau, fond_parent, rayon)
    if cle_cache in _cache:
        return _cache[cle_cache]
    S = SUR
    L, H = l * S, h * S
    img = Image.new("RGBA", (L, H), rvb(fond_parent) + (255,))
    masque = Image.new("L", (L, H), 0)
    ImageDraw.Draw(masque).rounded_rectangle((0, 0, L - 1, H - 1), radius=rayon * S, fill=255)
    vue = Image.new("RGBA", (L, H), rvb(a["fond"]) + (255,))
    d = ImageDraw.Draw(vue)
    rail = round(L * 0.27)
    d.rectangle((0, 0, rail, H), fill=rvb(a["rail"]))
    for i in range(4):  # lignes de la colonne
        y = round(H * (0.2 + i * 0.15))
        d.rounded_rectangle((round(L * 0.05), y, round(L * (0.14 if i else 0.2)), y + 2 * S), radius=S,
                            fill=rvb(a["accent"] if i == 0 else melange(a["discret"], a["rail"], 0.35)))
    m = round(L * 0.05)
    x0, y0, x1, y1 = rail + m, m + S, L - m, H - m - S
    d.rounded_rectangle((x0 + S, y0 + 2 * S, x1 + S, y1 + 2 * S), radius=5 * S,
                        fill=rvb(melange(a["fond"], "#000000", 0.25 if a["sombre"] else 0.06)))
    d.rounded_rectangle((x0, y0, x1, y1), radius=5 * S, fill=rvb(a["carte"]), outline=rvb(a["bordure"]), width=S)
    lx = x0 + round((x1 - x0) * 0.1)
    for i, (largeur, couleur) in enumerate(((0.55, a["texte"]), (0.75, a["discret"]), (0.62, a["discret"]))):
        y = y0 + round((y1 - y0) * (0.18 + i * 0.17))
        d.rounded_rectangle((lx, y, lx + round((x1 - x0) * largeur * 0.8), y + 2 * S + (S if i == 0 else 0)),
                            radius=S, fill=rvb(couleur if i == 0 else melange(couleur, a["carte"], 0.35)))
    by = y0 + round((y1 - y0) * 0.68)
    bh = round((y1 - y0) * 0.18)
    d.rounded_rectangle((lx, by, lx + round((x1 - x0) * 0.36), by + bh), radius=bh // 2, fill=rvb(a["accent"]))
    r = bh // 2
    cx = x1 - round((x1 - x0) * 0.14)
    d.ellipse((cx - r, by, cx + r, by + bh), fill=rvb(a["second"]))
    img.paste(vue, (0, 0), masque)
    if choisi:
        ImageDraw.Draw(img).rounded_rectangle((S, S, L - 1 - S, H - 1 - S), radius=rayon * S,
                                              outline=rvb(anneau) + (255,), width=3 * S)
    else:
        ImageDraw.Draw(img).rounded_rectangle((0, 0, L - 1, H - 1), radius=rayon * S,
                                              outline=rvb(melange(a["bordure"], fond_parent, 0.2)) + (255,), width=S)
    resultat = img.resize((l, h), Image.LANCZOS).convert("RGB")
    _cache[cle_cache] = resultat
    return resultat


def image_curseur(l, h, couleur, fond):
    """Curseur de barre de défilement : pilule pleine dans une marge (barre fine et moderne)."""
    from PIL import Image
    cle = ("curseur", l, h, couleur, fond)
    if cle not in _cache:
        img = Image.new("RGBA", (l, h), rvb(fond) + (255,))
        m = max(2, min(l, h) // 4)
        img.alpha_composite(_rect_arrondi((l - 2 * m, h - 2 * m), (min(l, h) - 2 * m) // 2, rvb(couleur) + (255,)),
                            (m, m))
        _cache[cle] = img.convert("RGB")
    return _cache[cle]


_compteur_styles = [0]
_styles_images = []  # images des barres de défilement (gardées en vie tant que le style existe)


def appliquer_styles(racine, th):
    """Couleurs des éléments standards (barres de défilement, champs, cases, menus) assorties au thème."""
    from tkinter import ttk
    st = ttk.Style(racine)
    st.theme_use("clam")
    st.configure(".", background=th.fond, foreground=th.texte, font=th.f(10))
    st.configure("TFrame", background=th.fond)
    # barres de défilement fines, sans flèches, curseur arrondi qui fonce au survol
    e = px(12)
    repos = melange(th.texte, th.carte, 0.78)
    survol = melange(th.texte, th.carte, 0.6)
    appui = th.accent
    _styles_images.clear()
    for sens, (l, h) in (("Vertical", (e, px(40))), ("Horizontal", (px(40), e))):
        imgs = [photo(image_curseur(l, h, c, th.carte)) for c in (repos, survol, appui)]
        _styles_images.extend(imgs)
        # un élément ttk ne se redéfinit pas : un nouveau nom à chaque changement de thème
        _compteur_styles[0] += 1
        nom = f"{sens}.fin{_compteur_styles[0]}.curseur"
        st.element_create(nom, "image", imgs[0], ("pressed", imgs[2]), ("active", imgs[1]),
                          border=px(6), sticky="nswe")
        st.layout(f"{sens}.TScrollbar", [(f"{sens}.Scrollbar.trough", {
            "sticky": "ns" if sens == "Vertical" else "we",
            "children": [(nom, {"expand": "1", "sticky": "nswe"})]})])
        st.configure(f"{sens}.TScrollbar", troughcolor=th.carte, background=th.carte, bordercolor=th.carte,
                     lightcolor=th.carte, darkcolor=th.carte, width=e, arrowsize=e)
    st.configure("Accent.Horizontal.TProgressbar", background=th.accent, troughcolor=th.accent_doux,
                 bordercolor=th.fond, lightcolor=th.accent, darkcolor=th.accent, thickness=px(5))
    # éléments Tk classiques : valeurs par défaut (celles données à la création restent prioritaires)
    o = racine.option_add
    for classe in ("Entry", "Text", "Spinbox"):
        o(f"*{classe}.highlightThickness", 1)
        o(f"*{classe}.highlightBackground", th.champ_bord)
        o(f"*{classe}.highlightColor", th.accent)
        o(f"*{classe}.insertBackground", th.texte)
        o(f"*{classe}.selectBackground", th.selection)
        o(f"*{classe}.selectForeground", th.texte)
        o(f"*{classe}.disabledBackground", th.inactif_fond)
        o(f"*{classe}.readonlyBackground", th.carte_haute)
    for classe in ("Checkbutton", "Radiobutton"):
        o(f"*{classe}.selectColor", th.champ)
        o(f"*{classe}.activeBackground", th.carte)
        o(f"*{classe}.activeForeground", th.texte)
        o(f"*{classe}.highlightThickness", 0)
    o("*Listbox.background", th.carte_haute)
    o("*Listbox.foreground", th.texte)
    o("*Listbox.selectBackground", th.accent)
    o("*Listbox.selectForeground", th.sur_accent)
    o("*Listbox.highlightThickness", 0)
    o("*Menu.background", th.carte_haute)
    o("*Menu.foreground", th.texte)
    o("*Menu.activeBackground", th.accent_doux)
    o("*Menu.activeForeground", th.texte)
    o("*Menu.selectColor", th.accent)
    o("*Menu.disabledForeground", th.inactif_texte)
    o("*Menu.relief", "flat")
    o("*Menu.activeBorderWidth", 0)
    o("*Menu.borderWidth", 1)
    o("*Menu.font", th.f(10))
    o("*Scale.troughColor", th.neutre)
    o("*Scale.highlightThickness", 0)


def photo(image):
    from PIL import ImageTk
    return ImageTk.PhotoImage(image)


# ------------------------------------------------------------------ éléments d'interface

def couleur_de(widget):
    try:
        return widget.cget("bg")
    except tk.TclError:
        return "#ffffff"


class Carte(tk.Frame):
    """Carte arrondie avec ombre portée. Le contenu se place dans .interieur."""

    def __init__(self, parent, th, couleur=None, ombre=True, bord=True, marge=12, rayon=None):
        fond = couleur_de(parent)
        super().__init__(parent, bg=fond, bd=0, highlightthickness=0)
        self.th, self.couleur, self.fond = th, couleur or th.carte, fond
        self.ombre, self.bord, self.rayon = ombre and th.ombres, bord, rayon
        self._fond = tk.Label(self, bd=0, bg=fond)
        self._fond.place(x=0, y=0, relwidth=1, relheight=1)
        m = marge_ombre(th) if self.ombre else px(1)
        inset = px(max(2, (th.rayon if rayon is None else rayon) // 3)) + px(marge)
        self.interieur = tk.Frame(self, bg=self.couleur, bd=0, highlightthickness=0)
        self.interieur.pack(fill="both", expand=True, padx=m + inset, pady=(m + inset, m + inset + px(2)))
        self._prevu = None
        self._taille = None
        self.bind("<Configure>", self._planifier)

    def _planifier(self, evenement=None):
        if self._prevu is None:
            self._prevu = self.after(15, self._dessiner)

    def _dessiner(self):
        self._prevu = None
        l, h = self.winfo_width(), self.winfo_height()
        if l < 4 or h < 4 or (l, h) == self._taille:
            return
        self._taille = (l, h)
        self._img = photo(image_carte(l, h, self.th, self.couleur, self.fond, self.ombre, self.bord, self.rayon))
        self._fond.configure(image=self._img)


class Bouton(tk.Label):
    """Bouton arrondi. Variantes : plein (accent), second, doux (teinté), neutre, fantome, danger."""

    def __init__(self, parent, th, texte, commande=None, variante="plein", petit=False, largeur=None,
                 icone=None):
        self.th, self.commande, self.variante_nom = th, commande, variante
        self.fond = couleur_de(parent)
        self.actif = True
        self.survol = False
        self.texte = (icone + "  " if icone else "") + texte
        self.petit = petit
        self.largeur_min = largeur
        super().__init__(parent, bd=0, bg=self.fond, cursor="hand2", compound="center", text=self.texte,
                         font=th.f(10 if petit else 11, "bold"), padx=0, pady=0)
        self.bind("<Enter>", lambda e=None: self._etat(survol=True))
        self.bind("<Leave>", lambda e=None: self._etat(survol=False))
        self.bind("<Button-1>", self._clic)
        self._dessiner()

    def couleurs(self):
        th, v = self.th, self.variante_nom
        if not self.actif:
            return th.inactif_fond, th.inactif_texte
        table = {
            "plein": (th.accent_survol if self.survol else th.accent, th.sur_accent),
            "second": (th.second_survol if self.survol else th.second, th.sur_second),
            "doux": (th.accent_doux_survol if self.survol else th.accent_doux, th.accent),
            "neutre": (th.neutre_survol if self.survol else th.neutre, th.texte),
            "fantome": (th.neutre if self.survol else self.fond, th.texte),
            "danger": (melange(th.rouge, "#000000", 0.12) if self.survol else th.rouge, "#ffffff"),
        }
        return table.get(v, table["plein"])

    def _dessiner(self):
        from tkinter import font as tkfont
        police = tkfont.Font(font=self.cget("font"))
        h = px(30 if self.petit else 36) + round((self.th.taille - 1) * px(14))
        l = police.measure(self.texte) + px(30 if self.petit else 38)
        if self.largeur_min:
            l = max(l, px(self.largeur_min))
        fond, texte = self.couleurs()
        rayon = min(px(self.th.rayon), h // 2) if self.th.rayon > 3 else px(3)
        self._img = photo(image_pilule(l, h, fond, self.fond, rayon))
        self.configure(image=self._img, fg=texte, width=l, height=h,
                       cursor="hand2" if self.actif else "arrow")

    def _etat(self, survol):
        self.survol = survol
        self._dessiner()

    def _clic(self, evenement=None):
        if self.actif and self.commande:
            self.commande()

    def activer(self, actif=True):
        self.actif = actif
        self._dessiner()

    def variante(self, variante):
        self.variante_nom = variante
        self._dessiner()


class Interrupteur(tk.Frame):
    """Interrupteur moderne avec son libellé ; relié à une BooleanVar."""

    def __init__(self, parent, th, texte, variable, commande=None, aide=None):
        fond = couleur_de(parent)
        super().__init__(parent, bg=fond, cursor="hand2")
        self.th, self.variable, self.commande, self.fond = th, variable, commande, fond
        self.bouton = tk.Label(self, bd=0, bg=fond)
        self.bouton.pack(side="right", padx=(px(10), 0))
        textes = tk.Frame(self, bg=fond)
        textes.pack(side="left", fill="x", expand=True)
        self.libelle = tk.Label(textes, text=texte, bg=fond, fg=th.texte, font=th.f(10), anchor="w",
                                justify="left")
        self.libelle.pack(fill="x")
        widgets = [self, self.bouton, textes, self.libelle]
        if aide:
            a = tk.Label(textes, text=aide, bg=fond, fg=th.discret, font=th.f(9), anchor="w", justify="left")
            a.pack(fill="x")
            widgets.append(a)
        for w in widgets:
            w.bind("<Button-1>", self._basculer)
        self._trace = variable.trace_add("write", lambda *a: self._dessiner())
        self.bind("<Destroy>", self._fin, add="+")
        self._dessiner()

    def _fin(self, evenement):
        if evenement.widget is self:
            try:
                self.variable.trace_remove("write", self._trace)
            except (tk.TclError, ValueError):
                pass

    def _dessiner(self):
        try:
            self._img = photo(image_interrupteur(bool(self.variable.get()), self.th, self.fond))
            self.bouton.configure(image=self._img)
        except tk.TclError:
            pass

    def _basculer(self, evenement=None):
        self.variable.set(not self.variable.get())
        if self.commande:
            self.commande()


class Selecteur(tk.Frame):
    """Choix exclusif en « pilules » (ex. Clair / Sombre / Automatique)."""

    def __init__(self, parent, th, choix, valeur, commande, petit=True, vertical=False, largeur=None):
        fond = couleur_de(parent)
        super().__init__(parent, bg=fond)
        self.boutons = {}
        self.inactive = "fantome" if vertical else "neutre"
        for cle, libelle in choix:
            b = Bouton(self, th, libelle, lambda c=cle: commande(c),
                       variante="plein" if cle == valeur else self.inactive, petit=petit, largeur=largeur)
            if vertical:
                b.pack(fill="x", pady=(0, px(6)))
            else:
                b.pack(side="left", padx=(0, px(6)))
            self.boutons[cle] = b

    def choisir(self, valeur):
        for cle, b in self.boutons.items():
            b.variante("plein" if cle == valeur else self.inactive)


class MenuJoli(tk.Toplevel):
    """Menu déroulant soigné : lignes avec icône, titre et précision en gris (ex. dossier d'un fichier récent),
    survol coloré. Se ferme au clic à côté, sur Échap ou après un choix."""

    def __init__(self, parent, th, largeur=300):
        super().__init__(parent)
        self.th, self.largeur = th, largeur
        self.withdraw()
        self.overrideredirect(True)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.configure(bg=th.bordure)
        self.cadre = tk.Frame(self, bg=th.carte_haute, padx=px(5), pady=px(5))
        self.cadre.pack(fill="both", expand=True, padx=1, pady=1)
        self.lignes = []
        self.bind("<Escape>", lambda e=None: self.fermer())
        self.bind("<ButtonPress>", self._clic, add="+")

    def titre(self, texte):
        tk.Label(self.cadre, text=texte.upper(), bg=self.th.carte_haute, fg=self.th.discret,
                 font=self.th.f(8, "bold"), anchor="w").pack(fill="x", padx=px(8), pady=(px(4), px(2)))

    def separateur(self):
        tk.Frame(self.cadre, bg=melange(self.th.carte_haute, self.th.bordure, 0.8), height=1).pack(
            fill="x", padx=px(6), pady=px(4))

    def element(self, texte, commande=None, icone=None, detail=None, actif=True, discret=False):
        import icones
        th = self.th
        fond = th.carte_haute
        ligne = tk.Frame(self.cadre, bg=fond, cursor="hand2" if actif else "arrow")
        ligne.pack(fill="x")
        couleur = th.accent if actif and not discret else th.discret
        image = icones.icone(icone, couleur, px(18)) if icone else None
        ic = tk.Label(ligne, image=image, bg=fond, width=px(26)) if image else tk.Label(ligne, bg=fond, width=1)
        ic.pack(side="left", padx=(px(4), px(6)), pady=px(5))
        textes = tk.Frame(ligne, bg=fond)
        textes.pack(side="left", fill="x", expand=True, pady=px(3))
        parties = [ligne, ic, textes]
        t = tk.Label(textes, text=texte, bg=fond, fg=th.texte if actif and not discret else th.discret,
                     font=th.f(10), anchor="w", justify="left")
        t.pack(fill="x")
        parties.append(t)
        if detail:
            d = tk.Label(textes, text=detail, bg=fond, fg=th.discret, font=th.f(8), anchor="w", justify="left")
            d.pack(fill="x")
            parties.append(d)
        survol = th.accent_doux

        def peindre(couleur):
            for w in parties:
                w.configure(bg=couleur)

        if actif:
            for w in parties:
                w.bind("<Enter>", lambda e=None: peindre(survol))
                w.bind("<Leave>", lambda e=None: peindre(fond))
                w.bind("<ButtonRelease-1>", lambda e=None, c=commande: self.choisir(c))
        self.lignes.append(ligne)
        return ligne

    def choisir(self, commande):
        self.fermer()
        if commande is not None:
            commande()

    def _clic(self, e):
        """Avec la capture de la souris, tous les clics arrivent ici : un clic hors du menu le ferme."""
        x, y = e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()
        if not (0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()):
            self.fermer()

    def montrer(self, x, y):
        self.update_idletasks()
        l = max(px(self.largeur), self.winfo_reqwidth())
        h = self.winfo_reqheight()
        x = max(0, min(x, self.winfo_screenwidth() - l - px(4)))
        if y + h > self.winfo_screenheight() - px(40):
            y = max(0, y - h)
        self.geometry(f"{l}x{h}+{x}+{y}")
        self.deiconify()
        self.lift()
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def montrer_sous(self, widget):
        self.montrer(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height() + px(2))

    def montrer_a_cote(self, widget):
        self.montrer(widget.winfo_rootx() + widget.winfo_width() + px(4), widget.winfo_rooty())

    def fermer(self):
        try:
            self.grab_release()
            self.destroy()
        except tk.TclError:
            pass
