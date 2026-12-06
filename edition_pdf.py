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
from pathlib import Path

import pymupdf

from ecriture_scan import (BanqueGlyphes, ajuster_taille, couleurs_fond_encre, effacer,
                           police_ressemblante, qualite_jpeg, reecrire_ligne)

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


def police_standard(famille, flags=0, gras=False, italique=False):
    """Police standard PDF de même style (toujours disponible)."""
    serif = bool(flags & 4) or any(m in famille for m in ("times", "serif", "garamond", "georgia", "cambria",
                                                          "roman", "book", "minion", "palatino"))
    mono = bool(flags & 8) or any(m in famille for m in ("courier", "mono", "consol"))
    base = "co" if mono else "ti" if serif else "he"
    return base + ("bi" if gras and italique else "bo" if gras else "it" if italique else "ro" if serif else
                   "lv" if base == "he" else "ur")


# ------------------------------------------------------------------ document

# confusions classiques de l'OCR en français (le chiffre 1 lu comme un l)
CORRECTIONS_OCR = {"ler": "1er", "lère": "1ère", "lre": "1re", "ler.": "1er.", "ler,": "1er,"}


class Ligne:
    """Un morceau de texte modifiable : un « span » d'une page numérique (même police) ou une ligne OCR."""

    def __init__(self, page, rect, texte, police="", taille=11.0, couleur=(0, 0, 0), flags=0, origine=None,
                 scan=False, mots=None):
        self.page, self.rect, self.texte = page, pymupdf.Rect(rect), texte
        self.police, self.taille, self.couleur, self.flags = police, taille, couleur, flags
        self.origine = origine or (self.rect.x0, self.rect.y1 - self.rect.height * 0.2)
        self.scan, self.mots = scan, mots or []


class DocumentPDF:
    def __init__(self, chemin):
        self.chemin = Path(chemin)
        self.doc = pymupdf.open(str(self.chemin))
        if self.doc.needs_pass:
            raise ValueError("PDF protégé par un mot de passe")
        self.modifie = False
        self.ocr = {}  # n° de page -> [Ligne] lues par OCR (pages scannées)
        self._scans, self._lignes = {}, {}  # mémoires (la souris interroge souvent la même page)
        self._banques = {}  # n° de page -> lettres découpées dans le scan (pour les recopier)

    def oublier(self, n=None):
        """Les mémoires de la page n (ou de tout le document) ne sont plus valables."""
        if n is None:
            self._scans.clear(); self._lignes.clear(); self.ocr.clear(); self._banques.clear()  # noqa: E702
        else:
            self._scans.pop(n, None); self._lignes.pop(n, None); self.ocr.pop(n, None)  # noqa: E702
            self._banques.pop(n, None)

    def __len__(self):
        return len(self.doc)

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
                    resultat.append(Ligne(n, s["bbox"], s["text"], s["font"], s["size"], couleur, s["flags"],
                                          s["origin"]))
        self._lignes[n] = resultat
        return resultat

    def lignes_ocr(self, n):
        if n not in self.ocr:
            import anonymiser as A
            page = self.doc[n]
            image = A.rendu(page)
            mots_lus = A.mots_ocr(image)
            # petits caractères (moins de ~9 pt) : relus à plus haute résolution, l'OCR s'y trompe moins
            hauteurs = sorted(m[3] - m[1] for m in mots_lus if len(m[4]) > 2)
            if hauteurs and hauteurs[len(hauteurs) // 2] < 26:
                image = A.rendu(page, 450)
                mots_lus = A.mots_ocr(image)
            k = page.rect.width / image.width
            par_ligne = {}
            for x0, y0, x1, y1, mot, ligne in mots_lus:
                mot = CORRECTIONS_OCR.get(mot, mot)
                par_ligne.setdefault(ligne, []).append((x0 * k, y0 * k, x1 * k, y1 * k, mot))
            lignes = []
            for mots in par_ligne.values():
                mots.sort(key=lambda m: m[0])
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
            tampon = fichier.read_bytes()
            police = pymupdf.Font(fontbuffer=tampon)
            if all(c.isspace() or police.has_glyph(ord(c)) for c in texte):
                return f"S{_cle(fichier.stem)[:20]}", tampon, (
                    f"police « {fichier.stem} » de l’ordinateur (la police intégrée ne contient pas tous les "
                    "caractères)" if _cle(fichier.stem).startswith(famille) else
                    f"police équivalente « {fichier.stem} » (même dessin, même largeur)")
        # 3. police standard de même style
        standard = police_standard(famille, ligne.flags, gras, italique)
        return standard, None, "police standard la plus proche (la police d’origine n’est pas disponible)"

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

    def _remplacer_scan(self, ligne, nouveau, apercu=False, scan=None):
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
            explication = reecrire_ligne(image, boite, mots, nouveau, banque, cible, fond, encre)
            if explication is None:
                return (morceau, morceau, "texte inchangé") if apercu else "texte inchangé"
        else:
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
        rgb = image.convert("RGB")
        self.doc.update_stream(xref, rgb.tobytes(), compress=True)
        for cle, valeur in (("Width", str(rgb.width)), ("Height", str(rgb.height)), ("ColorSpace", "/DeviceRGB"),
                            ("BitsPerComponent", "8"), ("Filter", "/FlateDecode"), ("DecodeParms", "null"),
                            ("Decode", "null"), ("SMask", "null"), ("Mask", "null"), ("ImageMask", "null"),
                            ("AnonymiseurJPEG", str(qualite) if qualite else "null")):
            self.doc.xref_set_key(xref, cle, valeur)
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
            else:
                continue
            liste.append({"nom": w.field_name, "page": page, "rect": pymupdf.Rect(w.rect), "genre": genre,
                          "valeur": valeur, "formule": (w.field_label or "") if genre == "formule" else ""})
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

    def _widget(self, nom):
        for page in self.doc:
            for w in page.widgets() or []:
                if w.field_name.upper() == nom.upper():
                    return page, w
        raise KeyError(nom)

    def changer_valeur(self, nom, valeur):
        """Valeur tapée dans une cellule, ou case cochée (True / False) ; les formules sont recalculées."""
        _page, w = self._widget(nom)
        w.field_value = bool(valeur) if w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX else str(valeur)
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

    def ajouter_note(self, n, x, y, texte, auteur="Anonymiseur"):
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

    def extraire(self, pages, sortie):
        nouveau = pymupdf.open()
        for n in pages:
            nouveau.insert_pdf(self.doc, from_page=n, to_page=n)
        nouveau.save(str(sortie), garbage=3, deflate=True)
        nouveau.close()

    def rendre_cherchable(self, progression=None):
        """Pages scannées : texte invisible ajouté sous l'image (sélection, copie et recherche possibles)."""
        n_pages = 0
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
        if sortie.resolve() == self.chemin.resolve():
            temporaire = sortie.with_name(sortie.stem + ".enregistrement.pdf")
            self.doc.save(str(temporaire), garbage=3, deflate=True)
            self.doc.close()
            os.replace(temporaire, sortie)
            self.doc = pymupdf.open(str(sortie))
            self.oublier()
        else:
            self.doc.save(str(sortie), garbage=3, deflate=True)
            self.chemin = sortie
        self.modifie = False
        return sortie
