"""Lecteur et éditeur de PDF : fonctions sans fenêtre (testables), utilisées par lecteur_pdf.py.

Modifier un texte en gardant la police d'origine :
  - page numérique : le texte est remplacé avec la police INTÉGRÉE au PDF (rendu identique) ; si elle ne
    contient pas tous les caractères nécessaires (polices « sous-ensemble »), la police du système de même
    nom (Calibri, Arial, Times…) est utilisée, sinon une police standard de même style (serif, sans, mono,
    gras, italique) ;
  - page scannée : l'OCR lit la ligne, l'ancien texte est effacé avec la couleur du fond, et le nouveau est
    dessiné dans la police de l'ordinateur qui ressemble le plus à l'original (formes des lettres comparées),
    à la même taille et avec la même couleur d'encre.
"""
import os
import re
import threading
from pathlib import Path

import pymupdf

from ecriture_scan import (BanqueGlyphes, fusionner_lignes, ajuster_taille, couleurs_fond_encre, effacer,
                           police_ressemblante, qualite_jpeg, reecrire_ligne_redressee)

# ------------------------------------------------------------------ polices du système

DOSSIERS_POLICES = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                    Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
                    Path("/System/Library/Fonts"), Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"),
                    Path.home() / "Library/Fonts", Path("/usr/share/fonts"), Path("/usr/local/share/fonts")]

# Familles courantes -> équivalents libres (mêmes dimensions) quand la police d'origine est absente
EQUIVALENTS = {"arial": ["arial", "liberationsans", "helvetica", "arimo"],
               "helvetica": ["helvetica", "arial", "liberationsans", "arimo"],
               "timesnewroman": ["timesnewroman", "times", "liberationserif", "tinos"],
               "times": ["times", "timesnewroman", "liberationserif", "tinos"],
               "couriernew": ["couriernew", "courier", "liberationmono", "cousine"],
               "courier": ["courier", "couriernew", "liberationmono", "cousine"],
               "calibri": ["calibri", "carlito"], "cambria": ["cambria", "caladea"],
               "garamond": ["garamond", "ebgaramond", "liberationserif"],
               "verdana": ["verdana", "dejavusans"], "tahoma": ["tahoma", "dejavusans"],
               "georgia": ["georgia", "gelasio", "liberationserif"]}
_INDEX = None


def _cle(nom):
    return re.sub(r"[^a-z]", "", nom.lower())


def index_polices():
    """{nom simplifié du fichier: chemin} pour toutes les polices TrueType / OpenType de l'ordinateur."""
    global _INDEX
    if _INDEX is None:
        _INDEX = {}
        for dossier in DOSSIERS_POLICES:
            if not dossier.is_dir():
                continue
            for f in dossier.rglob("*"):
                if f.suffix.lower() in (".ttf", ".otf"):
                    _INDEX.setdefault(_cle(f.stem), f)
    return _INDEX


def style_police(nom, flags=0):
    """(famille simplifiée, gras, italique) d'après le nom PostScript (« ABCDEF+Calibri-BoldItalic »)."""
    nom = nom.split("+", 1)[-1]
    bas = nom.lower()
    gras = bool(flags & 16) or any(m in bas for m in ("bold", "black", "heavy", "semibold", "demi", "gras"))
    italique = bool(flags & 2) or any(m in bas for m in ("italic", "oblique", "ital"))
    famille = _cle(re.split(r"[-,]", nom)[0])
    famille = re.sub(r"(bold|italic|oblique|regular|roman|mt|ps|std|pro)+$", "", famille) or famille
    return famille, gras, italique


def police_systeme(famille, gras=False, italique=False):
    """Fichier de police de l'ordinateur pour cette famille et ce style (ou None)."""
    index = index_polices()
    suffixes = (["bolditalic", "boldoblique", "bi", "z"] if gras and italique else
                ["bold", "bd", "b"] if gras else ["italic", "oblique", "i"] if italique else
                ["regular", "", "r", "book", "roman"])
    for nom in EQUIVALENTS.get(famille, [famille]):
        for s in suffixes:
            if nom + s in index:
                return index[nom + s]
    return None


# polices proposées dans la barre de mise en forme d'un bloc de texte : (libellé, famille)
FAMILLES = [("Arial", "arial"), ("Helvetica", "helvetica"), ("Helvetica Neue", "helveticaneue"),
            ("Calibri", "calibri"), ("Verdana", "verdana"), ("Tahoma", "tahoma"), ("Avenir", "avenir"),
            ("Gill Sans", "gillsans"), ("Futura", "futura"), ("Times New Roman", "timesnewroman"),
            ("Times", "times"), ("Cambria", "cambria"), ("Georgia", "georgia"), ("Garamond", "garamond"),
            ("Palatino", "palatino"), ("Baskerville", "baskerville"), ("Courier New", "couriernew"),
            ("Courier", "courier")]
_DISPONIBLES = None


def familles_disponibles():
    """[(libellé, famille)] des polices de FAMILLES présentes sur l'ordinateur (ou toujours écrivables : Helvetica,
    Times, Courier sont intégrées par Liasse)."""
    global _DISPONIBLES
    if _DISPONIBLES is None:
        _DISPONIBLES = [(libelle, cle) for libelle, cle in FAMILLES
                        if cle in ("helvetica", "times", "courier") or police_systeme(cle) is not None
                        or police_de_collection(cle) is not None]
    return _DISPONIBLES


def police_choisie(famille, gras=False, italique=False):
    """(nom dans la page, données, explication) pour écrire dans la famille choisie à la main."""
    fichier = police_systeme(famille, gras, italique)
    if fichier is not None:
        tampon, _police = police_du_fichier(fichier)
        return f"S{_cle(fichier.stem)[:20]}", tampon, f"police « {fichier.stem} » choisie"
    face = police_de_collection(famille, gras, italique)
    if face is not None:
        return face[0], face[1], f"police « {face[2]} » choisie"
    standard = police_standard(famille, 0, gras, italique)
    return f"U{standard}", pymupdf.Font(standard).buffer, "police standard la plus proche de celle choisie"


_FICHIERS = {}


def police_du_fichier(fichier):
    """(octets, pymupdf.Font) d'un fichier de police, lus une seule fois."""
    if fichier not in _FICHIERS:
        tampon = Path(fichier).read_bytes()
        _FICHIERS[fichier] = (tampon, pymupdf.Font(fontbuffer=tampon))
    return _FICHIERS[fichier]


def prechauffer_polices():
    """Liste des polices de l'ordinateur faite en arrière-plan au lancement (sur Mac, des centaines de fichiers) :
    la première modification de texte n'attend plus."""
    def travail():
        try:
            index_polices()
            police_de_collection("helvetica")
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=travail, daemon=True).start()


_COLLECTIONS = None
_FACES = {}


def police_de_collection(famille, gras=False, italique=False):
    """(nom, données TrueType, nom du fichier) d'une police rangée dans une collection .ttc (Helvetica, Times, Avenir… du Mac,
    Cambria de Windows), face du bon style extraite ; ou None."""
    global _COLLECTIONS
    if _COLLECTIONS is None:
        _COLLECTIONS = {}
        for dossier in DOSSIERS_POLICES:
            if dossier.is_dir():
                for f in dossier.rglob("*"):
                    if f.suffix.lower() == ".ttc":
                        _COLLECTIONS.setdefault(_cle(f.stem), f)
    for nom in EQUIVALENTS.get(famille, [famille]):
        fichier = _COLLECTIONS.get(nom)
        if fichier is None:
            continue
        cle = (fichier, gras, italique)
        if cle not in _FACES:
            _FACES[cle] = _face(fichier, gras, italique)
        if _FACES[cle] is not None:
            return _FACES[cle]
    return None


def _face(fichier, gras, italique):
    import io
    try:
        from fontTools.ttLib import TTCollection
        voulu = ("bold italic" if gras and italique else "bold" if gras else "italic" if italique else "regular")
        collection = TTCollection(str(fichier), lazy=True)
        choisie = None
        for face in collection.fonts:
            style = (face["name"].getDebugName(2) or "").lower().replace("oblique", "italic")
            if style == voulu or (voulu == "regular" and style in ("roman", "book", "normal")):
                choisie = face
                break
        choisie = choisie or collection.fonts[0]
        if "glyf" not in choisie and "CFF " not in choisie:
            return None
        sortie = io.BytesIO()
        choisie.save(sortie)
        donnees = sortie.getvalue()
        pymupdf.Font(fontbuffer=donnees)  # lisible ?
        return f"C{_cle(fichier.stem)[:12]}{'b' if gras else ''}{'i' if italique else ''}", donnees, fichier.stem
    except Exception:  # noqa: BLE001 — collection illisible : police suivante
        return None


def police_standard(famille, flags=0, gras=False, italique=False):
    """Police standard PDF de même style (toujours disponible)."""
    serif = bool(flags & 4) or any(m in famille for m in ("times", "serif", "garamond", "georgia", "cambria",
                                                          "roman", "book", "minion", "palatino"))
    mono = bool(flags & 8) or any(m in famille for m in ("courier", "mono", "consol"))
    base = "co" if mono else "ti" if serif else "he"
    return base + ("bi" if gras and italique else "bo" if gras else "it" if italique else "ro" if serif else
                   "lv" if base == "he" else "ur")


# ------------------------------------------------------------------ document


def ordre_de_lecture(mots):
    """Mots PyMuPDF (x0, y0, x1, y1, mot, bloc, ligne, n°) rangés comme à l'œil : par ligne visuelle (mots qui se
    chevauchent en hauteur, même si leur ligne de base diffère un peu), puis de gauche à droite. Clé de ligne
    (n° de ligne visuelle, n° de morceau) : un grand blanc (colonnes, formulaires) commence un nouveau morceau,
    pour que surligner ou copier ne déborde pas d'une colonne à l'autre."""
    lignes = []  # [haut, bas, mots]
    for m in sorted(mots, key=lambda m: ((m[1] + m[3]) / 2, m[0])):
        h = max(0.1, m[3] - m[1])
        milieu = (m[1] + m[3]) / 2
        for ligne in reversed(lignes[-6:]):
            commun = min(ligne[1], m[3]) - max(ligne[0], m[1])
            if commun >= 0.5 * min(h, ligne[1] - ligne[0]) and ligne[0] <= milieu <= ligne[1]:
                ligne[2].append(m)
                break
        else:
            lignes.append([m[1], m[3], [m]])
    lignes.sort(key=lambda l: (l[0] + l[1]) / 2)
    resultat = []
    for k, (haut, bas, contenu) in enumerate(lignes):
        contenu.sort(key=lambda m: m[0])
        morceau, precedent = 0, None
        for m in contenu:
            if precedent is not None and m[0] - precedent[2] > 2.5 * max(m[3] - m[1], precedent[3] - precedent[1]):
                morceau += 1
            resultat.append((m[0], m[1], m[2], m[3], m[4], (k, morceau)))
            precedent = m
    return resultat

class Ligne:
    """Un morceau de texte modifiable : un « span » d'une page numérique (même police) ou une ligne OCR."""

    def __init__(self, page, rect, texte, police="", taille=11.0, couleur=(0, 0, 0), flags=0, origine=None,
                 scan=False, mots=None):
        self.page, self.rect, self.texte = page, pymupdf.Rect(rect), texte
        self.police, self.taille, self.couleur, self.flags = police, taille, couleur, flags
        self.origine = origine or (self.rect.x0, self.rect.y1 - self.rect.height * 0.2)
        self.scan, self.mots = scan, mots or []


PUCES = "•·▪◦‣-–—*●○■□►"


class Bloc:
    """Bloc de texte (paragraphe, élément de liste) : des lignes qui se suivent, chacune faite d'un ou plusieurs
    morceaux (Ligne). Se modifie d'un coup et se déplace."""

    def __init__(self, page, lignes):
        self.page, self.lignes = page, lignes  # [[Ligne, …] par ligne à l'écran]
        self.rect = pymupdf.Rect(lignes[0][0].rect)
        for ligne in lignes:
            for morceau in ligne:
                self.rect |= morceau.rect
        self.scan = lignes[0][0].scan

    @staticmethod
    def texte_ligne(ligne):
        if len(ligne) == 1:
            return ligne[0].texte
        texte = ""
        for avant, morceau in zip([None] + ligne[:-1], ligne):
            if avant is not None and not texte.endswith(" ") and not morceau.texte.startswith(" ") and \
                    morceau.rect.x0 - avant.rect.x1 > morceau.rect.height * 0.15:
                texte += " "
            texte += morceau.texte
        return texte

    @property
    def texte(self):
        return "\n".join(self.texte_ligne(l) for l in self.lignes)

    def rect_ligne(self, i):
        r = pymupdf.Rect(self.lignes[i][0].rect)
        for morceau in self.lignes[i][1:]:
            r |= morceau.rect
        return r


def lignes_ecran(morceaux):
    """Morceaux de texte regroupés par ligne à l'écran (même hauteur, côte à côte), de haut en bas."""
    lignes = []
    for m in sorted(morceaux, key=lambda m: (m.rect.y0 + m.rect.y1) / 2):
        for ligne in lignes:
            r = ligne[-1].rect
            commun = min(r.y1, m.rect.y1) - max(r.y0, m.rect.y0)
            if commun > 0.5 * min(r.height, m.rect.height) and \
                    m.rect.x0 - max(x.rect.x1 for x in ligne) < 3 * max(r.height, m.rect.height):
                ligne.append(m)
                break
        else:
            lignes.append([m])
    for ligne in lignes:
        ligne.sort(key=lambda m: m.rect.x0)
    return sorted(lignes, key=lambda l: (min(m.rect.y0 for m in l), l[0].rect.x0))


def blocs_de(page, morceaux):
    """Paragraphes : lignes qui se suivent de près dans la même colonne ; une puce ou une numérotation commence
    un nouveau bloc (chaque élément d'une liste se déplace seul)."""
    blocs = []
    for ligne in lignes_ecran(morceaux):
        r = pymupdf.Rect(ligne[0].rect)
        for m in ligne[1:]:
            r |= m.rect
        texte = Bloc.texte_ligne(ligne).lstrip()
        puce = bool(texte) and (texte[0] in PUCES or re.match(r"^(\d{1,2}|[a-z])[.)]\s", texte) is not None)
        if ligne[0].mots:  # scan : petite tache isolée en tête de ligne (puce lue « + », « . », « e »…)
            x0, y0, x1, y1, mot = ligne[0].mots[0][:5]
            puce = puce or (len(mot) <= 2 and max(x1 - x0, y1 - y0) < 0.45 * r.height
                            and len(ligne[0].mots) > 1)
        cible = None
        for bloc in reversed(blocs[-4:]):
            b = bloc.rect_ligne(len(bloc.lignes) - 1)
            ecart = r.y0 - b.y1
            if (not puce and -0.3 * b.height < ecart < 0.75 * max(b.height, r.height)
                    and min(r.x1, bloc.rect.x1) - max(r.x0, bloc.rect.x0) > 0
                    and 0.6 < r.height / max(1e-3, b.height) < 1.6):
                cible = bloc
                break
        if cible is None:
            blocs.append(Bloc(page, [ligne]))
        else:
            cible.lignes.append(ligne)
            cible.rect |= r
    return blocs


class MotDePasseRequis(ValueError):
    """Le PDF est protégé : il faut son mot de passe pour l'ouvrir."""


class DocumentPDF:
    def __init__(self, chemin, mot_de_passe=None):
        self.chemin = Path(chemin)
        self.doc = pymupdf.open(str(self.chemin))
        self.mot_de_passe = None
        if self.doc.needs_pass:
            if not mot_de_passe or not self.doc.authenticate(mot_de_passe):
                self.doc.close()
                raise MotDePasseRequis("PDF protégé par un mot de passe" if not mot_de_passe else
                                       "mot de passe incorrect")
            self.mot_de_passe = mot_de_passe
        self._annuler, self._retablir, self._profondeur = [], [], 0  # états précédents (octets du PDF)
        self._mots = {}
        self.modifie = False
        self.ocr = {}  # n° de page -> [Ligne] lues par OCR (pages scannées)
        self._scans, self._lignes = {}, {}  # mémoires (la souris interroge souvent la même page)
        self._banques = {}  # n° de page -> lettres découpées dans le scan (pour les recopier)

    def oublier(self, n=None):
        """Les mémoires de la page n (ou de tout le document) ne sont plus valables."""
        if n is None:
            self._scans.clear(); self._lignes.clear(); self.ocr.clear(); self._banques.clear()  # noqa: E702
            self._mots.clear()
        else:
            self._scans.pop(n, None); self._lignes.pop(n, None); self.ocr.pop(n, None)  # noqa: E702
            self._banques.pop(n, None); self._mots.pop(n, None)  # noqa: E702

    # ---------------------------------------------------------------- annuler / rétablir

    LIMITE_ANNULER = 300 * 1024 * 1024  # octets gardés au plus pour annuler

    def instantane(self):
        """Garde l'état actuel du PDF (avant une modification) pour pouvoir l'annuler."""
        self._annuler.append((self.doc.tobytes(garbage=0), self.modifie))
        self._retablir.clear()
        while len(self._annuler) > 1 and (len(self._annuler) > 40 or
                                          sum(len(e[0]) for e in self._annuler) > self.LIMITE_ANNULER):
            self._annuler.pop(0)

    def _restaurer(self, octets):
        self.doc.close()
        self.doc = pymupdf.open("pdf", octets)
        if self.doc.needs_pass and self.mot_de_passe:
            self.doc.authenticate(self.mot_de_passe)
        self.oublier()

    def peut_annuler(self):
        return bool(self._annuler)

    def peut_retablir(self):
        return bool(self._retablir)

    def annuler(self):
        if not self._annuler:
            return False
        octets, modifie = self._annuler.pop()
        self._retablir.append((self.doc.tobytes(garbage=0), self.modifie))
        self._restaurer(octets)
        self.modifie = modifie
        return True

    def retablir(self):
        if not self._retablir:
            return False
        octets, modifie = self._retablir.pop()
        self._annuler.append((self.doc.tobytes(garbage=0), self.modifie))
        self._restaurer(octets)
        self.modifie = True
        return True

    def __len__(self):
        return len(self.doc)

    @property
    def titre(self):
        """Nom montré et proposé à l'enregistrement et à l'export : celui choisi dans Liasse, sinon le nom du
        fichier (d'origine pour un document converti)."""
        nom = getattr(self, "nom", None)
        if nom:
            return nom
        origine = getattr(self, "converti_depuis", None)
        return Path(origine or self.chemin).stem

    def renommer_fichier(self, nouveau):
        """Renomme le fichier ouvert sur le disque ; le document reste ouvert, modifications et annulations
        comprises. FileExistsError si un autre fichier porte déjà ce nom."""
        nouveau = Path(nouveau)
        if nouveau.exists() and not os.path.samefile(nouveau, self.chemin):
            raise FileExistsError(f"« {nouveau.name} » existe déjà dans ce dossier")
        if str(nouveau) == str(self.chemin):
            return self.chemin
        octets = self.doc.tobytes(garbage=0)  # le fichier est libéré (Windows refuse de renommer un fichier ouvert)
        self.doc.close()
        try:
            os.replace(self.chemin, nouveau)
            self.chemin = nouveau
        finally:
            self.doc = pymupdf.open("pdf", octets)
            if self.doc.needs_pass and self.mot_de_passe:
                self.doc.authenticate(self.mot_de_passe)
            self.oublier()
        return nouveau

    @staticmethod
    def _texte_marque(page, annotation):
        """Mots couverts par un surlignage (soulignement, barré) : ceux dont le centre est dans un de ses quads."""
        v = annotation.vertices or []
        zones = [pymupdf.Quad(v[k:k + 4]).rect for k in range(0, len(v) - 3, 4)] or [annotation.rect]
        mots = []
        for m in page.get_text("words", sort=True):
            cx, cy = (m[0] + m[2]) / 2, (m[1] + m[3]) / 2
            if any(z.x0 - 1 <= cx <= z.x1 + 1 and z.y0 - 1 <= cy <= z.y1 + 1 for z in zones):
                mots.append(m[4])
        return " ".join(mots)

    def commentaires(self):
        """Tous les commentaires du document, dans l'ordre des pages : [{page, xref, type, rect, contenu, auteur,
        date, texte}] ; « texte » = le texte marqué (surlignage, soulignement, barré)."""
        liste = []
        for page in self.doc:
            for a in page.annots() or []:
                genre = a.type[1]
                if genre in ("Link", "Widget", "Popup"):
                    continue
                info = a.info or {}
                texte = ""
                if genre in ("Highlight", "Underline", "StrikeOut", "Squiggly"):
                    texte = self._texte_marque(page, a)
                liste.append({"page": page.number, "xref": a.xref, "type": genre, "rect": pymupdf.Rect(a.rect),
                              "contenu": info.get("content", "") or "", "auteur": info.get("title", "") or "",
                              "date": date_pdf(info.get("modDate") or info.get("creationDate") or ""),
                              "sujet": info.get("subject", "") or "", "texte": texte})
        return liste

    def fermer(self):
        self.doc.close()

    # ---------------------------------------------------------------- lecture

    def est_scannee(self, n):
        if n not in self._scans:
            import anonymiser as A
            page = self.doc[n]
            try:
                self._scans[n] = bool(A.page_scannee(page) and len(page.get_text("words")) < 5)
            except Exception:  # noqa: BLE001
                self._scans[n] = False
        return self._scans[n]

    def lignes(self, n):
        """Morceaux de texte modifiables de la page (OCR fait à la demande pour une page scannée)."""
        if self.est_scannee(n):
            return self.lignes_ocr(n)
        if n in self._lignes:
            return self._lignes[n]
        resultat = []
        for bloc in self.doc[n].get_text("dict")["blocks"]:
            for ligne in bloc.get("lines", []):
                for s in ligne["spans"]:
                    if not s["text"].strip():
                        continue
                    c = s["color"]
                    couleur = ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255
                    # certaines polices (Calibri, Arial de Windows) relisent l'espace comme insécable
                    resultat.append(Ligne(n, s["bbox"], s["text"].replace("\xa0", " "), s["font"], s["size"],
                                          couleur, s["flags"], s["origin"]))
        self._lignes[n] = resultat
        return resultat

    def image_ocr(self, n):
        """(image en gris, x0, y0, échelle vers la page) à lire par OCR. Page faite d'une seule image (scan) :
        l'image d'origine, agrandie en douceur (Lanczos et léger lissage des marches d'escalier) jusqu'à 300 points
        par pouce ; un fax ou un scan en basse résolution est ainsi bien mieux lu qu'avec un rendu de la page.
        Sinon : rendu de la page (None si l'image ne convient pas)."""
        from PIL import Image, ImageFilter
        page = self.doc[n]
        if page.rotation:
            return None
        infos = [i for i in page.get_image_info(xrefs=True) if i.get("xref")]
        if not infos:
            return None
        info = max(infos, key=lambda i: pymupdf.Rect(i["bbox"]).get_area())
        cadre = pymupdf.Rect(info["bbox"])
        a, b, c, d = info["transform"][:4]
        if (abs(b) > 1e-3 or abs(c) > 1e-3 or a <= 0 or d <= 0
                or cadre.get_area() < 0.85 * page.rect.get_area()):
            return None  # image pivotée, retournée ou trop petite : rendu de la page
        pix = pymupdf.Pixmap(self.doc, info["xref"])
        if pix.n - pix.alpha >= 4:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        if pix.alpha:
            pix = pymupdf.Pixmap(pix, 0)
        image = Image.frombytes("RGB" if pix.n >= 3 else "L", (pix.width, pix.height), pix.samples).convert("L")
        self._source_ocr = image
        dpi = image.width / cadre.width * 72
        if dpi < 280 or dpi > 420:
            k = 300 / dpi
            image = image.resize((max(1, round(image.width * k)), max(1, round(image.height * k))), Image.LANCZOS)
            if k > 1.2:
                image = image.filter(ImageFilter.GaussianBlur(0.5 * k))
        return image, cadre.x0, cadre.y0, cadre.width / image.width

    def _preparer_ocr(self, n):
        """Image à lire pour la page n : (lecture image_ocr ou None, image, image d'origine)."""
        import anonymiser as A
        try:
            lecture = self.image_ocr(n)
        except Exception:  # noqa: BLE001
            lecture = None
        if lecture is not None:
            return lecture, lecture[0], getattr(self, "_source_ocr", None)
        return None, A.rendu(self.doc[n]), None

    def prelire_ocr(self, numeros, progression=None):
        """OCR de plusieurs pages scannées à la fois (un Tesseract par cœur) ; lignes_ocr les reprend ensuite.
        Les images sont préparées ici (PyMuPDF), seul l'OCR tourne dans les fils."""
        import anonymiser as A
        from collections import deque
        from concurrent.futures import ThreadPoolExecutor
        numeros = [n for n in numeros if n not in self.ocr]
        if len(numeros) < 2:
            return
        A.tesseract()
        workers = A.processus_ocr()
        self._prelus = getattr(self, "_prelus", {})
        with ThreadPoolExecutor(workers) as pool:
            attente, suivantes = deque(), iter(numeros)

            def remplir():
                while len(attente) < workers + 1:
                    n = next(suivantes, None)
                    if n is None:
                        return
                    lecture, image, source = self._preparer_ocr(n)
                    attente.append((n, lecture, image, pool.submit(A.mots_ocr, image, source)))

            remplir()
            fait = 0
            while attente:
                n, lecture, image, futur = attente.popleft()
                remplir()
                try:
                    # sans les images (mémoire) : position, échelle, largeur suffisent
                    self._prelus[n] = (lecture and lecture[1:], image.width, futur.result())
                except Exception:  # noqa: BLE001 — relue normalement par lignes_ocr
                    pass
                fait += 1
                if progression:
                    progression(fait, len(numeros))

    def lignes_ocr(self, n):
        if n not in self.ocr:
            import anonymiser as A
            page = self.doc[n]
            prelu = getattr(self, "_prelus", {}).pop(n, None)
            if prelu is not None:
                position, largeur, mots_lus = prelu
                image = None
            else:
                lecture, image, source = self._preparer_ocr(n)
                mots_lus = A.mots_ocr(image, source)
                position, largeur = lecture and lecture[1:], image.width
            if position is not None:
                dx, dy, k = position
            else:
                dx, dy = 0, 0
                # petits caractères (moins de ~9 pt) : relus à plus haute résolution, l'OCR s'y trompe moins
                hauteurs = sorted(m[3] - m[1] for m in mots_lus if len(m[4]) > 2)
                if hauteurs and hauteurs[len(hauteurs) // 2] < 26:
                    image = A.rendu(page, 450)
                    mots_lus = A.mots_ocr(image)
                    largeur = image.width
                k = page.rect.width / largeur
            par_ligne = {}
            for x0, y0, x1, y1, mot, ligne in mots_lus:
                par_ligne.setdefault(ligne, []).append((dx + x0 * k, dy + y0 * k, dx + x1 * k, dy + y1 * k, mot))
            lignes = []
            for mots in fusionner_lignes(par_ligne.values()):
                rect = pymupdf.Rect(min(m[0] for m in mots), min(m[1] for m in mots),
                                    max(m[2] for m in mots), max(m[3] for m in mots))
                lignes.append(Ligne(n, rect, " ".join(m[4] for m in mots), scan=True, mots=mots,
                                    taille=rect.height * 0.95))
            self.ocr[n] = sorted(lignes, key=lambda l: (round(l.rect.y0), l.rect.x0))
        return self.ocr[n]

    def chercher(self, texte):
        """[(n° de page, Rect)] de toutes les occurrences (pages scannées : texte lu par OCR)."""
        resultats = []
        for page in self.doc:
            if self.est_scannee(page.number) and page.number in self.ocr:
                for l in self.ocr[page.number]:
                    if texte.lower() in l.texte.lower():
                        resultats.append((page.number, l.rect))
            else:
                resultats += [(page.number, r) for r in page.search_for(texte)]
        return resultats

    # ---------------------------------------------------------------- modification du texte

    def police_pour(self, ligne, texte):
        """(nom à utiliser dans la page, données de la police, explication) pour écrire « texte »."""
        page = self.doc[ligne.page]
        famille, gras, italique = style_police(ligne.police, ligne.flags)
        nom_court = ligne.police.split("+", 1)[-1]
        # 1. police intégrée au PDF, si elle contient tous les caractères
        for xref, ext, _type, basefont, _nom, _enc in page.get_fonts(full=False):
            if basefont.split("+", 1)[-1] != nom_court or ext in ("n/a", ""):
                continue
            try:
                _, ext_f, _, tampon = self.doc.extract_font(xref)
                if tampon:
                    police = pymupdf.Font(fontbuffer=tampon)
                    if all(c.isspace() or police.has_glyph(ord(c)) for c in texte):
                        return f"F{xref}", tampon, f"police d’origine « {nom_court} » (intégrée au PDF)"
            except Exception:  # noqa: BLE001 — police intégrée illisible : on passe à la suivante
                pass
        # 2. même police installée sur l'ordinateur
        fichier = police_systeme(famille, gras, italique)
        if fichier:
            tampon, police = police_du_fichier(fichier)
            if all(c.isspace() or police.has_glyph(ord(c)) for c in texte):
                return f"S{_cle(fichier.stem)[:20]}", tampon, (
                    f"police « {fichier.stem} » de l’ordinateur (la police intégrée ne contient pas tous les "
                    "caractères)" if _cle(fichier.stem).startswith(famille) else
                    f"police équivalente « {fichier.stem} » (même dessin, même largeur)")
        # 2 bis. police rangée dans une collection .ttc (Helvetica, Times… du Mac)
        face = police_de_collection(famille, gras, italique)
        if face is not None:
            nom, tampon, fichier_ttc = face
            if all(c.isspace() or pymupdf.Font(fontbuffer=tampon).has_glyph(ord(c)) for c in texte):
                return nom, tampon, f"police « {fichier_ttc} » de l’ordinateur"
        # 3. police standard de même style, intégrée en entier : écrite par son nom court, elle ne connaîtrait que
        # les lettres latines de base (€, œ, ’, – deviendraient « · »)
        standard = police_standard(famille, ligne.flags, gras, italique)
        return f"U{standard}", pymupdf.Font(standard).buffer, \
            "police standard la plus proche (la police d’origine n’est pas disponible)"

    def police_reconstruite(self, ligne):
        """Police intégrée au PDF rendue réutilisable telle quelle : les polices réduites aux lettres du document
        (Word, LibreOffice…) n'ont souvent plus de table « lettre -> dessin » ; on la refait d'après le texte de
        ces pages. Renvoie (nom, données) ou None (police non TrueType, fontTools absent…)."""
        cache = self.__dict__.setdefault("_reconstruites", {})
        nom_court = ligne.police.split("+", 1)[-1]
        for xref, ext, _type, basefont, _nom, _enc in self.doc[ligne.page].get_fonts(full=False):
            if basefont.split("+", 1)[-1] != nom_court or ext != "ttf":
                continue
            if xref not in cache:
                self._page_police = ligne.page
                cache[xref] = self._reconstruire_police(xref, ligne.police)
            if cache[xref] is not None:
                return cache[xref]
        return None

    def _reconstruire_police(self, xref, police):
        import io
        try:
            from fontTools.ttLib import TTFont, newTable
            from fontTools.ttLib.tables._c_m_a_p import cmap_format_4, cmap_format_12
            _n, _e, _t, tampon = self.doc.extract_font(xref)
            if not tampon:
                return None
            # lettre -> n° de dessin, lu dans le texte des pages qui utilisent cette police
            # pages lues à partir de celle du texte modifié, jusqu'à connaître les lettres courantes (un long
            # document n'est pas relu en entier : c'était plusieurs secondes d'attente)
            table, vues = {}, 0
            courantes = set(map(ord, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789éèàùç,.;:'()-"))
            depart = getattr(self, "_page_police", 0)
            for n in list(range(depart, len(self.doc))) + list(range(0, depart)):
                page = self.doc[n]
                if not any(f[0] == xref for f in page.get_fonts(full=False)):
                    continue
                vues += 1
                for span in page.get_texttrace():
                    if span.get("font") != police.split("+", 1)[-1] and span.get("font") != police:
                        continue
                    for ucs, gid, *_ in span["chars"]:
                        if ucs > 31 and gid >= 0:
                            table.setdefault(ucs, gid)
                if vues >= 12 or (vues >= 3 and courantes <= table.keys()):
                    break
            if not table:
                return None
            f = TTFont(io.BytesIO(tampon))
            ordre = f.getGlyphOrder()
            lettres = {u: ordre[g] for u, g in table.items() if g < len(ordre)}
            if "space" in ordre and 32 not in lettres:
                lettres[32] = "space"
            t4 = cmap_format_4(4)
            t4.platformID, t4.platEncID, t4.language = 3, 1, 0
            t4.cmap = {u: g for u, g in lettres.items() if u <= 0xFFFF}
            tables = [t4]
            if any(u > 0xFFFF for u in lettres):
                t12 = cmap_format_12(12)
                t12.platformID, t12.platEncID, t12.language = 3, 10, 0
                t12.cmap = dict(lettres)
                tables.append(t12)
            cmap = newTable("cmap")
            cmap.tableVersion = 0
            cmap.tables = tables
            f["cmap"] = cmap
            sortie = io.BytesIO()
            f.save(sortie)
            donnees = sortie.getvalue()
            essai = pymupdf.Font(fontbuffer=donnees)
            if not essai.has_glyph(next(iter(t4.cmap))):
                return None
            return f"R{xref}", donnees
        except Exception:  # noqa: BLE001 — police illisible : la police de l'ordinateur prendra le relais
            return None

    def remplacer(self, ligne, nouveau):
        """Remplace le texte d'une Ligne. Renvoie l'explication de la police utilisée."""
        if ligne.scan:
            return self._remplacer_scan(ligne, nouveau)
        page = self.doc[ligne.page]
        nom, tampon, explication = self.police_pour(ligne, nouveau)
        # suppression du texte d'origine seulement (images et dessins autour gardés)
        zone = pymupdf.Rect(ligne.rect) + (0.2, 0.5, -0.2, -0.5)
        page.add_redact_annot(zone)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        if nouveau.strip():
            if tampon is not None:
                page.insert_font(fontname=nom, fontbuffer=tampon)
            page.insert_text(pymupdf.Point(ligne.origine), nouveau, fontname=nom, fontsize=ligne.taille,
                             color=ligne.couleur)
        self._lignes.pop(ligne.page, None)
        self.modifie = True
        return explication

    def blocs(self, n):
        """Blocs de texte de la page (paragraphes, éléments de liste)."""
        return blocs_de(n, self.lignes(n))

    def remplacer_bloc(self, bloc, nouveau):
        """Nouveau texte d'un bloc (une ligne de texte par ligne du bloc ; des lignes en plus sont ajoutées
        dessous sur une page numérique). Renvoie l'explication."""
        nouvelles = nouveau.split("\n")
        while len(nouvelles) > len(bloc.lignes) and not nouvelles[-1].strip():
            nouvelles.pop()
        if bloc.scan and len(nouvelles) > len(bloc.lignes):
            raise ValueError("sur une page scannée, le bloc garde son nombre de lignes : écrivez la suite dans les "
                             "lignes existantes, ou déplacez le bloc suivant pour faire de la place")
        explications = []
        for i, ligne in enumerate(bloc.lignes):
            texte = nouvelles[i] if i < len(nouvelles) else ""
            if texte == Bloc.texte_ligne(ligne):
                continue
            explications.append(self._remplacer_ligne_ecran(ligne, texte))
        if len(nouvelles) > len(bloc.lignes):  # lignes ajoutées sous le bloc, même police, même interligne
            derniere = bloc.lignes[-1][0]
            pas = (bloc.rect_ligne(len(bloc.lignes) - 1).y0 - bloc.rect_ligne(0).y0) / (len(bloc.lignes) - 1) \
                if len(bloc.lignes) > 1 else derniere.taille * 1.2
            page = self.doc[bloc.page]
            for k, texte in enumerate(nouvelles[len(bloc.lignes):], start=1):
                if not texte.strip():
                    continue
                nom, tampon, explication = self.police_pour(derniere, texte)
                if tampon is not None:
                    page.insert_font(fontname=nom, fontbuffer=tampon)
                x = bloc.lignes[-1][0].origine[0]
                page.insert_text(pymupdf.Point(x, derniere.origine[1] + pas * k), texte, fontname=nom,
                                 fontsize=derniere.taille, color=derniere.couleur)
                explications.append(explication)
            self._lignes.pop(bloc.page, None)
            self.modifie = True
        if not explications:
            return "texte inchangé"
        return explications[0] if len(set(explications)) == 1 else "; ".join(dict.fromkeys(explications))

    def _remplacer_ligne_ecran(self, ligne, texte):
        """Une ligne à l'écran faite de plusieurs morceaux (gras, italique…) : seuls les morceaux qui changent
        sont réécrits, dans la police du premier d'entre eux."""
        if len(ligne) == 1:
            return self.remplacer(ligne[0], texte)
        textes = [m.texte for m in ligne]
        debut = 0
        prefixe = ""
        while debut < len(ligne) - 1 and texte.startswith(prefixe + textes[debut]):
            prefixe += textes[debut]
            debut += 1
        fin = len(ligne)
        suffixe = ""
        while fin - 1 > debut and texte[len(prefixe):].endswith(textes[fin - 1] + suffixe):
            suffixe = textes[fin - 1] + suffixe
            fin -= 1
        milieu = texte[len(prefixe):len(texte) - len(suffixe)]
        premier = ligne[debut]
        if fin - debut > 1:  # plusieurs morceaux remplacés : effacés, puis le texte écrit dans le premier
            page = self.doc[premier.page]
            for m in ligne[debut + 1:fin]:
                page.add_redact_annot(pymupdf.Rect(m.rect) + (0.2, 0.5, -0.2, -0.5))
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                  text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        return self.remplacer(premier, milieu)

    def ecrire_bloc(self, edition):
        """Bloc modifié comme une zone de texte (bloc_texte.BlocTexte) : le texte d'origine quitte la page (images et
        dessins gardés), puis le nouveau est écrit, à la place et dans la largeur du cadre. Renvoie l'explication."""
        bloc = edition.bloc
        page = self.doc[bloc.page]
        dx, dy = edition.x0 - bloc.rect.x0, edition.y0 - bloc.rect.y0
        decors = self.decors_du_bloc(bloc) if (abs(dx) > 0.5 or abs(dy) > 0.5) and not bloc.scan else ([], [])
        for ligne in bloc.lignes:
            for m in ligne:
                page.add_redact_annot(pymupdf.Rect(m.rect) + (0.2, 0.5, -0.2, -0.5))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        self._deplacer_decors(page, decors, dx, dy)  # cadre déplacé : ses décors le suivent
        edition.ecrire(page)
        self._lignes.pop(bloc.page, None)
        self.__dict__.get("_mots", {}).pop(bloc.page, None)
        self.modifie = True
        return edition.explication()

    def deplacer_bloc(self, bloc, dx, dy):
        """Déplace un bloc de texte de (dx, dy) points sur sa page. Page numérique : le texte garde sa police
        (il reste sélectionnable et cherchable) ; page scannée : l'encre est déplacée et le papier refait."""
        if abs(dx) < 0.5 and abs(dy) < 0.5:
            return "bloc laissé en place"
        if bloc.scan:
            self._deplacer_scan(bloc, dx, dy)
        else:
            self._deplacer_numerique(bloc, dx, dy)
        self.modifie = True
        return "bloc déplacé"

    def decors_du_bloc(self, bloc):
        """Dessins et petites images qui accompagnent un bloc de texte numérique : puce dessinée, soulignement,
        fond surligné, encadré, pictogramme… Ils suivent le bloc quand il bouge, au lieu de rester en tache à
        l'ancienne place. Un trait qui se prolonge ailleurs (grille de tableau, filet de page) n'en fait pas partie.
        Renvoie (chemins, images) au sens de get_drawings et get_image_info."""
        page = self.doc[bloc.page]
        r = pymupdf.Rect(bloc.rect)
        tailles = sorted(m.taille for ligne in bloc.lignes for m in ligne)
        t = tailles[len(tailles) // 2] or 10
        zone = pymupdf.Rect(r.x0 - 3 * t, r.y0 - 0.6 * t, r.x1 + 0.6 * t, r.y1 + 0.8 * t)
        lignes = [bloc.rect_ligne(i) for i in range(len(bloc.lignes))]
        dans_bloc = {id(m) for ligne in bloc.lignes for m in ligne}
        autres = [pymupdf.Rect(m.rect) + (0.5, 0.5, -0.5, -0.5) for m in self.lignes(bloc.page)
                  if id(m) not in dans_bloc]

        def boite(rect, marge=0.0):
            b = pymupdf.Rect(rect)
            return pymupdf.Rect(b.x0 - marge, b.y0 - marge, max(b.x1, b.x0) + marge, max(b.y1, b.y0) + marge)

        def accompagne(b):
            if any(b.intersects(a) for a in autres):
                return False
            if not zone.contains(b):  # fond ou encadré plus large que le texte : il l'entoure, sans être immense
                return b.contains(r + (2, 2, -2, -2)) and b.get_area() <= 3 * (r + (-t, -t, t, t)).get_area()
            if b.x1 <= r.x0 + 0.5:  # à gauche du bloc (puce, numéro dessiné) : en face d'une de ses lignes
                return any(min(b.y1, l.y1) - max(b.y0, l.y0) > -0.3 * t for l in lignes)
            if b.y0 >= r.y1 - 0.5 or b.y1 <= r.y0 + 0.5:  # dessous (soulignement) ou dessus : dans sa largeur
                return b.x0 >= r.x0 - 0.6 * t and b.x1 <= r.x1 + 0.6 * t
            return True

        try:
            chemins = page.get_drawings()
        except Exception:  # noqa: BLE001
            chemins = []
        boites = [boite(c["rect"], (c.get("width") or 0) / 2 + 0.25) for c in chemins]
        pris = [accompagne(b) for b in boites]
        change = True
        while change:  # un dessin relié à un autre qui reste (trait de grille…) reste aussi
            change = False
            for i, b in enumerate(boites):
                if pris[i] and any(not pris[j] and b.intersects(o) and not o.contains(b)
                                   for j, o in enumerate(boites) if j != i):
                    pris[i], change = False, True
        images = []
        aire_page = page.rect.get_area()
        try:
            infos = page.get_image_info(xrefs=True)
        except Exception:  # noqa: BLE001
            infos = []
        for k, info in enumerate(infos):
            b = pymupdf.Rect(info["bbox"])
            if not info.get("xref") or b.get_area() > aire_page * 0.2 or not accompagne(b):
                continue
            if any(k != j and b.intersects(pymupdf.Rect(o["bbox"])) for j, o in enumerate(infos)):
                continue  # posée sur une autre image : l'enlever toucherait l'autre
            images.append(info)
        return [c for c, p in zip(chemins, pris) if p], images

    def _deplacer_decors(self, page, decors, dx, dy):
        """Enlève les décors de leur place et les redessine décalés de (dx, dy), par-dessus le contenu de la page
        (le texte déplacé, écrit ensuite, passe au-dessus d'eux)."""
        chemins, images = decors
        if not chemins and not images:
            return
        signature = lambda c: (tuple(round(v, 1) for v in c["rect"]), c.get("fill"), c.get("color"))  # noqa: E731
        for c in chemins:
            e = (c.get("width") or 0) / 2 + 0.3
            page.add_redact_annot(pymupdf.Rect(c["rect"]) + (-e, -e, e, e), fill=False)
        for info in images:
            page.add_redact_annot(pymupdf.Rect(info["bbox"]) + (0.3, 0.3, -0.3, -0.3), fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE if images else pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                              text=pymupdf.PDF_REDACT_TEXT_NONE)
        restes = {signature(c) for c in page.get_drawings()}
        forme = page.new_shape()
        for c in chemins:
            if signature(c) in restes:  # pas enlevé (dessin d'un sous-ensemble du PDF) : on ne le double pas
                continue
            d = pymupdf.Point(dx, dy)
            for el in c["items"]:
                if el[0] == "l":
                    forme.draw_line(el[1] + d, el[2] + d)
                elif el[0] == "c":
                    forme.draw_bezier(el[1] + d, el[2] + d, el[3] + d, el[4] + d)
                elif el[0] == "re":
                    forme.draw_rect(el[1] + (dx, dy, dx, dy))
                elif el[0] == "qu":
                    forme.draw_quad(pymupdf.Quad(*(p + d for p in (el[1].ul, el[1].ur, el[1].ll, el[1].lr))))
            trait = c.get("type") in ("s", "fs")
            plein = c.get("type") in ("f", "fs")
            forme.finish(fill=c.get("fill") if plein else None, color=c.get("color") if trait else None,
                         width=(c.get("width") or 1) if trait else 0, dashes=c.get("dashes") or None,
                         even_odd=bool(c.get("even_odd")), closePath=bool(c.get("closePath")),
                         lineJoin=int(c.get("lineJoin") or 0), lineCap=max(c.get("lineCap") or (0,)),
                         fill_opacity=c.get("fill_opacity") or 1, stroke_opacity=c.get("stroke_opacity") or 1)
        forme.commit()
        for info in images:
            page.insert_image(pymupdf.Rect(info["bbox"]) + (dx, dy, dx, dy), xref=info["xref"],
                              keep_proportion=False)

    def _deplacer_numerique(self, bloc, dx, dy):
        page = self.doc[bloc.page]
        if page.rotation:
            raise ValueError("page pivotée : remettez-la droite avant de déplacer du texte")
        decors = self.decors_du_bloc(bloc)
        cadre = pymupdf.Rect(bloc.rect) + (-1, -1, 1, 1)
        dans_bloc = {id(m) for ligne in bloc.lignes for m in ligne}
        # copie de la page réduite au texte du bloc (ni images, ni traits, ni autre texte)
        copie = pymupdf.open()
        copie.insert_pdf(self.doc, from_page=bloc.page, to_page=bloc.page, annots=False)
        cp = copie[0]
        autres = [m for m in self.lignes(bloc.page) if id(m) not in dans_bloc and m.rect.intersects(cadre)]
        if autres:
            for m in autres:
                cp.add_redact_annot(pymupdf.Rect(m.rect) + (0.2, 0.5, -0.2, -0.5), fill=False)
            cp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        cp.add_redact_annot(cp.rect, fill=False)
        cp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE,
                            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                            text=pymupdf.PDF_REDACT_TEXT_NONE)
        # le texte du bloc quitte sa place (images et dessins autour gardés)…
        for ligne in bloc.lignes:
            for m in ligne:
                page.add_redact_annot(pymupdf.Rect(m.rect) + (0.2, 0.5, -0.2, -0.5))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        self._deplacer_decors(page, decors, dx, dy)  # puce, soulignement, fond… suivent le texte
        # … et revient, intact, à la nouvelle place
        page.show_pdf_page(cadre + (dx, dy, dx, dy), copie, 0, clip=cadre, keep_proportion=False)
        copie.close()
        self._lignes.pop(bloc.page, None)
        self._mots.pop(bloc.page, None)

    def _deplacer_scan(self, bloc, dx, dy):
        import numpy as np
        from PIL import Image
        n = bloc.page
        xref, cadre, image, qualite = self._image_scan(n)
        kx, ky = image.width / cadre.width, image.height / cadre.height

        def en_pixels(r, marge=2):
            return (max(0, int((r.x0 - cadre.x0) * kx) - marge), max(0, int((r.y0 - cadre.y0) * ky) - marge),
                    min(image.width, int((r.x1 - cadre.x0) * kx) + marge + 1),
                    min(image.height, int((r.y1 - cadre.y0) * ky) + marge + 1))
        fond, encre = couleurs_fond_encre(image.crop(en_pixels(bloc.rect, 3)))
        f, e = sum(fond) / 3, sum(encre) / 3
        extras = self._encre_voisine_scan(bloc, image, en_pixels, (f + e) / 2)
        boite = en_pixels(bloc.rect, 3)
        for x0, y0, x1, y1 in extras:  # puces et soulignements de l'image : déplacés avec le texte
            boite = (min(boite[0], x0), min(boite[1], y0), max(boite[2], x1), max(boite[3], y1))
        morceau = image.crop(boite)
        # composante la plus sombre : une encre de couleur (tampon rouge, puce bleue) compte en entier
        gris = np.asarray(morceau.convert("RGB"), dtype=np.float32).min(axis=2)
        # encre seule (avec son anti-crénelage) : le papier du bloc ne recouvre pas celui de la nouvelle place
        alpha = np.clip((f - 6 - gris) / max(8.0, f - 6 - e), 0, 1)
        masque = np.zeros_like(alpha)  # rien que les lignes du bloc (pas un bout de la ligne voisine)
        for i in range(len(bloc.lignes)):
            x0, y0, x1, y1 = en_pixels(bloc.rect_ligne(i), 3)
            masque[max(0, y0 - boite[1]):y1 - boite[1], max(0, x0 - boite[0]):x1 - boite[0]] = 1
        for x0, y0, x1, y1 in extras:
            masque[y0 - boite[1]:y1 - boite[1], x0 - boite[0]:x1 - boite[0]] = 1
        alpha *= masque
        for i in range(len(bloc.lignes)):  # ancienne place : papier refait ligne par ligne
            effacer(image, en_pixels(bloc.rect_ligne(i), 2), fond, encre)
        for b in extras:
            effacer(image, b, fond, encre)
        bx, by = boite[0] + round(dx * kx), boite[1] + round(dy * ky)
        # partie qui sort de l'image coupée
        sx0, sy0 = max(0, -bx), max(0, -by)
        sx1 = min(morceau.width, image.width - bx)
        sy1 = min(morceau.height, image.height - by)
        if sx1 > sx0 and sy1 > sy0:
            dest_boite = (bx + sx0, by + sy0, bx + sx1, by + sy1)
            dest = np.asarray(image.crop(dest_boite).convert("RGB"), dtype=np.float32)
            src = np.asarray(morceau.convert("RGB"), dtype=np.float32)[sy0:sy1, sx0:sx1]
            a = alpha[sy0:sy1, sx0:sx1, None]
            resultat = dest * (1 - a) + np.minimum(src, dest) * a
            image.paste(Image.fromarray(np.clip(resultat + 0.5, 0, 255).astype(np.uint8)), dest_boite[:2])
        self._ecrire_scan(xref, image, qualite)
        # le texte lu par OCR suit le bloc (pas de nouvelle lecture) ; les lettres découpées sont relues au besoin
        if n in self.ocr:
            for ligne in bloc.lignes:
                for m in ligne:
                    m.rect = m.rect + (dx, dy, dx, dy)
                    m.origine = (m.origine[0] + dx, m.origine[1] + dy)
                    m.mots = [(a + dx, b + dy, c + dx, d + dy, t) for a, b, c, d, t in m.mots]
            self.ocr[n] = sorted(self.ocr[n], key=lambda l: (round(l.rect.y0), l.rect.x0))
        self._banques.pop(n, None)

    def _encre_voisine_scan(self, bloc, image, en_pixels, seuil):
        """Boîtes (pixels) de l'encre qui accompagne un bloc d'un scan sans être du texte lu : puce ou numéro à gauche
        d'une ligne, trait de soulignement juste dessous. Une marque qui se prolonge (filet, cadre, grille) n'est
        pas prise : seule une marque isolée dans le papier l'est."""
        import numpy as np
        dans_bloc = {id(m) for ligne in bloc.lignes for m in ligne}
        autres = [en_pixels(m.rect, 1) for m in self.lignes(bloc.page) if id(m) not in dans_bloc]
        W, H = image.size

        def libre(b):
            return all(b[2] <= a[0] or b[0] >= a[2] or b[3] <= a[1] or b[1] >= a[3] for a in autres)

        def encre(b):
            b = (max(0, b[0]), max(0, b[1]), min(W, b[2]), min(H, b[3]))
            if b[2] - b[0] < 2 or b[3] - b[1] < 2:
                return b, np.zeros((0, 0), bool)
            return b, np.asarray(image.crop(b).convert("L")) < seuil

        trouvees = []
        for i in range(len(bloc.lignes)):
            x0, y0, x1, y1 = en_pixels(bloc.rect_ligne(i), 0)
            h = max(4, y1 - y0)
            # à gauche : une marque entourée de papier (puce, tiret, numéro dessiné)
            (zx0, zy0, zx1, zy1), m = encre((x0 - 3 * h, y0 - h // 4, x0 - 2, y1 + h // 4))
            if m.any():
                ys, xs = np.nonzero(m)
                b = (zx0 + xs.min() - 2, zy0 + ys.min() - 2, zx0 + xs.max() + 3, zy0 + ys.max() + 3)
                isolee = xs.min() > 1 and ys.min() > 1 and ys.max() < m.shape[0] - 2 and xs.max() < m.shape[1] - 1
                if isolee and libre(b):
                    trouvees.append(b)
            # dessous : un trait fin presque aussi long que la ligne, qui ne dépasse pas sur les côtés
            (zx0, zy0, zx1, zy1), m = encre((x0 - h // 2, y1 + 1, x1 + h // 2, y1 + h // 2))
            if m.size:
                pleines = np.nonzero(m.sum(axis=1) > 0.5 * (x1 - x0))[0]
                if 0 < len(pleines) <= max(2, h // 4):
                    rangs = m[pleines.min():pleines.max() + 1]
                    xs = np.nonzero(rangs.any(axis=0))[0]
                    b = (zx0 + xs.min() - 1, zy0 + pleines.min() - 2, zx0 + xs.max() + 2, zy0 + pleines.max() + 3)
                    if xs.min() > 1 and xs.max() < m.shape[1] - 2 and pleines.max() < m.shape[0] - 2 and libre(b):
                        trouvees.append(b)
        return [(max(0, a), max(0, b), min(W, c), min(H, d)) for a, b, c, d in trouvees]

    def _ecrire_scan(self, xref, image, qualite):
        """L'image modifiée remplace celle de la page (même xref : ordre d'affichage et modifications suivantes
        gardés)."""
        rgb = image.convert("RGB")
        self.doc.update_stream(xref, rgb.tobytes(), compress=True)
        for cle, valeur in (("Width", str(rgb.width)), ("Height", str(rgb.height)), ("ColorSpace", "/DeviceRGB"),
                            ("BitsPerComponent", "8"), ("Filter", "/FlateDecode"), ("DecodeParms", "null"),
                            ("Decode", "null"), ("SMask", "null"), ("Mask", "null"), ("ImageMask", "null"),
                            ("AnonymiseurJPEG", str(qualite) if qualite else "null")):
            self.doc.xref_set_key(xref, cle, valeur)

    def _image_scan(self, n):
        """(xref, cadre, image RVB, qualité JPEG d'origine) de l'image principale d'une page scannée."""
        from PIL import Image
        page = self.doc[n]
        # la plus grande image ; à surface égale, la dernière dessinée (une image déjà remplacée laisse l'ancienne,
        # vidée, dans la page)
        infos = page.get_image_info(xrefs=True)
        images = [i for _k, i in sorted(enumerate(infos), key=lambda e: (-round(pymupdf.Rect(e[1]["bbox"]).get_area()),
                                                                             -e[0]))]
        if not images or not images[0].get("xref"):
            raise ValueError("image de la page introuvable")
        info = images[0]
        xref, cadre = info["xref"], pymupdf.Rect(info["bbox"])
        # qualité JPEG du scan d'origine (gardée dans l'image : elle sert encore après une première modification)
        genre, valeur = self.doc.xref_get_key(xref, "AnonymiseurJPEG")
        qualite = int(valeur) if genre == "int" else None
        if qualite is None and "DCT" in self.doc.xref_get_key(xref, "Filter")[1]:
            try:
                qualite = qualite_jpeg(self.doc.xref_stream_raw(xref))
            except Exception:  # noqa: BLE001
                qualite = None
        pix = pymupdf.Pixmap(self.doc, xref)
        if pix.n - pix.alpha >= 4:  # CMJN -> RVB
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        image = Image.frombytes("RGB" if pix.n - pix.alpha >= 3 else "L", (pix.width, pix.height),
                                pix.samples if not pix.alpha else pymupdf.Pixmap(pix, 0).samples).convert("RGB")
        return xref, cadre, image, qualite

    _verrou_scan = threading.Lock()  # aperçu (fil de fond) et modification ne lisent jamais les lettres en même temps

    def _remplacer_scan(self, ligne, nouveau, apercu=False, scan=None):
        with self._verrou_scan:
            return self._remplacer_scan_seul(ligne, nouveau, apercu, scan)

    def _remplacer_scan_seul(self, ligne, nouveau, apercu=False, scan=None):
        """Page scannée : l'image de la page est modifiée (effacement + nouveau texte écrit avec les lettres de la
        page). apercu=True : rien n'est modifié, renvoie (avant, après, explication) — morceaux de l'image.
        scan : résultat de _image_scan déjà lu (l'aperçu est calculé hors du fil de la fenêtre, sans toucher au
        document)."""
        from PIL import Image, ImageDraw, ImageFont
        xref, cadre, image, qualite = scan if scan is not None else self._image_scan(ligne.page)
        if scan is not None:
            image = image.copy()
        avant_modif = image.copy() if apercu else None
        kx, ky = image.width / cadre.width, image.height / cadre.height
        r = ligne.rect
        boite = (int((r.x0 - cadre.x0) * kx) - 2, int((r.y0 - cadre.y0) * ky) - 2,
                 int((r.x1 - cadre.x0) * kx) + 2, int((r.y1 - cadre.y0) * ky) + 2)
        morceau = image.crop(boite)
        fond, encre = couleurs_fond_encre(morceau)
        banque = self._banques.get(ligne.page)
        if banque is None:
            try:
                banque = self._banques[ligne.page] = BanqueGlyphes(image, qualite)
            except Exception:  # noqa: BLE001 — OCR des lettres impossible : police seule
                banque = None
        cible = banque.ligne_de(boite) if banque else None
        if cible is not None and ligne.mots:
            # Seuls les mots changés sont réécrits (et dans un mot, seules les lettres qui changent) ; les mots
            # suivants sont recopiés tels quels, décalés si besoin ; le début de la ligne n'est pas touché.
            mots = [(int((m[0] - cadre.x0) * kx), int((m[1] - cadre.y0) * ky), int((m[2] - cadre.x0) * kx),
                     int((m[3] - cadre.y0) * ky), m[4]) for m in ligne.mots]
            sauvegarde = image.copy()
            try:
                explication = reecrire_ligne_redressee(image, boite, mots, nouveau, banque, cible, fond, encre)
            except Exception:  # noqa: BLE001 — cas imprévu : la ligne est réécrite avec la police seule
                image.paste(sauvegarde)
                cible = None
                explication = ""
            else:
                if explication is None:
                    return (morceau, morceau, "texte inchangé") if apercu else "texte inchangé"
        if cible is None or not ligne.mots:
            police_fichier, explication = police_ressemblante(morceau, ligne.texte, encre)
            effacer(image, boite, fond, encre)
            if nouveau.strip():
                hauteur = boite[3] - boite[1] - 4
                taille = ajuster_taille(police_fichier, ligne.texte, hauteur)
                police = ImageFont.truetype(str(police_fichier), taille) if police_fichier else \
                    ImageFont.load_default(size=taille)
                gauche, haut, _, bas = police.getbbox(ligne.texte or "Ag")
                ImageDraw.Draw(image).text((boite[0] + 2 - gauche, boite[1] + 2 - haut + (hauteur - (bas - haut)) // 2),
                                           nouveau, font=police, fill=encre)
        # scan en noir et blanc pur (fax, photocopie) : la ligne modifiée le redevient aussi
        gris_ligne = morceau.convert("L")
        histo = gris_ligne.histogram()
        if sum(histo[40:216]) < 0.04 * max(1, gris_ligne.width * gris_ligne.height):
            bande = (0, max(0, boite[1] - 4), image.width, min(image.height, boite[3] + 4))
            seuil = (sum(fond) + sum(encre)) / 6
            noir_blanc = image.crop(bande).convert("L").point(lambda v: 0 if v < seuil else 255)
            image.paste(Image.merge("RGB", (noir_blanc,) * 3), bande[:2])
        if apercu:
            marge = int(5 * ky)
            zone = (max(0, boite[0] - marge), max(0, boite[1] - marge), image.width,
                    min(image.height, boite[3] + marge))
            return avant_modif.crop(zone), image.crop(zone), explication
        # l'image est réécrite à sa place (même xref) : modifications successives et ordre d'affichage gardés
        self._ecrire_scan(xref, image, qualite)
        self.ocr.pop(ligne.page, None)  # relecture OCR de la page à la prochaine demande
        if banque is not None and cible is not None:  # les mots de cette ligne ont bougé : découpe oubliée
            rang = banque.lignes.index(cible)
            banque.mots = [m for m in banque.mots if m[6] != rang]
        self.modifie = True
        return explication

    def apercu(self, ligne, nouveau, scan=None):
        """(image avant, image après, explication) sans rien modifier (page scannée)."""
        return self._remplacer_scan(ligne, nouveau, apercu=True, scan=scan)

    # ---------------------------------------------------------------- pages

    def pivoter(self, n, angle=90):
        page = self.doc[n]
        page.set_rotation((page.rotation + angle) % 360)
        self.oublier(n)
        self.modifie = True

    def supprimer_page(self, n):
        self.doc.delete_page(n)
        self.oublier()
        self.modifie = True

    def deplacer_page(self, n, vers):
        self.doc.move_page(n, vers)
        self.oublier()
        self.modifie = True

    def ajouter_pdf(self, chemin, apres=None):
        """Insère un PDF à la fin (ou après la page « apres »)."""
        autre = pymupdf.open(str(chemin))
        self.doc.insert_pdf(autre, start_at=-1 if apres is None else apres + 1)
        autre.close()
        self.oublier()
        self.modifie = True

    def copier_page_de(self, autre, n, position):
        """Copie la page n d'un autre DocumentPDF à la position donnée (glisser une vignette d'un PDF à l'autre)."""
        self.doc.insert_pdf(autre.doc, from_page=n, to_page=n, start_at=position)
        self.oublier()
        self.modifie = True

    def page_blanche(self, apres):
        """Insère une page blanche (même format que la page « apres »)."""
        r = self.doc[min(max(apres, 0), len(self.doc) - 1)].rect if len(self.doc) else pymupdf.paper_rect("a4")
        self.doc.new_page(pno=apres + 1, width=r.width, height=r.height)
        self.oublier()
        self.modifie = True

    def _page_figee(self, n):
        """Copie de la page n dans un document à part, commentaires et champs « imprimés » dans la page."""
        copie = pymupdf.open()
        copie.insert_pdf(self.doc, from_page=n, to_page=n)
        try:
            copie.bake()
        except Exception:  # noqa: BLE001 — ancienne version de PyMuPDF : commentaires non recopiés
            pass
        return copie

    def _morceaux(self, n, morceaux, hauteurs):
        """Remplace la page n par des pages faites de bandes horizontales de l'ancienne.
        morceaux : [(page de destination, y de départ dans la page, (y0, y1) découpé dans l'ancienne)]."""
        page = self.doc[n]
        r = page.rect  # coordonnées affichées (page déjà pivotée)
        copie = self._page_figee(n)
        if copie[0].rotation:  # page pivotée : d'abord redressée telle qu'elle s'affiche
            angle = copie[0].rotation
            copie[0].set_rotation(0)
            droite = pymupdf.open()
            droite.new_page(width=r.width, height=r.height).show_pdf_page(pymupdf.Rect(0, 0, r.width, r.height),
                                                                          copie, 0, rotate=-angle)
            copie.close()
            copie = droite
        self.doc.delete_page(n)
        for i, h in enumerate(hauteurs):
            self.doc.new_page(pno=n + i, width=r.width, height=h)
        for dest, y_dest, (y0, y1) in morceaux:
            self.doc[n + dest].show_pdf_page(pymupdf.Rect(0, y_dest, r.width, y_dest + (y1 - y0)), copie, 0,
                                             clip=pymupdf.Rect(0, y0, r.width, y1))
        copie.close()
        self.oublier()
        self.modifie = True

    def fractionner(self, n, y):
        """Coupe la page n en deux pages à la hauteur y (en points, coordonnées affichées)."""
        h = self.doc[n].rect.height
        if not 4 < y < h - 4:
            raise ValueError("coupez à l'intérieur de la page")
        self._morceaux(n, [(0, 0, (0, y)), (1, 0, (y, h))], [y, h - y])

    def inserer_espace(self, n, y, hauteur):
        """Agrandit la page n en ouvrant un espace blanc de « hauteur » points à la hauteur y."""
        h = self.doc[n].rect.height
        if not 0 < y < h:
            raise ValueError("choisissez un endroit dans la page")
        self._morceaux(n, [(0, 0, (0, y)), (0, y + hauteur, (y, h))], [h + hauteur])

    def _gabarit(self, n):
        """Bandes fixes de la page n : (bas de l'en-tête, haut du corps, haut du pied de page, lignes [(haut, bas)]).
        En-tête = ce qui est dessiné dans le haut (12 %) de la page, pied = dans le bas (12 %) ; 0 / h sans eux."""
        page = self.doc[n]
        r = page.rect
        h = r.height
        boites = []
        try:
            for _genre, b in page.get_bboxlog():
                b = pymupdf.Rect(b) & r
                # fond de page (aplat ou image pleine page) : n'est ni un en-tête ni du contenu
                if b.is_empty or b.width * b.height > 0.8 * r.width * r.height:
                    continue
                boites.append(b)
        except Exception:  # noqa: BLE001 — ancienne version de PyMuPDF : blocs de texte seulement
            boites = [pymupdf.Rect(b[:4]) for b in page.get_text("blocks")]
        if not boites:
            return 0.0, 0.0, h, []
        # lignes : boîtes regroupées quand elles se chevauchent verticalement
        bandes = []
        for b in sorted(boites, key=lambda b: b.y0):
            if bandes and b.y0 <= bandes[-1][1] + 1:
                bandes[-1][1] = max(bandes[-1][1], b.y1)
            else:
                bandes.append([b.y0, b.y1])
        ecarts = sorted(bandes[i + 1][0] - bandes[i][1] for i in range(len(bandes) - 1))
        interligne = ecarts[len(ecarts) // 2] if ecarts else 0
        seuil = max(1.6 * interligne, 14)
        # en-tête : la première ligne, en haut de page et nettement séparée de la suite ; pied : idem en bas
        haut_entete, pied = 0.0, h
        if len(bandes) >= 2 and bandes[0][1] <= 0.12 * h and bandes[1][0] - bandes[0][1] >= seuil:
            haut_entete = bandes[0][1]
        if len(bandes) >= 2 and bandes[-1][0] >= 0.88 * h and bandes[-1][0] - bandes[-2][1] >= seuil:
            pied = bandes[-1][0]
        corps = [b0 for b0, b1 in bandes if b0 >= haut_entete and b1 <= pied and (b0, b1) != (0.0, haut_entete)]
        corps = [c for c in corps if c > haut_entete or haut_entete == 0]
        return haut_entete, min(corps, default=haut_entete), pied, bandes

    def decaler_suite(self, n, y):
        """Décale tout ce qui est sous la hauteur y sur une nouvelle page au même format (insérée après) : le bas de
        la page n reste blanc pour écrire. En-tête et pied de page sont gardés sur les deux pages ; la suite
        reprend en haut du corps de la nouvelle page, là où commençait le texte de la page d'origine."""
        h = self.doc[n].rect.height
        entete, corps, pied, lignes = self._gabarit(n)
        if not max(entete, 4) < y < pied - 4:
            raise ValueError("choisissez un endroit dans le corps de la page (entre l'en-tête et le pied de page)")
        # clic au milieu d'une ligne : elle part entière (jamais coupée en deux)
        for b0, b1 in lignes:
            if b0 < y < b1 and b0 > max(entete, 4):
                y = b0 - 0.5
                break
        # la première ligne décalée arrive exactement là où commençait le texte de la page d'origine
        suivante = min((b0 for b0, _b1 in lignes if b0 >= y and b0 < pied), default=y)
        haut = max(entete, min(corps - (suivante - y), y))
        morceaux = [(0, 0, (0, y)), (1, haut, (y, pied))]
        if entete > 0:
            morceaux.append((1, 0, (0, entete)))
        if pied < h:
            morceaux += [(0, pied, (pied, h)), (1, pied, (pied, h))]
        self._morceaux(n, morceaux, [h, h])

    # ---------------------------------------------------------------- formulaire façon Excel

    def _widgets(self):
        for page in self.doc:
            for w in page.widgets() or []:
                yield page.number, w

    def champs(self, n=None):
        """Cellules du formulaire : [{nom, page, rect, genre (case|cellule|formule), valeur, formule}]."""
        liste = []
        for page, w in self._widgets():
            if n is not None and page != n:
                continue
            if w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
                genre, valeur = "case", w.field_value not in (False, "Off", "", None)
            elif w.field_type == pymupdf.PDF_WIDGET_TYPE_TEXT:
                formule = (w.field_label or "").strip()
                genre = "formule" if formule.startswith("=") else "cellule"
                valeur = w.field_value or ""
            elif w.field_type == pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON:
                genre, valeur = "radio", w.field_value not in (False, "Off", "", None)
            elif w.field_type in (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX):
                genre, valeur = "liste", w.field_value or ""
            else:
                continue
            choix = []
            if genre == "liste":
                for c in w.choice_values or []:
                    choix.append(c[1] if isinstance(c, (list, tuple)) else c)
            liste.append({"nom": w.field_name, "page": page, "rect": pymupdf.Rect(w.rect), "genre": genre,
                          "valeur": valeur, "formule": (w.field_label or "") if genre == "formule" else "",
                          "choix": choix, "xref": w.xref,
                          "lecture_seule": bool(w.field_flags & pymupdf.PDF_FIELD_IS_READ_ONLY)})
        return liste

    def nom_libre(self):
        import re
        pris = {c["nom"].upper() for c in self.champs()}
        numeros = [int(m.group(1)) for nom in pris if (m := re.fullmatch(r"C(\d+)", nom))]
        k = max(numeros, default=0) + 1
        while f"C{k}" in pris:
            k += 1
        return f"C{k}"

    def ajouter_champ(self, n, rect, genre, nom=None, formule=None):
        """Crée une case à cocher, une cellule (texte ou nombre) ou une cellule formule. Renvoie son nom."""
        import formulaires as F
        nom = (nom or self.nom_libre()).strip()
        if not nom or any(c["nom"].upper() == nom.upper() for c in self.champs()):
            raise ValueError(f"le nom « {nom} » est déjà pris")
        if genre == "formule":
            F.lire_formule(formule or "")  # erreur de syntaxe : signalée tout de suite
        w = pymupdf.Widget()
        w.field_name = nom
        w.rect = pymupdf.Rect(rect)
        w.border_color = (0.55, 0.6, 0.7)
        w.border_width = 0.8
        if genre == "case":
            w.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
            w.field_value = False
        else:
            w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
            w.text_fontsize = 0  # taille automatique
            w.text_font = "Helv"
            if genre == "formule":
                w.field_label = formule if formule.strip().startswith("=") else "=" + formule.strip()
                w.field_flags |= pymupdf.PDF_FIELD_IS_READ_ONLY
                w.fill_color = (0.93, 0.95, 1.0)
        self.doc[n].add_widget(w)
        self.modifie = True
        self.recalculer()
        return nom

    def _champ_xref(self, w):
        """xref du champ (le parent /T quand le widget n'en est que l'apparence)."""
        genre, valeur = self.doc.xref_get_key(w.xref, "Parent")
        return int(valeur.split()[0]) if genre == "xref" else w.xref

    def _widget(self, nom, xref=None):
        for page in self.doc:
            for w in page.widgets() or []:
                if w.field_name.upper() == nom.upper() and (xref is None or w.xref == xref):
                    return page, w
        raise KeyError(nom)

    def changer_valeur(self, nom, valeur, xref=None):
        """Valeur tapée dans une cellule, case cochée (True / False), bouton radio choisi (xref du bouton) ou
        choix d'une liste ; les formules sont recalculées."""
        _page, w = self._widget(nom, xref)
        if w.field_type == pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON:
            w.field_value = w.on_state() if valeur else "Off"
        elif w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
            w.field_value = bool(valeur)
        else:
            w.field_value = str(valeur)
        w.update()
        self.modifie = True
        return self.recalculer()

    def modifier_champ(self, nom, nouveau_nom=None, formule=None):
        import re
        import formulaires as F
        _page, w = self._widget(nom)
        if formule is not None:
            F.lire_formule(formule)
            w.field_label = formule if formule.strip().startswith("=") else "=" + formule.strip()
        if nouveau_nom and nouveau_nom != nom:
            if any(c["nom"].upper() == nouveau_nom.upper() for c in self.champs()):
                raise ValueError(f"le nom « {nouveau_nom} » est déjà pris")
            self.doc.xref_set_key(self._champ_xref(w), "T", pymupdf.get_pdf_str(nouveau_nom))
            motif = re.compile(rf"(?<![\w.]){re.escape(nom)}(?![\w(])", re.I)  # formules qui l'utilisent
            for _p, autre in self._widgets():
                if (autre.field_label or "").startswith("=") and autre.xref != w.xref:
                    self.doc.xref_set_key(self._champ_xref(autre), "TU",
                                          pymupdf.get_pdf_str(motif.sub(nouveau_nom, autre.field_label)))
        if formule is not None:
            self.doc.xref_set_key(self._champ_xref(w), "TU", pymupdf.get_pdf_str(w.field_label))
        self.modifie = True
        return self.recalculer()

    def supprimer_champ(self, nom):
        page, w = self._widget(nom)
        page.delete_widget(w)
        self.modifie = True
        return self.recalculer()

    def recalculer(self):
        """Calcule les formules, écrit les résultats dans les cellules, met à jour les scripts de calcul PDF
        (pour Acrobat…) et leur ordre. Renvoie {nom: résultat affiché}."""
        import formulaires as F
        champs = self.champs()
        if not champs:
            return {}
        cellules = {c["nom"]: {"genre": "formule" if c["genre"] == "formule" else c["genre"],
                               "valeur": c["valeur"], "formule": c["formule"]} for c in champs}
        classeur = F.Classeur(cellules)
        resultats = classeur.calculer()
        noms = list(cellules)
        xrefs = {}
        for _p, w in self._widgets():
            if w.field_name in resultats:
                try:
                    script = F.script_calcul(w.field_label, noms)
                except F.ErreurFormule:
                    script = f'event.value="{F.ERREUR}";'
                w.field_value = resultats[w.field_name]
                w.update()
                champ = self._champ_xref(w)
                # script de calcul écrit directement (PyMuPDF ne le réécrit pas toujours à la mise à jour)
                self.doc.xref_set_key(champ, "AA", f"<</C<</S/JavaScript/JS {pymupdf.get_pdf_str(script)}>>>>")
                xrefs[w.field_name] = champ
        ordre = [xrefs[n] for n in classeur.ordre() if n in xrefs] + \
            [x for n, x in xrefs.items() if n not in classeur.ordre()]
        catalogue = self.doc.pdf_catalog()
        genre, valeur = self.doc.xref_get_key(catalogue, "AcroForm")
        if ordre and genre == "xref":
            self.doc.xref_set_key(int(valeur.split()[0]), "CO", "[" + " ".join(f"{x} 0 R" for x in ordre) + "]")
        elif ordre and genre == "dict":
            self.doc.xref_set_key(catalogue, "AcroForm/CO", "[" + " ".join(f"{x} 0 R" for x in ordre) + "]")
        self.erreurs_formules = classeur.erreurs
        return resultats

    # ---------------------------------------------------------------- commentaires

    def annotations(self, n):
        """[(rect, type, contenu, xref)] des commentaires de la page n."""
        return [(a.rect, a.type[1], a.info.get("content", ""), a.xref) for a in self.doc[n].annots() or []]

    def ajouter_note(self, n, x, y, texte, auteur="Liasse"):
        a = self.doc[n].add_text_annot(pymupdf.Point(x, y), texte, icon="Comment")
        a.set_info(title=auteur, content=texte)
        a.set_colors(stroke=(1, 0.78, 0.1))
        a.update()
        self.modifie = True
        return a.xref

    def surligner(self, n, rect, couleur=(1, 0.92, 0.2)):
        """Surligne le texte dans le rectangle (ou encadre la zone s'il n'y a pas de texte)."""
        page = self.doc[n]
        rect = pymupdf.Rect(rect)
        mots = [pymupdf.Rect(m[:4]) for m in page.get_text("words") if pymupdf.Rect(m[:4]).intersects(rect)]
        if mots:
            a = page.add_highlight_annot([m.quad for m in mots])
        else:
            a = page.add_rect_annot(rect)
            a.set_border(width=1.5)
        a.set_colors(stroke=couleur)
        a.update()
        self.modifie = True
        return a.xref

    def texte_libre(self, n, x, y, texte, taille=11, couleur=(0, 0, 0)):
        """Zone de texte posée sur la page (modifiable ensuite comme un commentaire)."""
        page = self.doc[n]
        lignes = texte.split("\n") or [""]
        largeur = max(pymupdf.get_text_length(l, fontname="helv", fontsize=taille) for l in lignes) + 6
        rect = pymupdf.Rect(x, y, min(page.rect.x1, x + largeur), y + len(lignes) * taille * 1.35 + 4)
        a = page.add_freetext_annot(rect, texte, fontsize=taille, fontname="helv", text_color=couleur,
                                    fill_color=None, border_width=0)
        a.update()
        self.modifie = True
        return a.xref

    def modifier_annotation(self, n, xref, texte):
        page = self.doc[n]
        for a in page.annots() or []:
            if a.xref == xref:
                a.set_info(content=texte)
                a.update()
                self.modifie = True

    def supprimer_annotation(self, n, xref):
        page = self.doc[n]
        for a in page.annots() or []:
            if a.xref == xref:
                page.delete_annot(a)
                self.modifie = True
                return

    # ---------------------------------------------------------------- rechercher / remplacer, aligner, numéroter, gommer

    def occurrences(self, cherche, casse=False):
        """[(page, Ligne)] des morceaux de texte qui contiennent `cherche` (pages scannées : celles déjà lues)."""
        if not cherche:
            return []
        motif = re.compile(re.escape(cherche), 0 if casse else re.IGNORECASE)
        trouve = []
        for n in range(len(self.doc)):
            if self.est_scannee(n) and n not in self.ocr:
                continue
            trouve += [(n, m) for m in self.lignes(n) if motif.search(m.texte)]
        return trouve

    def remplacer_partout(self, cherche, remplace, casse=False):
        """Remplace `cherche` par `remplace` dans tout le document, chaque ligne dans sa police d'origine (une seule
        étape à annuler). Renvoie (nombre de remplacements, nombre de pages scannées pas encore lues)."""
        motif = re.compile(re.escape(cherche), 0 if casse else re.IGNORECASE)
        total = 0
        for n in range(len(self.doc)):
            if self.est_scannee(n) and n not in self.ocr:
                continue
            for _tour in range(500):  # chaque remplacement refait la liste des lignes de la page
                ligne = next((m for m in self.lignes(n) if motif.search(m.texte)), None)
                if ligne is None:
                    break
                nouveau, k = motif.subn(lambda _m: remplace, ligne.texte)
                if nouveau == ligne.texte:
                    break
                self.remplacer(ligne, nouveau)
                total += k
        non_lues = sum(1 for n in range(len(self.doc)) if self.est_scannee(n) and n not in self.ocr)
        return total, non_lues

    def aligner_blocs(self, n, rects, mode):
        """Aligne les blocs de la page n repérés par leur cadre (rects) : « gauche », « droite », « centre »
        (centrés les uns sur les autres), « haut », « repartir » (mêmes espaces verticaux entre eux, le premier et
        le dernier restent). Chaque bloc garde ses décors. Renvoie le nombre de blocs déplacés."""
        rects = [pymupdf.Rect(r) for r in rects]
        if len(rects) < 2:
            return 0
        if mode == "gauche":
            cible = min(r.x0 for r in rects)
            decalages = [(cible - r.x0, 0) for r in rects]
        elif mode == "droite":
            cible = max(r.x1 for r in rects)
            decalages = [(cible - r.x1, 0) for r in rects]
        elif mode == "centre":
            milieu = (min(r.x0 for r in rects) + max(r.x1 for r in rects)) / 2
            decalages = [(milieu - (r.x0 + r.x1) / 2, 0) for r in rects]
        elif mode == "haut":
            cible = min(r.y0 for r in rects)
            decalages = [(0, cible - r.y0) for r in rects]
        elif mode == "repartir":
            ordre = sorted(range(len(rects)), key=lambda k: rects[k].y0)
            hauteurs = sum(rects[k].height for k in ordre)
            espace = (rects[ordre[-1]].y1 - rects[ordre[0]].y0 - hauteurs) / (len(rects) - 1)
            decalages = [(0, 0)] * len(rects)
            y = rects[ordre[0]].y0
            for k in ordre:
                decalages[k] = (0, y - rects[k].y0)
                y += rects[k].height + espace
        else:
            raise ValueError(f"alignement inconnu : {mode}")
        bouges = 0
        # les plus loin de leur place d'abord, pour ne pas passer sur un bloc pas encore déplacé
        for k in sorted(range(len(rects)), key=lambda k: -abs(decalages[k][0]) - abs(decalages[k][1])):
            dx, dy = decalages[k]
            if abs(dx) < 0.5 and abs(dy) < 0.5:
                continue
            bloc = self._bloc_au_cadre(n, rects[k])
            if bloc is None:
                continue
            self.deplacer_bloc(bloc, dx, dy)
            bouges += 1
        return bouges

    def _bloc_au_cadre(self, n, rect):
        """Bloc actuel de la page n dont le cadre est (presque) `rect` (les blocs sont refaits après chaque
        modification)."""
        meilleur, ecart = None, 3.0
        for b in self.blocs(n):
            e = max(abs(b.rect.x0 - rect.x0), abs(b.rect.y0 - rect.y0), abs(b.rect.x1 - rect.x1),
                    abs(b.rect.y1 - rect.y1))
            if e < ecart:
                meilleur, ecart = b, e
        return meilleur

    def numeroter(self, modele="Page {page}/{total}", position="bas droite", premiere=1, pages=None, taille=9,
                  couleur=(0, 0, 0)):
        """Écrit sur chaque page un tampon fait du modèle ({page}, {total}, {date}, {piece} remplacés), en bas ou en
        haut, à gauche, au centre ou à droite. pages : numéros (depuis 0) à tamponner (toutes par défaut).
        Renvoie le nombre de pages tamponnées."""
        import datetime
        pages = list(range(len(self.doc))) if pages is None else list(pages)
        total = len(pages) + premiere - 1
        for k, n in enumerate(pages):
            texte = modele.format(page=premiere + k, total=total, date=datetime.date.today().strftime("%d/%m/%Y"),
                                  piece="")
            ecrire_tampon(self.doc[n], texte, position, taille, couleur)
        self.modifie = True
        return len(pages)

    def gommer(self, n, rect):
        """Efface une zone en refaisant le fond (papier du scan, ou couleur de la page autour) au lieu d'y poser un
        rectangle blanc. Le texte de la zone quitte la page."""
        rect = pymupdf.Rect(rect) & self.doc[n].rect
        if rect.is_empty or rect.width < 1 or rect.height < 1:
            raise ValueError("zone trop petite")
        if self.est_scannee(n):
            xref, cadre, image, qualite = self._image_scan(n)
            kx, ky = image.width / cadre.width, image.height / cadre.height
            boite = (max(0, int((rect.x0 - cadre.x0) * kx)), max(0, int((rect.y0 - cadre.y0) * ky)),
                     min(image.width, int((rect.x1 - cadre.x0) * kx) + 1),
                     min(image.height, int((rect.y1 - cadre.y0) * ky) + 1))
            autour = (max(0, boite[0] - 12), max(0, boite[1] - 12), min(image.width, boite[2] + 12),
                      min(image.height, boite[3] + 12))
            fond, encre = couleurs_fond_encre(image.crop(autour))
            effacer(image, boite, fond, encre)
            self._ecrire_scan(xref, image, qualite)
            if n in self.ocr:  # le texte lu dans la zone disparaît aussi
                self.ocr[n] = [l for l in self.ocr[n] if not pymupdf.Rect(l.rect).intersects(rect)]
            self._banques.pop(n, None)
        else:
            page = self.doc[n]
            couleur = couleur_autour(page, rect)
            # seules les lettres dont le milieu est dans la zone partent (pas la ligne voisine qu'elle effleure)
            lettres = 0
            for bloc in page.get_text("rawdict").get("blocks", []):
                for ligne in bloc.get("lines", []):
                    for span in ligne.get("spans", []):
                        for c in span.get("chars", []):
                            b = pymupdf.Rect(c["bbox"])
                            if rect.contains(pymupdf.Point((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)):
                                marge = b.width * 0.2
                                page.add_redact_annot(b + (marge, b.height * 0.2, -marge, -b.height * 0.2),
                                                      fill=False)
                                lettres += 1
            if lettres:
                page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                                      graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                      text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            page.draw_rect(rect, color=None, fill=couleur, overlay=True)  # dessins et images : fond refait par-dessus
        self._lignes.pop(n, None)
        self._mots.pop(n, None)
        self.modifie = True
        return "zone effacée, fond refait"

    # ---------------------------------------------------------------- texte sélectionnable

    def mots(self, n):
        """Mots de la page dans l'ordre de lecture : [(x0, y0, x1, y1, mot, (bloc, ligne))]. Page scannée : mots
        lus par OCR (s'ils l'ont été)."""
        if n not in self._mots:
            mots = ordre_de_lecture(self.doc[n].get_text("words"))
            if not mots and n in self.ocr:
                mots = [(m[0], m[1], m[2], m[3], m[4], (k, 0)) for k, l in enumerate(self.ocr[n]) for m in l.mots]
            self._mots[n] = mots
        return self._mots[n]

    def texte_mots(self, morceaux):
        """Texte d'une sélection : morceaux = [(n° de page, premier mot, dernier mot)]."""
        lignes = []
        for n, i, j in morceaux:
            mots = self.mots(n)[i:j + 1]
            courante, precedente = [], None
            for m in mots:
                if precedente is not None and m[5] != precedente:
                    lignes.append(" ".join(courante))
                    courante = []
                courante.append(m[4])
                precedente = m[5]
            if courante:
                lignes.append(" ".join(courante))
        return "\n".join(lignes)

    @staticmethod
    def rects_lignes(mots):
        """Rectangles d'une suite de mots, fusionnés ligne par ligne (pour surligner, souligner, barrer)."""
        rects, precedente = [], None
        for m in mots:
            r = pymupdf.Rect(m[:4])
            if precedente == m[5] and rects:
                rects[-1] |= r
            else:
                rects.append(r)
            precedente = m[5]
        return rects

    def marquer_texte(self, n, rects, genre="surligner", couleur=None):
        """Surligne, souligne ou barre du texte (rectangles des lignes de mots)."""
        page = self.doc[n]
        quads = [pymupdf.Rect(r).quad for r in rects]
        if genre == "souligner":
            a = page.add_underline_annot(quads)
        elif genre == "barrer":
            a = page.add_strikeout_annot(quads)
        else:
            a = page.add_highlight_annot(quads)
        a.set_colors(stroke=couleur or {"surligner": (1, 0.92, 0.2), "souligner": (0.1, 0.35, 0.9),
                                        "barrer": (0.85, 0.1, 0.1)}.get(genre, (1, 0.92, 0.2)))
        a.update()
        self.modifie = True
        return a.xref

    def marquer_selection(self, morceaux, genre="surligner", couleur=None):
        """Surligne / souligne / barre une sélection de texte [(page, premier mot, dernier mot)] (une seule étape à
        annuler, même sur plusieurs pages)."""
        for n, i, j in morceaux:
            rects = self.rects_lignes(self.mots(n)[i:j + 1])
            if rects:
                self.marquer_texte(n, rects, genre, couleur)

    # ---------------------------------------------------------------- dessins, formes, tampons, images

    def ajouter_dessin(self, n, traits, couleur=(0.1, 0.2, 0.8), epaisseur=2.0):
        """Dessin à main levée : traits = [[(x, y), …], …] en points de la page."""
        traits = [[tuple(p) for p in t] for t in traits if len(t) >= 2]
        if not traits:
            return None
        a = self.doc[n].add_ink_annot(traits)
        a.set_colors(stroke=couleur)
        a.set_border(width=epaisseur)
        a.set_info(title="Liasse")
        a.update()
        self.modifie = True
        return a.xref

    def ajouter_forme(self, n, genre, p0, p1, couleur=(0.85, 0.1, 0.1), epaisseur=2.0):
        """Cadre, cercle, flèche ou trait de p0 à p1."""
        page = self.doc[n]
        if genre in ("fleche", "trait"):
            a = page.add_line_annot(pymupdf.Point(p0), pymupdf.Point(p1))
            if genre == "fleche":
                a.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_CLOSED_ARROW)
                a.set_colors(stroke=couleur, fill=couleur)
            else:
                a.set_colors(stroke=couleur)
        else:
            rect = pymupdf.Rect(p0, p1).normalize()
            if rect.width < 4 or rect.height < 4:
                rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + 60, rect.y0 + 40)
            a = page.add_circle_annot(rect) if genre == "cercle" else page.add_rect_annot(rect)
            a.set_colors(stroke=couleur)
        a.set_border(width=epaisseur)
        a.set_info(title="Liasse")
        a.update()
        self.modifie = True
        return a.xref

    def ajouter_tampon(self, n, x, y, texte, couleur=(0.8, 0.1, 0.1), taille=16):
        """Tampon (APPROUVÉ, CONFIDENTIEL, date…) : texte encadré, déplaçable et supprimable."""
        page = self.doc[n]
        largeur = pymupdf.get_text_length(texte, fontname="helv", fontsize=taille) + 16
        rect = pymupdf.Rect(x, y, x + largeur, y + taille * 1.3 + 6)
        # sans « rich text », le cadre prend la couleur du texte
        a = page.add_freetext_annot(rect, texte, fontsize=taille, fontname="helv", text_color=couleur,
                                    border_width=2, align=pymupdf.TEXT_ALIGN_CENTER)
        a.set_info(title="Liasse", subject="Tampon")
        a.update()
        self.modifie = True
        return a.xref

    def ajouter_image(self, n, rect, image, sujet="Image"):
        """Image (signature, logo, photo) posée sur la page, déplaçable et supprimable. image : octets ou fichier."""
        if not isinstance(image, (bytes, bytearray)):
            image = Path(image).read_bytes()
        a = self.doc[n].add_stamp_annot(pymupdf.Rect(rect), stamp=bytes(image))
        a.set_info(title="Liasse", subject=sujet)
        a.update()
        self.modifie = True
        return a.xref

    def _annotation(self, page, xref):
        # la page doit rester vivante tant que l'annotation sert (référence faible côté PyMuPDF)
        for a in page.annots() or []:
            if a.xref == xref:
                return a
        raise KeyError(xref)

    def deplacer_annotation(self, n, xref, dx, dy):
        """Déplace un commentaire, un tampon, une image, une forme ou un dessin. Renvoie le nouvel xref."""
        page = self.doc[n]
        a = self._annotation(page, xref)
        genre = a.type[1]
        if genre in ("Ink", "Line"):  # ces annotations sont refaites, décalées (même couleur, même trait)
            couleur = a.colors.get("stroke") or (0, 0, 0)
            epaisseur = a.border.get("width") or 1.5
            if genre == "Ink":
                traits = [[(x + dx, y + dy) for x, y in t] for t in a.vertices]
                page.delete_annot(a)
                nouvel = self.ajouter_dessin(n, traits, couleur, epaisseur)
            else:
                (x0, y0), (x1, y1) = a.vertices[:2]
                fleche = a.line_ends and a.line_ends[1] != pymupdf.PDF_ANNOT_LE_NONE
                page.delete_annot(a)
                nouvel = self.ajouter_forme(n, "fleche" if fleche else "trait", (x0 + dx, y0 + dy),
                                            (x1 + dx, y1 + dy), couleur, epaisseur)
            return nouvel
        r = a.rect
        a.set_rect(pymupdf.Rect(r.x0 + dx, r.y0 + dy, r.x1 + dx, r.y1 + dy))
        a.update()
        self.modifie = True
        return xref

    def redimensionner_annotation(self, n, xref, facteur):
        page = self.doc[n]
        a = self._annotation(page, xref)
        r = a.rect
        a.set_rect(pymupdf.Rect(r.x0, r.y0, r.x0 + r.width * facteur, r.y0 + r.height * facteur))
        a.update()
        self.modifie = True

    # ---------------------------------------------------------------- sommaire, liens, propriétés

    def sommaire(self):
        """[[niveau, titre, page (1 = première)], …]"""
        return self.doc.get_toc(simple=True)

    def ajouter_signet(self, titre, n, niveau=1):
        toc = self.sommaire()
        toc.append([niveau, titre, n + 1])
        if all(e[0] == 1 for e in toc):  # sommaire à plat : signets rangés dans l’ordre des pages
            toc.sort(key=lambda e: e[2])
        self.doc.set_toc(toc)
        self.modifie = True

    def renommer_signet(self, i, titre):
        toc = self.sommaire()
        toc[i][1] = titre
        self.doc.set_toc(toc)
        self.modifie = True

    def supprimer_signet(self, i):
        toc = self.sommaire()
        niveau = toc[i][0]
        del toc[i]
        # les sous-signets remontent d'un niveau (le sommaire reste valide)
        while i < len(toc) and toc[i][0] > niveau:
            toc[i][0] -= 1
            i += 1
        self.doc.set_toc(toc)
        self.modifie = True

    def liens(self, n):
        """[{rect, page (n° de page 0..), uri}] des liens de la page."""
        resultat = []
        for l in self.doc[n].get_links():
            if l.get("kind") == pymupdf.LINK_GOTO and l.get("page", -1) >= 0:
                resultat.append({"rect": pymupdf.Rect(l["from"]), "page": l["page"], "uri": None,
                                 "y": (l.get("to") or pymupdf.Point(0, 0)).y})
            elif l.get("kind") == pymupdf.LINK_URI and l.get("uri"):
                resultat.append({"rect": pymupdf.Rect(l["from"]), "page": None, "uri": l["uri"], "y": 0})
        return resultat

    def proprietes(self):
        meta = self.doc.metadata or {}
        taille = self.chemin.stat().st_size if self.chemin.exists() else 0
        r = self.doc[0].rect if len(self.doc) else pymupdf.Rect(0, 0, 0, 0)
        return {"fichier": str(self.chemin), "taille": taille, "pages": len(self.doc),
                "format_page": f"{r.width / 72 * 25.4:.0f} × {r.height / 72 * 25.4:.0f} mm",
                "version": meta.get("format", ""), "titre": meta.get("title", ""), "auteur": meta.get("author", ""),
                "sujet": meta.get("subject", ""), "mots_cles": meta.get("keywords", ""),
                "createur": meta.get("creator", ""), "producteur": meta.get("producer", ""),
                "creation": meta.get("creationDate", ""), "modification": meta.get("modDate", ""),
                "protege": bool(self.doc.is_encrypted or self.mot_de_passe),
                "formulaire": bool(self.doc.is_form_pdf), "signets": len(self.sommaire())}

    def changer_proprietes(self, titre=None, auteur=None, sujet=None, mots_cles=None):
        meta = dict(self.doc.metadata or {})
        for cle, valeur in (("title", titre), ("author", auteur), ("subject", sujet), ("keywords", mots_cles)):
            if valeur is not None:
                meta[cle] = valeur
        self.doc.set_metadata({k: v for k, v in meta.items() if k not in ("format", "encryption")})
        self.modifie = True

    # ---------------------------------------------------------------- copies : réduite, protégée, images

    def copie_reduite(self, sortie, dpi=150, qualite=75):
        """Copie plus légère (images réduites à `dpi`, compression maximale). Renvoie (taille avant, après)."""
        copie = pymupdf.open("pdf", self.doc.tobytes(garbage=0))
        if copie.needs_pass and self.mot_de_passe:
            copie.authenticate(self.mot_de_passe)
        avant = len(self.doc.tobytes(garbage=3, deflate=True))
        try:
            copie.rewrite_images(dpi_threshold=dpi + 30, dpi_target=dpi, quality=qualite, lossy=True,
                                 lossless=True, bitonal=True, color=True, gray=True, set_to_gray=False)
        except (AttributeError, TypeError):
            pass  # PyMuPDF trop ancien : compression seule
        try:
            copie.subset_fonts()
        except Exception:  # noqa: BLE001
            pass
        copie.save(str(sortie), garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)
        copie.close()
        return avant, Path(sortie).stat().st_size

    def copie_protegee(self, sortie, mot_de_passe, proprietaire=None, impression=True, copie=True):
        """Copie protégée par mot de passe (chiffrement AES 256 bits)."""
        droits = pymupdf.PDF_PERM_ACCESSIBILITY | pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM
        if impression:
            droits |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
        if copie:
            droits |= pymupdf.PDF_PERM_COPY
        self.doc.save(str(sortie), garbage=3, deflate=True, encryption=pymupdf.PDF_ENCRYPT_AES_256,
                      user_pw=mot_de_passe, owner_pw=proprietaire or mot_de_passe + "-proprietaire", permissions=droits)
        return Path(sortie)

    def exporter_images(self, dossier, pages=None, dpi=150, format_="png"):
        """Pages enregistrées en images (PNG ou JPEG). Renvoie la liste des fichiers."""
        dossier = Path(dossier)
        dossier.mkdir(parents=True, exist_ok=True)
        fichiers = []
        for n in (pages if pages is not None else range(len(self.doc))):
            pix = self.doc[n].get_pixmap(dpi=dpi, alpha=False)
            f = dossier / f"{self.chemin.stem}_page{n + 1:03d}.{'jpg' if format_ == 'jpg' else 'png'}"
            if format_ == "jpg":
                pix.save(str(f), jpg_quality=90)
            else:
                pix.save(str(f))
            fichiers.append(f)
        return fichiers

    def extraire(self, pages, sortie):
        nouveau = pymupdf.open()
        for n in pages:
            nouveau.insert_pdf(self.doc, from_page=n, to_page=n)
        nouveau.save(str(sortie), garbage=3, deflate=True)
        nouveau.close()

    def rendre_cherchable(self, progression=None):
        """Pages scannées : texte invisible ajouté sous l'image (sélection, copie et recherche possibles)."""
        n_pages = 0
        scannees = [p.number for p in self.doc if self.est_scannee(p.number)]
        self.prelire_ocr(scannees, progression and (lambda i, t: progression(min(i, t - 1), len(self.doc))))
        for page in self.doc:
            if not self.est_scannee(page.number):
                continue
            if progression:
                progression(page.number, len(self.doc))
            for l in self.lignes_ocr(page.number):
                for x0, y0, x1, y1, mot in l.mots:
                    taille = max(4, (y1 - y0) * 0.85)
                    largeur = pymupdf.get_text_length(mot, fontname="helv", fontsize=taille) or 1
                    page.insert_text((x0, y1 - (y1 - y0) * 0.15), mot, fontname="helv", fontsize=taille,
                                     render_mode=3, morph=(pymupdf.Point(x0, y1),
                                                           pymupdf.Matrix((x1 - x0) / largeur, 1)))
            n_pages += 1
            self._lignes.pop(page.number, None)
        if n_pages:
            self.modifie = True
        return n_pages

    def enregistrer(self, sortie=None):
        """Enregistre (par défaut à la place du fichier ouvert, via un fichier temporaire)."""
        sortie = Path(sortie or self.chemin)
        options = {"garbage": 3, "deflate": True}
        if self.mot_de_passe:  # PDF protégé : l'enregistrement garde le même mot de passe
            options.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=self.mot_de_passe,
                           owner_pw=self.mot_de_passe, permissions=self.doc.permissions)
        if sortie.resolve() == self.chemin.resolve():
            temporaire = sortie.with_name(sortie.stem + ".enregistrement.pdf")
            self.doc.save(str(temporaire), **options)
            self.doc.close()
            os.replace(temporaire, sortie)
            self.doc = pymupdf.open(str(sortie))
            if self.doc.needs_pass and self.mot_de_passe:
                self.doc.authenticate(self.mot_de_passe)
            self.oublier()
        else:
            self.doc.save(str(sortie), **options)
            self.chemin = sortie
        self.modifie = False
        return sortie


# ------------------------------------------------------------------ annuler : un état gardé avant chaque modification

MODIFICATIONS = ("remplacer", "remplacer_bloc", "ecrire_bloc", "deplacer_bloc", "pivoter", "supprimer_page", "deplacer_page", "ajouter_pdf", "copier_page_de",
                 "page_blanche", "fractionner", "inserer_espace", "decaler_suite", "ajouter_champ", "changer_valeur", "modifier_champ",
                 "supprimer_champ", "ajouter_note", "surligner", "texte_libre", "modifier_annotation",
                 "supprimer_annotation", "rendre_cherchable", "marquer_texte", "marquer_selection", "ajouter_dessin", "ajouter_forme",
                 "ajouter_tampon", "ajouter_image", "deplacer_annotation", "redimensionner_annotation",
                 "ajouter_signet", "renommer_signet", "supprimer_signet", "changer_proprietes",
                 "remplacer_partout", "aligner_blocs", "numeroter", "gommer")


def date_pdf(valeur):
    """« D:20261207143000+01'00' » -> « 07/12/2026 14:30 » (texte vide si illisible)."""
    m = re.match(r"D?:?(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?", valeur or "")
    if not m:
        return ""
    a, mo, j, h, mi = m.groups()
    return f"{j}/{mo}/{a}" + (f" {h}:{mi or '00'}" if h else "")


def nom_de_fichier(nom):
    """Nom choisi par l'utilisateur, rendu valable comme nom de fichier (sans « .pdf », sans / \\ : * ? " < > |)."""
    nom = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", (nom or "").strip())
    if nom.lower().endswith(".pdf"):
        nom = nom[:-4]
    return nom.strip(" .")[:150]


POSITIONS_TAMPON = ("bas droite", "bas centre", "bas gauche", "haut droite", "haut centre", "haut gauche")


def ecrire_tampon(page, texte, position="bas droite", taille=9, couleur=(0, 0, 0), marge=22):
    """Écrit une ligne de texte (Helvetica) dans un coin ou au milieu du haut / du bas de la page telle qu'on la
    voit (page pivotée comprise)."""
    texte = texte.replace("–", "-").replace("—", "-")  # tirets longs absents de l'Helvetica du PDF
    vue = page.rect  # page telle qu'affichée
    largeur = pymupdf.Font("helv").text_length(texte, fontsize=taille)
    if "gauche" in position:
        x = vue.x0 + marge
    elif "centre" in position:
        x = (vue.x0 + vue.x1 - largeur) / 2
    else:
        x = vue.x1 - marge - largeur
    y = vue.y0 + marge + taille if position.startswith("haut") else vue.y1 - marge
    point = pymupdf.Point(x, y) * page.derotation_matrix
    page.insert_text(point, texte, fontname="helv", fontsize=taille, color=couleur, rotate=page.rotation)


def couleur_autour(page, rect):
    """Couleur (r, v, b entre 0 et 1) du fond juste autour d'une zone : la plus fréquente sur son pourtour."""
    from collections import Counter
    grand = (pymupdf.Rect(rect) + (-4, -4, 4, 4)) & page.rect
    pix = page.get_pixmap(clip=grand, matrix=pymupdf.Matrix(2, 2), alpha=False, annots=False)
    l, h, n = pix.width, pix.height, pix.n
    s = pix.samples
    bord = [(x, y) for x in range(l) for y in (0, 1, h - 2, h - 1)] + \
           [(x, y) for y in range(h) for x in (0, 1, l - 2, l - 1)]
    compte = Counter(tuple(s[(y * l + x) * n:(y * l + x) * n + 3]) for x, y in bord if 0 <= x < l and 0 <= y < h)
    if not compte:
        return (1, 1, 1)
    r, v, b = compte.most_common(1)[0][0]
    return (r / 255, v / 255, b / 255)


def mots_compares(d, n):
    """Mots d'une page pour la comparaison : [(x0, y0, x1, y1, mot)]."""
    return [m[:5] for m in d.mots(n)]


def comparer(doc_a, doc_b, sortie, titre_a="Avant", titre_b="Après"):
    """PDF de comparaison : les pages de A et de B côte à côte, mots enlevés surlignés en rouge à gauche, mots
    ajoutés en vert à droite (comparaison mot à mot sur tout le document, donc insensible au changement de
    page). Renvoie (mots enlevés, mots ajoutés, pages avec une différence)."""
    import difflib
    mots_a = [(n, m) for n in range(len(doc_a)) for m in mots_compares(doc_a, n)]
    mots_b = [(n, m) for n in range(len(doc_b)) for m in mots_compares(doc_b, n)]
    sm = difflib.SequenceMatcher(None, [m[4] for _n, m in mots_a], [m[4] for _n, m in mots_b], autojunk=False)
    enleves, ajoutes = [], []
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op in ("replace", "delete"):
            enleves += mots_a[a0:a1]
        if op in ("replace", "insert"):
            ajoutes += mots_b[b0:b1]
    nouveau = pymupdf.open()
    pages_diff = set()
    try:
        for k in range(max(len(doc_a), len(doc_b))):
            ra = doc_a.doc[k].rect if k < len(doc_a) else None
            rb = doc_b.doc[k].rect if k < len(doc_b) else None
            l = (ra.width if ra else rb.width) + (rb.width if rb else ra.width) + 30
            h = max(r.height for r in (ra, rb) if r) + 40
            p = nouveau.new_page(width=l, height=h)
            p.draw_rect(p.rect, color=None, fill=(0.93, 0.93, 0.93))
            gauche = pymupdf.Rect(10, 30, 10 + (ra or rb).width, 30 + (ra or rb).height)
            droite_x = gauche.x1 + 10
            for doc, r, cadre, titre in ((doc_a, ra, gauche, titre_a),
                                         (doc_b, rb, None, titre_b)):
                if cadre is None:
                    cadre = pymupdf.Rect(droite_x, 30, droite_x + (rb or ra).width, 30 + (rb or ra).height)
                p.insert_text((cadre.x0, 20), f"{titre} · page {k + 1}" if r else f"{titre} · (pas de page {k + 1})",
                              fontname="helv", fontsize=10, color=(0.2, 0.2, 0.2))
                if r is None:
                    continue
                p.draw_rect(cadre, color=None, fill=(1, 1, 1))
                p.show_pdf_page(cadre, doc.doc, k)
            for liste, cadre, couleur in ((enleves, gauche, (1, 0.25, 0.25)),
                                          (ajoutes, pymupdf.Rect(droite_x, 30, droite_x + 1, 31), (0.2, 0.8, 0.3))):
                for n, m in liste:
                    if n != k:
                        continue
                    pages_diff.add(k)
                    zone = pymupdf.Rect(m[:4]) + (cadre.x0, cadre.y0, cadre.x0, cadre.y0)
                    annot = p.add_highlight_annot(zone)
                    annot.set_colors(stroke=couleur)
                    annot.set_info(content="enlevé" if couleur[0] > 0.5 else "ajouté")
                    annot.update()
        if not len(nouveau):
            nouveau.new_page()
        nouveau.save(str(sortie), garbage=3, deflate=True)
    finally:
        nouveau.close()
    return len(enleves), len(ajoutes), sorted(pages_diff)


def combiner(documents, sortie, signets=True, bordereau=None, position="haut droite"):
    """Un seul PDF fait des documents donnés (DocumentPDF, dans l'ordre, modifications non enregistrées
    comprises). signets : un signet par document (son sommaire rangé dessous). bordereau : titre d'un bordereau de
    pièces mis en tête (une ligne par document, avec un lien vers sa première page), et chaque page tamponnée
    « Pièce n°k – page i/n ». Renvoie le nombre de pages."""
    nouveau = pymupdf.open()
    sommaire = []
    par_page = 26
    tete = -(-len(documents) // par_page) if bordereau else 0  # pages du bordereau
    try:
        if bordereau:
            for _k in range(tete):
                nouveau.new_page(width=595, height=842)
            if signets:
                sommaire.append([1, bordereau, 1])
        for numero, d in enumerate(documents, start=1):
            debut = len(nouveau)
            nouveau.insert_pdf(d.doc)
            if bordereau:
                for i in range(len(d)):
                    ecrire_tampon(nouveau[debut + i], f"Pièce n°{numero} - page {i + 1}/{len(d)}", position, 9,
                                  (0.1, 0.1, 0.5))
            if signets:
                sommaire.append([1, f"Pièce n°{numero} - {d.titre}" if bordereau else d.titre, debut + 1])
                sommaire += [[niveau + 1, titre, page + debut] for niveau, titre, page, *_ in d.sommaire()
                             if page >= 1]
            else:
                sommaire += [[niveau, titre, page + debut] for niveau, titre, page, *_ in d.sommaire() if page >= 1]
        if bordereau:
            _ecrire_bordereau(nouveau, documents, bordereau, tete, par_page)
        if sommaire:
            nouveau.set_toc(sommaire)
        nouveau.save(str(sortie), garbage=3, deflate=True)
        return len(nouveau)
    finally:
        nouveau.close()


def _ecrire_bordereau(nouveau, documents, titre, tete, par_page):
    """Pages du bordereau : n° de pièce, intitulé (le nom du document), pages ; chaque ligne mène à la pièce."""
    import datetime
    debut = tete
    lignes = []
    for numero, d in enumerate(documents, start=1):
        lignes.append((numero, d.titre, debut, len(d)))
        debut += len(d)
    for k in range(tete):
        p = nouveau[k]
        y = 70
        if k == 0:
            p.insert_text((60, y), titre, fontname="hebo", fontsize=16)
            p.insert_text((60, y + 18), f"{len(documents)} pièce(s) - établi le "
                                        f"{datetime.date.today().strftime('%d/%m/%Y')}", fontname="helv",
                          fontsize=9, color=(0.35, 0.35, 0.35))
            y += 46
        p.insert_text((60, y), "N°", fontname="hebo", fontsize=10)
        p.insert_text((100, y), "Pièce", fontname="hebo", fontsize=10)
        p.insert_text((470, y), "Pages", fontname="hebo", fontsize=10)
        p.draw_line((60, y + 5), (535, y + 5), color=(0.3, 0.3, 0.3), width=0.8)
        y += 24
        for numero, nom, premiere, n in lignes[k * par_page:(k + 1) * par_page]:
            intitule = nom
            while pymupdf.Font("helv").text_length(intitule, fontsize=10) > 355 and len(intitule) > 4:
                intitule = intitule.rstrip("…")[:-1] + "…"
            p.insert_text((60, y), str(numero), fontname="helv", fontsize=10)
            p.insert_text((100, y), intitule, fontname="helv", fontsize=10, color=(0.05, 0.2, 0.6))
            p.insert_text((470, y), f"{premiere + 1}" + (f" à {premiere + n}" if n > 1 else ""), fontname="helv",
                          fontsize=10)
            p.insert_link({"kind": pymupdf.LINK_GOTO, "page": premiere, "from": pymupdf.Rect(56, y - 12, 540, y + 5),
                           "to": pymupdf.Point(0, 0)})
            p.draw_line((60, y + 7), (535, y + 7), color=(0.85, 0.85, 0.85), width=0.5)
            y += 26


def decoupage(n_pages, mode, valeur=None, sommaire=None):
    """Parties d'un PDF de n_pages pages, [(première, dernière)] (numérotées depuis 0).
    mode « tranches » : valeur pages par partie ; « avant » : valeur = pages (1 = première) où commence une
    nouvelle partie ; « pages » : une page par partie ; « signets » : une partie par signet de premier niveau."""
    if n_pages <= 0:
        return []
    if mode == "pages":
        debuts = list(range(n_pages))
    elif mode == "tranches":
        pas = max(1, int(valeur or 1))
        debuts = list(range(0, n_pages, pas))
    elif mode == "avant":
        debuts = sorted({0} | {int(p) - 1 for p in (valeur or []) if 1 < int(p) <= n_pages})
    elif mode == "signets":
        debuts = sorted({0} | {page - 1 for niveau, _t, page, *_ in (sommaire or []) if niveau == 1
                               and 1 <= page <= n_pages})
    else:
        raise ValueError(f"découpage inconnu : {mode}")
    return [(d, (debuts[k + 1] - 1) if k + 1 < len(debuts) else n_pages - 1) for k, d in enumerate(debuts)]


def noms_parties(base, parties, mode=None, sommaire=None):
    """Noms des fichiers d'un découpage : « base - 1 », « base - 2 »… ; par signet, le titre du signet."""
    titres = {}
    if mode == "signets":
        for niveau, titre, page, *_ in sommaire or []:
            if niveau == 1:
                titres.setdefault(page - 1, nom_de_fichier(titre))
    noms, vus = [], set()
    for k, (debut, _fin) in enumerate(parties):
        nom = titres.get(debut) or f"{base} - {k + 1}"
        unique, j = nom, 2
        while unique.lower() in vus:
            unique = f"{nom} ({j})"
            j += 1
        vus.add(unique.lower())
        noms.append(unique)
    return noms


def pages_tapees(texte):
    """« 3, 7-9 ; 12 » -> [3, 7, 8, 9, 12] (ValueError si illisible)."""
    pages = []
    for morceau in re.split(r"[,;\s]+", (texte or "").strip()):
        if not morceau:
            continue
        a, _, b = morceau.partition("-")
        pages += list(range(int(a), int(b or a) + 1))
    return pages


def _avec_instantane(fonction):
    import functools

    @functools.wraps(fonction)
    def modification(self, *args, **kwargs):
        if self._profondeur:
            return fonction(self, *args, **kwargs)
        self.instantane()
        self._profondeur += 1
        try:
            return fonction(self, *args, **kwargs)
        except Exception:
            self._annuler.pop()  # rien n'a changé : pas d'étape à annuler
            raise
        finally:
            self._profondeur -= 1
    return modification


for _nom in MODIFICATIONS:
    setattr(DocumentPDF, _nom, _avec_instantane(getattr(DocumentPDF, _nom)))
