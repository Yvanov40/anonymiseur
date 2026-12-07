"""Écrire dans un scan avec l'écriture même du document.

Une page scannée n'a pas de texte : seulement une image. Pour y changer un mot sans que cela se voie :
  1. les lettres de la page sont découpées une à une (OCR caractère par caractère) avec leur position par
     rapport à la ligne d'écriture (suivie même si la page est un peu de travers) ;
  2. un mot nouveau est écrit avec ces vraies lettres (même encre, même usure, mêmes défauts) ;
  3. une lettre absente de la page est d'abord RECONSTRUITE à partir des vraies lettres quand c'est possible
     (« p » = « d » retourné, « b » = « d » en miroir, « é » = « e » + l'accent d'un « à »…), contrôlée contre
     le dessin de la police ;
  4. sinon elle est dessinée dans la police de l'ordinateur la plus ressemblante, puis abîmée comme la page :
     flou du scanner, épaisseur du trait, grain de l'encre et compression JPEG mesurés sur les vraies lettres ;
  5. l'espacement entre les lettres suit le dessin de la police (« rt » n'est pas espacé comme « oo »), calé
     sur les écarts mesurés dans la page.
"""
import math
import random
import statistics
from pathlib import Path

DESCENDANTES = set("gjpqyç,;")
PETITES = set("acemnorsuvwxz")
# lettres reconstruites à partir d'autres lettres de la page
ROTATION = {"n": "u", "u": "n", "d": "p", "p": "d", "b": "q", "q": "b", "6": "9", "9": "6", "s": "s", "z": "z",
            "N": "N", "S": "S", "Z": "Z", "o": "o", "x": "x", "H": "H", "O": "O", "X": "X"}
MIROIR = {"b": "d", "d": "b", "p": "q", "q": "p"}                 # gauche-droite
RENVERSE = {"b": "p", "p": "b", "d": "q", "q": "d", "M": "W", "W": "M"}  # haut-bas
VOISINES = {"I": "l", "l": "I", "|": "l", "O": "0", "0": "O"}       # même dessin dans beaucoup de polices
ACCENTS = {"é": ("e", "aigu"), "è": ("e", "grave"), "ê": ("e", "circ"), "ë": ("e", "trema"),
           "à": ("a", "grave"), "â": ("a", "circ"), "ä": ("a", "trema"), "ù": ("u", "grave"),
           "û": ("u", "circ"), "ü": ("u", "trema"), "î": ("ı", "circ"), "ï": ("ı", "trema"),
           "ô": ("o", "circ"), "ö": ("o", "trema"), "ÿ": ("y", "trema"),
           "É": ("E", "aigu"), "È": ("E", "grave"), "Ê": ("E", "circ"), "À": ("A", "grave")}
CEDILLES = {"ç": "c", "Ç": "C"}
SURECH = 4  # suréchantillonnage des lettres dessinées (position au quart de pixel)


# ------------------------------------------------------------------ couleurs, polices

def couleurs_fond_encre(image):
    """(couleur du fond, couleur de l'encre) d'un morceau d'image contenant du texte."""
    pixels = sorted(image.convert("RGB").getdata(), key=lambda p: sum(p))
    n = len(pixels)
    fond = pixels[int(n * 0.75)] if n else (255, 255, 255)
    encre = pixels[int(n * 0.03)] if n else (0, 0, 0)
    return tuple(fond), tuple(encre)


def candidates_polices():
    """Polices de l'ordinateur comparées au texte d'un scan (familles courantes des courriers)."""
    from edition_pdf import police_systeme
    resultat = []
    for famille in ("arial", "timesnewroman", "calibri", "couriernew", "cambria", "georgia", "verdana",
                    "garamond", "dejavusans", "dejavuserif"):
        for gras in (False, True):
            f = police_systeme(famille, gras)
            if f and f not in resultat:
                resultat.append(f)
    return resultat


EXCLUES = ("emoji", "symbol", "wingding", "webding", "dingbat", "marlett", "mtextra", "holomdl", "segmdl",
           "icons", "awesome", "math", "braille", "ipa", "noto", "kacst", "lohit", "tlwg", "samyak", "kalimati")


def toutes_polices(limite=600):
    """Toutes les polices de l'ordinateur utilisables pour du texte latin (sans symboles ni émojis)."""
    from edition_pdf import index_polices
    resultat = list(candidates_polices())
    for cle, f in sorted(index_polices().items()):
        if len(resultat) >= limite:
            break
        if f in resultat or any(e in cle for e in EXCLUES):
            continue
        resultat.append(f)
    return resultat


def _police(fichier, taille):
    from PIL import ImageFont
    taille = max(1, int(round(taille)))
    return ImageFont.truetype(str(fichier), taille) if fichier else ImageFont.load_default(size=taille)


def _rendu_texte(police_fichier, texte, hauteur):
    from PIL import Image, ImageDraw
    police = _police(police_fichier, ajuster_taille(police_fichier, texte, hauteur))
    g, h, d, b = police.getbbox(texte)
    image = Image.new("L", (max(1, d - g + 4), max(1, b - h + 4)), 255)
    ImageDraw.Draw(image).text((2 - g, 2 - h), texte, font=police, fill=0)
    return image


def ajuster_taille(police_fichier, texte, hauteur):
    """Taille de police pour que le texte ait la même hauteur que dans le scan."""
    if not police_fichier:
        return max(6, int(hauteur))
    taille = max(6, int(hauteur))
    for _ in range(3):
        _, h, _, b = _police(police_fichier, taille).getbbox(texte or "Ag")
        if b - h <= 0:
            break
        taille = max(6, int(taille * hauteur / (b - h)))
    return taille


def _binaire(image, seuil=140):
    return image.convert("L").point(lambda v: 0 if v < seuil else 255)


def _encre(image):
    """Image binaire recadrée sur l'encre, et proportion d'encre."""
    from PIL import ImageOps
    b = _binaire(image)
    boite = ImageOps.invert(b).getbbox()
    if boite:
        b = b.crop(boite)
    total = max(1, b.width * b.height)
    return b, sum(1 for v in b.getdata() if v == 0) / total


def police_ressemblante(morceau, texte, encre=(0, 0, 0)):
    """(fichier de police, explication) : la police de l'ordinateur dont le dessin ressemble le plus au texte
    du scan. Le texte lu par OCR est redessiné dans chaque police et comparé au morceau d'image : largeur du
    texte à hauteur égale, épaisseur du trait (le gras) et forme des lettres à petite échelle."""
    from PIL import ImageChops, ImageOps
    candidates = candidates_polices()
    if not candidates or not texte.strip():
        return (candidates[0] if candidates else None), "police par défaut"
    original, encre_o = _encre(ImageOps.autocontrast(morceau.convert("L")))
    rapport_o = original.width / max(1, original.height)
    petite = (240, 24)
    forme_o = original.resize(petite)
    meilleure, score_min = candidates[0], None
    for f in candidates:
        try:
            essai, encre_e = _encre(_rendu_texte(f, texte, original.height))
        except Exception:  # noqa: BLE001
            continue
        largeur = abs(essai.width / max(1, essai.height) - rapport_o) / rapport_o
        forme = sum(1 for v in ImageChops.difference(essai.resize(petite), forme_o).getdata() if v > 100) / (240 * 24)
        score = 3 * largeur + 2 * abs(encre_e - encre_o) / max(encre_o, 0.01) * 0.5 + forme
        if score_min is None or score < score_min:
            meilleure, score_min = f, score
    return meilleure, f"police la plus ressemblante de l’ordinateur : « {Path(meilleure).stem} »"


# ------------------------------------------------------------------ dessin d'une police (mesures)

class Metrique:
    """Mesures d'une police dessinée en grand (EM pixels par em) : boîte d'encre réelle de chaque lettre
    (par rapport à l'origine sur la ligne d'écriture), avance, crénage."""
    EM = 400

    def __init__(self, fichier):
        self.fichier = fichier
        self.p = _police(fichier, self.EM)
        self._boites, self._centres, self._centres_y, self._masses = {}, {}, {}, {}

    def boite(self, c):
        """(gauche, haut, droite, bas) de l'encre de « c », origine sur la ligne d'écriture (haut < 0)."""
        if c not in self._boites:
            import numpy as np
            from PIL import Image, ImageDraw
            m = self.EM
            calque = Image.new("L", (3 * m, 3 * m), 0)
            ImageDraw.Draw(calque).text((m, 2 * m), c, font=self.p, fill=255, anchor="ls")
            b = calque.point(lambda v: 255 if v > 127 else 0).getbbox()
            self._boites[c] = (b[0] - m, b[1] - 2 * m, b[2] - m, b[3] - 2 * m) if b else (0, 0, 0, 0)
            a = np.asarray(calque, dtype=np.float64)
            total = a.sum()
            self._masses[c] = float(total) / 255
            self._centres_y[c] = float((a.sum(axis=1) * np.arange(a.shape[0])).sum() / total) + 0.5 - 2 * m if total \
                else (self._boites[c][1] + self._boites[c][3]) / 2
            self._centres[c] = float((a.sum(axis=0) * np.arange(a.shape[1])).sum() / total) + 0.5 - m if total else \
                (self._boites[c][0] + self._boites[c][2]) / 2
        return self._boites[c]

    def centre(self, c):
        """Centre de gravité de l'encre de « c » (abscisse par rapport à l'origine)."""
        self.boite(c)
        return self._centres[c]

    def centre_y(self, c):
        """Hauteur du centre de gravité de l'encre de « c » par rapport à la ligne d'écriture (négative : au-dessus)."""
        self.boite(c)
        return self._centres_y[c]

    def masse(self, c):
        """Quantité d'encre de « c » (pixels pleins à la taille EM)."""
        self.boite(c)
        return self._masses[c]

    def avance(self, c):
        return self.p.getlength(c)

    def crenage(self, a, b):
        try:
            return self.p.getlength(a + b) - self.p.getlength(a) - self.p.getlength(b)
        except Exception:  # noqa: BLE001
            return 0.0

    def ecart(self, a, b):
        """Blanc entre l'encre de « a » et celle de « b » qui la suit dans un mot (unités EM)."""
        return self.avance(a) - self.boite(a)[2] + self.crenage(a, b) + self.boite(b)[0]

    def ecart_mot(self, a, b):
        """Blanc entre la dernière lettre d'un mot et la première du suivant (unités EM)."""
        return self.avance(a) - self.boite(a)[2] + self.avance(" ") + self.boite(b)[0]


def _centres_police(fichier, lettres, em=120):
    """(police, {lettre: centre de gravité de son encre par rapport à l'origine}) : mesure rapide, petite taille."""
    import numpy as np
    from PIL import Image, ImageDraw
    police = _police(fichier, em)
    centres = {}
    for c in lettres:
        try:
            b = police.getbbox(c, anchor="ls")
        except Exception:  # noqa: BLE001 — lettre absente de la police
            continue
        if b[2] <= b[0] or b[3] <= b[1]:
            continue
        calque = Image.new("L", (b[2] - b[0] + 2, b[3] - b[1] + 2), 0)
        ImageDraw.Draw(calque).text((1 - b[0], 1 - b[1]), c, font=police, fill=255, anchor="ls")
        a = np.asarray(calque, dtype=np.float64)
        total = a.sum()
        if total:
            centres[c] = float((a.sum(axis=0) * np.arange(a.shape[1])).sum() / total) + 0.5 + b[0] - 1
    return police, centres


def ecart_espacement(fichier, paires):
    """Écart typique (pixels) entre les distances mesurées entre centres de lettres voisines de la page et celles
    que donnerait la police « fichier » (à la meilleure échelle) : petit quand la police a les mêmes avances que
    celle du document (Arial pour un document en Helvetica, Times New Roman pour du Times…)."""
    import numpy as np
    police, centres = _centres_police(fichier, {a for a, _b, _d in paires} | {b for _a, b, _d in paires})
    ecarts = []
    for crenage in (False, True):  # le logiciel qui a produit le document appliquait-il le crénage ?
        points = []
        for a, b, d in paires:
            if a in centres and b in centres:
                avance = police.getlength(a + b) - police.getlength(b) if crenage else police.getlength(a)
                f = avance + centres[b] - centres[a]
                if f > 0:
                    points.append((d, f))
        if len(points) < 10:
            return None
        mesure = np.array([p[0] for p in points])
        prevue = np.array([p[1] for p in points])
        gardes = np.ones(len(points), dtype=bool)
        for _ in range(3):
            echelle = (mesure[gardes] * prevue[gardes]).sum() / (prevue[gardes] ** 2).sum()
            decalage = np.median(mesure[gardes] - echelle * prevue[gardes])
            residus = np.abs(mesure - echelle * prevue - decalage)
            gardes = residus < 3 * np.median(residus) + 0.3
        ecarts.append(float(np.median(residus)))
    return min(ecarts)


def _moindres_carres(points):
    """(pente, ordonnée) de y = pente·x + ordonnée, robuste (un second passage écarte les points aberrants)."""
    def ajuste(pts):
        n = len(pts)
        mx = sum(p[0] for p in pts) / n
        my = sum(p[1] for p in pts) / n
        vx = sum((p[0] - mx) ** 2 for p in pts)
        if vx < 1e-9:
            return (my / mx if mx else 1.0), 0.0
        b = sum((p[0] - mx) * (p[1] - my) for p in pts) / vx
        return b, my - b * mx
    pente, ordonnee = ajuste(points)
    if len(points) >= 8:
        residus = [abs(y - pente * x - ordonnee) for x, y in points]
        limite = max(1.0, 2.5 * statistics.median(residus))
        gardes = [p for p, r in zip(points, residus) if r <= limite]
        if len(gardes) >= 5:
            pente, ordonnee = ajuste(gardes)
    return pente, ordonnee


def fusionner_lignes(groupes):
    """Morceaux d'une même ligne de texte recollés. Sur une photo (page inclinée, bombée) ou un scan de travers,
    l'OCR coupe souvent une ligne en deux ou trois morceaux côte à côte : modifier le texte n'en montrerait qu'une
    partie, et les mots réécrits s'aligneraient mal. groupes : listes de mots (x0, y0, x1, y1, texte, ...)."""
    import statistics
    groupes = [sorted(g, key=lambda m: m[0]) for g in groupes if g]
    while True:
        meilleur = None
        for i, a in enumerate(groupes):
            for j, b in enumerate(groupes):
                if i == j:
                    continue
                h = statistics.median([m[3] - m[1] for m in a + b])
                fin, debut = a[-1], b[0]
                ecart = debut[0] - fin[2]
                if not (-0.4 * h <= ecart <= 3 * h) or b[-1][2] <= a[-1][2] or b[0][0] <= a[0][0]:
                    continue
                if abs((fin[1] + fin[3]) / 2 - (debut[1] + debut[3]) / 2) > 0.45 * h:
                    continue
                if abs(fin[3] - debut[3]) > 0.6 * h and abs(fin[1] - debut[1]) > 0.6 * h:
                    continue
                cout = abs(ecart) + abs((fin[1] + fin[3]) / 2 - (debut[1] + debut[3]) / 2)
                if meilleur is None or cout < meilleur[0]:
                    meilleur = (cout, i, j)
        if meilleur is None:
            return groupes
        _, i, j = meilleur
        groupes[i] = sorted(groupes[i] + groupes[j], key=lambda m: m[0])
        del groupes[j]


def _droite(points):
    """Droite des moindres carrés y = a + b·x (ligne d'écriture d'un scan un peu de travers)."""
    n = len(points)
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    vx = sum((p[0] - mx) ** 2 for p in points)
    if n < 4 or vx < 1:
        return statistics.median(p[1] for p in points), 0.0
    b = sum((p[0] - mx) * (p[1] - my) for p in points) / vx
    b = max(-0.05, min(0.05, b))  # 3° au plus
    a = statistics.median(p[1] - b * p[0] for p in points)  # point d'appui robuste
    return a, b


def effacer(image, boite, fond, encre):
    """Efface une zone d'un scan avec le vrai fond voisin (grain du papier gardé) quand c'est possible."""
    x0, y0, x1, y1 = (int(v) for v in boite)
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(image.width, x1), min(image.height, y1)
    if x1 <= x0 or y1 <= y0:
        return
    h = y1 - y0
    seuil = (sum(fond) / 3 + sum(encre) / 3) / 2 + (sum(fond) / 3 - sum(encre) / 3) * 0.25
    # seuls l'encre et son halo sont effacés : le papier entre les lettres garde son grain d'origine
    from PIL import ImageFilter
    limite = sum(fond) / 3 - (sum(fond) / 3 - sum(encre) / 3) * 0.12
    masque = image.crop((x0, y0, x1, y1)).convert("L").point(lambda v: 255 if v < limite else 0)
    masque = masque.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(0.8))
    for sy in (y0 - h - 1, y1 + 1):  # bande juste au-dessus, sinon juste au-dessous (interligne)
        if sy < 0 or sy + h > image.height:
            continue
        bande = image.crop((x0, sy, x1, sy + h))
        if min(bande.convert("L").getdata()) >= seuil:
            image.paste(bande, (x0, y0), masque)
            return
    # lignes serrées : pas d'interligne propre ; le papier est reconstitué sur place (encre retirée par
    # fermeture morphologique), ce qui garde les variations d'éclairage d'une photo au lieu d'une tache unie
    k = max(5, (h // 2) | 1)
    m = k
    zone = (max(0, x0 - m), max(0, y0 - m), min(image.width, x1 + m), min(image.height, y1 + m))
    papier = image.crop(zone).filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k)) \
        .filter(ImageFilter.BoxBlur(2))
    import numpy as np
    clair = np.asarray(papier.convert("L"), dtype=np.float32)
    if float(np.percentile(clair, 95) - np.percentile(clair, 5)) < 14:  # papier presque uniforme (scan) : couleur du fond
        from PIL import Image
        image.paste(Image.new(image.mode, (x1 - x0, h), fond if image.mode == "RGB" else sum(fond) // 3), (x0, y0),
                    masque)
        return
    papier = papier.crop((x0 - zone[0], y0 - zone[1], x0 - zone[0] + (x1 - x0), y0 - zone[1] + h))
    image.paste(papier, (x0, y0), masque)


def qualite_jpeg(flux):
    """Qualité JPEG (1-100) estimée d'après les tables de quantification, ou None si ce n'est pas un JPEG."""
    import io
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(flux))
        if im.format != "JPEG" or not getattr(im, "quantization", None):
            return None
        table = im.quantization[0]
    except Exception:  # noqa: BLE001
        return None
    reference = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
                 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113,
                 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]
    echelle = 100 * sum(table) / sum(reference)
    qualite = (200 - echelle) / 2 if echelle <= 100 else 5000 / echelle
    return int(max(5, min(98, round(qualite))))


# ------------------------------------------------------------------ lettres recopiées d'un scan

def centre_encre(gris, boite):
    """(x, y) du centre de gravité de l'encre dans la boîte (pixels de l'image, au centième de pixel près) : bien
    plus précis que le milieu de la boîte de l'OCR, arrondie au pixel."""
    import numpy as np
    x0, y0, x1, y1 = (int(v) for v in boite)
    a = np.asarray(gris.crop((max(0, x0 - 2), max(0, y0 - 2), min(gris.width, x1 + 2), min(gris.height, y1 + 2))),
                   dtype=np.float32)
    milieu = ((x0 + x1) / 2, (y0 + y1) / 2)
    if a.size == 0:
        return milieu
    papier = float(np.percentile(a, 90))
    ox, oy = x0 - max(0, x0 - 2), y0 - max(0, y0 - 2)
    w = np.clip(papier - a, 0, None)[oy:oy + (y1 - y0), ox:ox + (x1 - x0)]
    total = float(w.sum())
    if total <= 0:
        return milieu
    return (x0 + 0.5 + float((w.sum(axis=0) * np.arange(w.shape[1])).sum()) / total,
            y0 + 0.5 + float((w.sum(axis=1) * np.arange(w.shape[0])).sum()) / total)


def decaler(morceau, x, y, remplissage):
    """Morceau d'image à poser en (x, y) au centième de pixel près : (morceau décalé de la partie fractionnaire
    par interpolation bicubique, position entière où le coller)."""
    from PIL import Image
    gx, gy = math.floor(x), math.floor(y)
    fx, fy = x - gx, y - gy
    if fx < 0.02 and fy < 0.02:
        return morceau, (gx, gy)
    if morceau.mode == "L" and isinstance(remplissage, tuple):
        remplissage = sum(remplissage) // len(remplissage)
    taille = (morceau.width + 1, morceau.height + 1)
    return morceau.transform(taille, Image.AFFINE, (1, 0, -fx, 0, 1, -fy), resample=Image.BICUBIC,
                             fillcolor=remplissage), (gx, gy)


def _decouper(gris, boite, mot):
    """Lettres d'un mot découpées d'après les colonnes sans encre : [(c, x0, y0, x1, y1)] ou None si le
    nombre de morceaux ne correspond pas au nombre de lettres (lettres collées)."""
    x0, y0, x1, y1 = boite
    if len(mot) == 0 or x1 - x0 < 2 or y1 - y0 < 2:
        return None
    morceau = gris.crop((x0, y0, x1, y1))
    mini, maxi = morceau.getextrema()
    if maxi - mini < 40:
        return None
    seuil = (mini + maxi) / 2
    largeur, hauteur = morceau.size
    px = morceau.load()
    colonnes = [any(px[x, y] < seuil for y in range(hauteur)) for x in range(largeur)]
    segments, debut = [], None
    for x, encre in enumerate(colonnes + [False]):
        if encre and debut is None:
            debut = x
        elif not encre and debut is not None:
            segments.append((debut, x))
            debut = None
    # i, j, accents : petits morceaux séparés au-dessus d'une lettre -> déjà dans la même colonne
    if len(segments) != len(mot):
        return None
    resultat = []
    for c, (a, b) in zip(mot, segments):
        lignes = [y for y in range(hauteur) if any(px[x, y] < seuil for x in range(a, b))]
        resultat.append((c, x0 + a, y0 + lignes[0], x0 + b, y0 + lignes[-1] + 1))
    return resultat


class BanqueGlyphes:
    """Les lettres d'une page scannée, découpées une à une avec leur position par rapport à la ligne
    d'écriture, et le « modèle » de l'écriture de la page (taille, espacement, flou, épaisseur, encre) pour
    écrire un texte nouveau qui ne se distingue pas du reste."""

    def __init__(self, image, qualite=None):
        import anonymiser as A
        pt, langue = A.tesseract()
        gris = image.convert("L")
        h_img = gris.height
        self.qualite_jpeg = qualite
        boites = []
        for ligne in pt.image_to_boxes(gris, lang=langue, config="--psm 3").splitlines():
            morceaux = ligne.split(" ")
            if len(morceaux) >= 5 and morceaux[0].strip():
                c = morceaux[0]
                x0, y0, x1, y1 = (int(v) for v in morceaux[1:5])
                boites.append((c, x0, h_img - y1, x1, h_img - y0))
        donnees = pt.image_to_data(gris, lang=langue, config="--psm 3", output_type=pt.Output.DICT)
        self.lignes = []  # {rect, base0, pente, xh, cap, ecart, espace}
        self._valides, self._police, self._modeles, self._derivees = {}, None, {}, {}
        self.glyphes = {}  # lettre -> [(image, haut, bas, largeur, n° de ligne)] (haut/bas : par rapport à la base)
        self.mots = []     # [(x0, y0, x1, y1, mot, [(c, x0, y0, x1, y1)], n° de ligne)] mots bien découpés
        # (a, b, blanc mesuré en pixels, n° de ligne, distance entre les centres) : lettres voisines dans un mot
        self.paires = []
        self.paires_mots = []  # même chose pour la dernière lettre d'un mot et la première du mot suivant
        self.centres = {}  # boîte (x0, y0, x1, y1) d'une lettre -> centre de gravité de son encre
        par_ligne = {}
        for i, mot in enumerate(donnees["text"]):
            if mot.strip():
                cle = (donnees["block_num"][i], donnees["par_num"][i], donnees["line_num"][i])
                x, y, w, h = donnees["left"][i], donnees["top"][i], donnees["width"][i], donnees["height"][i]
                par_ligne.setdefault(cle, []).append((x, y, x + w, y + h, mot.strip()))
        for mots in fusionner_lignes(par_ligne.values()):
            lettres_ligne, ecarts, decoupes = [], [], []
            for x0, y0, x1, y1, mot in sorted(mots):
                dedans = [b for b in boites
                          if x0 - 2 <= (b[1] + b[3]) / 2 <= x1 + 2 and y0 - 4 <= (b[2] + b[4]) / 2 <= y1 + 4]
                dedans.sort(key=lambda b: b[1])
                chevauche = any(b[1] < a[3] - 1 for a, b in zip(dedans, dedans[1:]))
                if "".join(b[0] for b in dedans) != mot or chevauche:
                    # découpe de l'OCR incertaine : on redécoupe le mot d'après les blancs entre les lettres
                    dedans = _decouper(gris, (x0, y0, x1, y1), mot)
                if dedans is None:
                    decoupes.append(None)
                    continue  # mot ignoré
                lettres_ligne += dedans
                for b in dedans:
                    self.centres[b[1:5]] = centre_encre(gris, b[1:5])
                ecarts += [b[1] - a[3] for a, b in zip(dedans, dedans[1:])]
                decoupes.append((x0, y0, x1, y1, mot, dedans))
            if len(lettres_ligne) < 3:
                continue
            pieds = [((b[1] + b[3]) / 2, b[4]) for b in lettres_ligne if b[0] not in DESCENDANTES and b[0].isalnum()]
            if not pieds:
                continue
            base0, pente = _droite(pieds)
            petites = [b[4] - b[2] for b in lettres_ligne if b[0] in PETITES]
            hauteurs = [b[4] - b[2] for b in lettres_ligne if b[0].isalnum()]
            xh = statistics.median(petites) if petites else statistics.median(hauteurs) * 0.68
            mots_tries = sorted(mots)
            espaces = [b[0] - a[2] for a, b in zip(mots_tries, mots_tries[1:]) if b[0] > a[2]]
            rect = (min(m[0] for m in mots), min(m[1] for m in mots), max(m[2] for m in mots), max(m[3] for m in mots))
            numero = len(self.lignes)
            capitales = [b[4] - b[2] for b in lettres_ligne if (b[0].isupper() or b[0].isdigit()) and b[0] not in "QJ"]
            self.lignes.append({"rect": rect, "base0": base0, "pente": pente, "xh": max(xh, 3),
                                "cap": statistics.median(capitales) if capitales else None,
                                "ecart": statistics.median(ecarts) if ecarts else max(1, xh * 0.12),
                                "espace": statistics.median(espaces) if espaces else xh * 0.7})
            for d in decoupes:
                if d is None:
                    continue
                self.mots.append(d + (numero,))
                self.paires += [(a[0], b[0], b[1] - a[3], numero, self.centres[b[1:5]][0] - self.centres[a[1:5]][0])
                                for a, b in zip(d[5], d[5][1:])]
            for a, b in zip(decoupes, decoupes[1:]):
                if a is not None and b is not None and b[5][0][1] > a[5][-1][3]:
                    u, v = a[5][-1], b[5][0]
                    self.paires_mots.append((u[0], v[0], v[1] - u[3], numero,
                                             self.centres[v[1:5]][0] - self.centres[u[1:5]][0]))
            for c, x0, y0, x1, y1 in lettres_ligne:
                if x1 - x0 < 1 or y1 - y0 < 1:
                    continue
                base = base0 + pente * (x0 + x1) / 2
                crop = image.crop((x0 - 1, y0 - 1, x1 + 1, y1 + 1)).convert("RGB")
                self.glyphes.setdefault(c, []).append((crop, y0 - 1 - base, y1 + 1 - base, x1 - x0, numero))

    @staticmethod
    def base(ligne, x):
        return ligne["base0"] + ligne["pente"] * x

    # -------------------------------------------------------------- formes et police

    @staticmethod
    def forme(gris):
        """Silhouette d'une lettre (encre seule, 10 × 14 cases), pour comparer deux lettres."""
        from PIL import Image
        mini, maxi = gris.getextrema()
        if maxi - mini < 25:
            return None
        seuil = (mini + maxi) / 2
        noir = gris.point(lambda v: 255 if v < seuil else 0)
        boite = noir.getbbox()
        if not boite:
            return None
        return [1 if v > 127 else 0 for v in noir.crop(boite).resize((10, 14), Image.BILINEAR).getdata()]

    @staticmethod
    def accord(a, b):
        return sum(x == y for x, y in zip(a, b)) / len(a)

    def forme_police(self, fichier, c, taille=48, flou=0.0):
        """(silhouette de « c » dans la police, largeur de son encre rapportée à la hauteur d'un « x »).
        flou : lettre dessinée à la taille de la page puis floutée comme elle (photo, scan flou), pour que la
        comparaison des silhouettes ne favorise pas les polices grasses."""
        cle = (str(fichier), c, taille, flou)
        if not hasattr(self, "_formes_police"):
            self._formes_police = {}
        if cle not in self._formes_police:
            from PIL import Image, ImageDraw, ImageFilter
            police = _police(fichier, taille)
            b = police.getbbox(c)
            modele = Image.new("L", (max(1, b[2] - b[0]) + 8, max(1, b[3] - b[1]) + 8), 255)
            ImageDraw.Draw(modele).text((4 - b[0], 4 - b[1]), c, font=police, fill=0)
            if flou:
                modele = modele.filter(ImageFilter.GaussianBlur(flou))
            encre = modele.point(lambda v: 255 if v < 128 else 0).getbbox()
            bx = police.getbbox("x")
            ratio = (encre[2] - encre[0]) / max(1, bx[3] - bx[1]) if encre else None
            self._formes_police[cle] = (self.forme(modele), ratio)
        return self._formes_police[cle]

    def police(self):
        """Police de l'ordinateur dont les lettres ressemblent le plus à celles de la page : chaque lettre
        découpée est comparée à la même lettre dessinée dans chaque police (empattements, gras, largeur)."""
        if self._police is not None:
            return self._police
        lettres = [c for c, v in sorted(self.glyphes.items(), key=lambda e: -len(e[1])) if c.isalnum()][:24]
        silhouettes = {c: [f for f in (self.forme(g[0].convert("L")) for g in self.glyphes[c][:4]) if f]
                       for c in lettres}

        # lettres de la page petites (photo, scan basse résolution) : les polices sont aussi comparées dessinées à
        # cette taille et floutées comme la page (sinon une police grasse ressemble plus qu'une police fine floutée)
        xh = statistics.median([l["xh"] for l in self.lignes]) if self.lignes else 20
        rendus = [(48, 0.0)]
        if xh < 16:
            taille = max(8, int(round(xh / 0.47)))
            rendus += [(taille, 0.0), (taille, 0.35 * xh / 8), (taille, 0.7 * xh / 8)]

        def note(fichier, choix):
            meilleure = 0
            for taille, flou in rendus:
                notes = []
                for c in choix:
                    try:
                        ref, _ = self.forme_police(fichier, c, taille, flou)
                    except Exception:  # noqa: BLE001 — police illisible ou sans cette lettre
                        return -1
                    if ref and silhouettes[c]:
                        notes += [self.accord(f, ref) for f in silhouettes[c]]
                meilleure = max(meilleure, sum(notes) / len(notes) if notes else 0)
            return meilleure
        # 1er tri rapide sur 8 lettres parmi toutes les polices de l'ordinateur, puis 24 lettres pour les meilleures
        courantes = candidates_polices()
        tri = sorted(((note(f, lettres[:8]) + (0.01 if f in courantes else 0), i, f)
                      for i, f in enumerate(toutes_polices())), reverse=True)
        self._classement = [f for _n, _i, f in tri]  # polices de la plus ressemblante à la moins ressemblante
        finalistes = [f for _n, _i, f in tri[:6]]
        meilleure, note_max = None, -1
        for fichier in finalistes:
            n = note(fichier, lettres)
            if n > note_max:
                meilleure, note_max = fichier, n
        # gras gagnant de peu : la version normale de la même police est préférée (le flou d'une photo
        # épaissit le trait et fait ressembler une écriture normale à du gras)
        if meilleure is not None and "bold" in meilleure.stem.lower():
            for nom in (meilleure.stem.replace("-Bold", "-Regular"), meilleure.stem.replace("Bold", ""),
                        meilleure.stem.replace("-Bold", "")):
                normale = meilleure.with_name(nom + meilleure.suffix)
                if normale != meilleure and normale.exists():
                    n = note(normale, lettres)
                    if n >= note_max - 0.03:
                        meilleure, note_max = normale, n
                    break
        self._police = (meilleure, note_max)
        return self._police

    def valides(self, c):
        """Lettres découpées vraiment fidèles à « c » : on écarte les découpages ratés de l'OCR (morceau d'une
        autre lettre, deux lettres collées) — par accord entre elles quand il y en a plusieurs, sinon par
        comparaison avec la lettre de la police la plus ressemblante."""
        if c in self._valides:
            return self._valides[c]
        candidats = self.glyphes.get(c, [])
        formes = [(self.forme(g[0].convert("L")), g) for g in candidats]
        formes = [(f, g) for f, g in formes if f]
        fichier, _ = self.police()
        ref, ratio_ref = self.forme_police(fichier, c) if c.strip() else (None, 1)
        # largeur plausible d'abord (l'OCR colle parfois une lettre fine à sa voisine : « i » de 20 pixels)
        if ratio_ref:
            def plausible(g):
                attendue = ratio_ref * self.lignes[g[4]]["xh"]  # largeur attendue en pixels
                return abs(g[3] - attendue) <= max(0.45 * attendue, 5)  # lettres fines : le flou les élargit
            formes = [(f, g) for f, g in formes if plausible(g)]
        garde = []
        if len(formes) >= 3:
            notes = []
            for i, (f, g) in enumerate(formes):
                autres = [self.accord(f, h) for j, (h, _) in enumerate(formes) if j != i]
                notes.append((sum(autres) / len(autres), g))
            meilleur = max(n for n, _ in notes)
            garde = [g for n, g in notes if n >= max(0.72, meilleur - 0.1)]
        else:
            for f, g in formes:
                if ref is None or self.accord(f, ref) >= 0.68 or not c.isalnum():
                    garde.append(g)
        self._valides[c] = garde
        return garde

    def ligne_de(self, boite):
        meilleure, recouvrement = None, 0
        for ligne in self.lignes:
            x0, y0, x1, y1 = ligne["rect"]
            dx = min(x1, boite[2]) - max(x0, boite[0])
            dy = min(y1, boite[3]) - max(y0, boite[1])
            if dx > 0 and dy > 0 and dx * dy > recouvrement:
                meilleure, recouvrement = ligne, dx * dy
        return meilleure

    def lettres_du_mot(self, boite):
        """Lettres découpées (c, x0, y0, x1, y1) du mot de la page qui occupe cette boîte, ou None."""
        for x0, y0, x1, y1, mot, lettres, _n in self.mots:
            dx = min(x1, boite[2]) - max(x0, boite[0])
            dy = min(y1, boite[3]) - max(y0, boite[1])
            if dx > 0.6 * (x1 - x0) and dy > 0.4 * (y1 - y0):
                return mot, lettres
        return None

    # -------------------------------------------------------------- modèle de l'écriture (par taille de ligne)

    def modele(self, cible):
        """Taille, espacement, flou, épaisseur et encre de l'écriture pour les lignes de la taille de « cible »."""
        cle = round(cible["xh"], 1)
        if cle in self._modeles:
            return self._modeles[cle]
        fichier, _ = self.police()
        m = Metrique(fichier)
        proches = {i for i, l in enumerate(self.lignes) if abs(l["xh"] - cible["xh"]) <= 0.15 * cible["xh"]}
        hauteurs, largeurs, maj, mins = [], [], [], []
        for c, liste in self.glyphes.items():
            if not c.isalnum():
                continue
            b = m.boite(c)
            for g in self.valides(c):
                if g[4] in proches:
                    hauteurs.append((b[3] - b[1], g[0].height - 2))
                    largeurs.append((b[2] - b[0], g[3]))
                    (maj if (c.isupper() or c.isdigit()) else mins).append((b[3] - b[1], g[0].height - 2))
        xh_police = -m.boite("x")[1] or Metrique.EM * 0.5
        if len(hauteurs) >= 6:
            s, d = _moindres_carres(hauteurs)
        else:
            s, d = cible["xh"] / xh_police, 0.0
        if not (0.5 * cible["xh"] / xh_police < s < 2 * cible["xh"] / xh_police):
            s, d = cible["xh"] / xh_police, 0.0
        if len(largeurs) >= 6:
            sx, dx = _moindres_carres(largeurs)
            if not 0.75 * s <= sx <= 1.3 * s:
                sx, dx = s, d
        else:
            sx, dx = s, d
        # capitales et chiffres : leur hauteur par rapport aux minuscules varie d'une police à l'autre
        rapport_maj = 1.0
        if len(maj) >= 3:
            rapport_maj = statistics.median((h - d) / max(1e-6, s * f) for f, h in maj)
            rapport_maj = min(1.15, max(0.87, rapport_maj))
        modele = {"metrique": m, "s": s, "d": d, "sx": sx, "dx": dx, "rapport_maj": rapport_maj,
                  "decalage_base": self._decalage_base(m, s, rapport_maj, proches)}
        espacement = self.police_espacement(proches)
        modele["metrique_esp"] = m if espacement == fichier else Metrique(espacement)
        modele.update(self._approche(modele["metrique_esp"], modele, proches))
        modele["largeurs"] = self._largeurs(modele["metrique_esp"], modele, proches, cible)
        modele.update(self._degradation(m, modele, proches))
        self._modeles[cle] = modele
        return modele

    def _decalage_base(self, m, s, rapport_maj, proches):
        """Écart (pixels) entre la ligne d'écriture estimée d'après le bas des boîtes de l'OCR (un peu sous la vraie :
        le flou déborde) et la vraie, mesuré sur les centres de gravité des lettres : sert à poser les lettres
        dessinées exactement à la hauteur des vraies."""
        ecarts = []
        for _x0, _y0, _x1, _y1, _mot, lettres, n in self.mots:
            if n not in proches:
                continue
            ligne = self.lignes[n]
            for c, *boite in lettres:
                if not c.isalnum() or tuple(boite) not in self.centres:
                    continue
                cx, cy = self.centres[tuple(boite)]
                k = rapport_maj if (c.isupper() or c.isdigit()) else 1.0
                ecarts.append(cy - self.base(ligne, cx) - s * k * m.centre_y(c))
        return statistics.median(ecarts) if len(ecarts) >= 10 else 0.0

    def police_espacement(self, proches):
        """Police dont les avances reproduisent le mieux l'écartement des lettres de la page, cherchée parmi les
        polices les plus ressemblantes par la forme (la police du document est souvent absente de l'ordinateur,
        mais une police aux mêmes avances y est presque toujours : Arial pour Helvetica…)."""
        fichier, _ = self.police()
        paires = [(a, b, dc) for a, b, g, n, dc in self.paires if n in proches and dc > 0]
        if len(paires) < 20:
            return fichier
        candidates = []
        for f in list(getattr(self, "_classement", [])[:20]) + candidates_polices():
            if f not in candidates:
                candidates.append(f)
        try:
            reference = ecart_espacement(fichier, paires)
        except Exception:  # noqa: BLE001
            return fichier
        meilleure, ecart_min = fichier, reference
        for f in candidates:
            try:
                e = ecart_espacement(f, paires)
            except Exception:  # noqa: BLE001 — police illisible
                continue
            if e is not None and (ecart_min is None or e < ecart_min):
                meilleure, ecart_min = f, e
        # une autre police que celle du dessin seulement si elle est nettement meilleure
        if meilleure != fichier and reference is not None and ecart_min > 0.9 * reference:
            return fichier
        return meilleure

    def _approche(self, m, modele, proches):
        """Écartement des lettres, mesuré entre les CENTRES des lettres voisines de la page (insensible au flou
        et au seuil qui élargissent ou rétrécissent les lettres) : distance ≈ échelle × dessin de la police
        (avance de « a », crénage, milieux des deux lettres) + un petit écart propre à chaque lettre, appris
        sur la page (à gauche et à droite), + l'espace entre deux mots appris sur chaque ligne. Le crénage de la
        police (« Wa », « Te » rapprochés) n'est appliqué que si la page montre que son logiciel l'appliquait."""
        def police(a, b):
            return m.avance(a) + m.centre(b) - m.centre(a)

        def police_mot(a, b):
            return m.avance(a) + m.avance(" ") + m.centre(b) - m.centre(a)
        paires = [(a, b, dc, police(a, b), m.crenage(a, b)) for a, b, g, n, dc in self.paires if n in proches and dc > 0]
        paires = [p for p in paires if p[3] > 0]
        echelle = modele["sx"]
        # échelle sur les paires sans crénage (le crénage est appris à part)
        simples = [p for p in paires if abs(p[4]) < 0.01 * Metrique.EM] or paires
        approche = 0.0
        if len(simples) >= 6:
            # échelle horizontale et approche (lettres espacées ou serrées par le logiciel) : distance ≈ échelle ×
            # dessin + approche, moindres carrés avec l'approche ramenée vers 0 quand elle est mal déterminée
            # (police à chasse fixe : toutes les distances se ressemblent), points aberrants écartés
            gardes = simples
            for _ in range(3):
                n = len(gardes)
                sf = sum(p[3] for p in gardes)
                sff = sum(p[3] ** 2 for p in gardes)
                sd = sum(p[2] for p in gardes)
                sdf = sum(p[2] * p[3] for p in gardes)
                rappel = n * 4.0  # attache de l'approche à 0
                det = sff * (n + rappel) - sf * sf
                if det <= 0:
                    echelle, approche = sdf / sff, 0.0
                else:
                    echelle = (sdf * (n + rappel) - sf * sd) / det
                    approche = (sff * sd - sf * sdf) / det
                residus = [abs(p[2] - echelle * p[3] - approche) for p in simples]
                limite = 3 * statistics.median(residus) + 0.5
                gardes = [p for p, e in zip(simples, residus) if e <= limite] or simples
            if not 0.8 * modele["s"] <= echelle <= 1.25 * modele["s"]:
                echelle, approche = modele["sx"], 0.0
        # crénage : part du crénage de la police retrouvée dans les distances mesurées (0 : pas de crénage)
        crenees = [(p[2] - echelle * p[3] - approche, echelle * p[4]) for p in paires if abs(echelle * p[4]) >= 0.3]
        crenees = [(e, k) for e, k in crenees if abs(e) <= 3 * abs(k) + 1]
        crenage = 0.5  # sans indice sur la page : moitié du crénage (erreur divisée par deux dans les deux cas)
        if len(crenees) >= 3:
            crenage = min(1.0, max(0.0, sum(e * k for e, k in crenees) / sum(k * k for e, k in crenees)))
        # écart propre à chaque lettre (à droite de « a », à gauche de « b ») : distance mesurée ≈ prévue + R(a)
        # + L(b), ramené vers 0 quand une lettre est peu vue (évite d'apprendre le bruit)
        gauche, droite = {}, {}
        residus = [(a, b, dc - echelle * (f + crenage * k) - approche) for a, b, dc, f, k in paires]
        residus = [(a, b, e) for a, b, e in residus if abs(e) <= max(2.0, 0.25 * modele["s"] * Metrique.EM)]
        for a, b, _e in residus:
            droite.setdefault(a, 0.0)
            gauche.setdefault(b, 0.0)
        poids = 2.0
        for _ in range(10):
            for c in droite:
                r = [e - gauche[b] for a, b, e in residus if a == c]
                droite[c] = sum(r) / (len(r) + poids)
            for c in gauche:
                r = [e - droite[a] for a, b, e in residus if b == c]
                gauche[c] = sum(r) / (len(r) + poids)
        # espace entre deux mots : sur la ligne même quand elle en a assez (texte justifié), sinon sur la page
        mots = [(n, dc - echelle * police_mot(a, b) - droite.get(a, 0.0) - gauche.get(b, 0.0))
                for a, b, g, n, dc in self.paires_mots if n in proches and dc > 0]
        espace = statistics.median(e for _n, e in mots) if len(mots) >= 3 else None
        par_ligne = {}
        for n, e in mots:
            par_ligne.setdefault(n, []).append(e)
        espaces = {n: statistics.median(v) for n, v in par_ligne.items() if len(v) >= 3}
        return {"echelle": echelle, "approche": approche, "crenage": crenage, "gauche": gauche, "droite": droite,
                "espace": espace, "espaces_ligne": espaces}

    def _largeurs(self, m, modele, proches, cible):
        """Largeur habituelle de l'encre de chaque lettre (pixels) : celle des vraies lettres de la page, sinon
        celle de la police à l'échelle, élargie comme les lettres de la page (flou, seuil)."""
        largeurs, ecarts = {}, []
        for c in self.glyphes:
            liste = [g[3] * cible["xh"] / self.lignes[g[4]]["xh"] for g in self.valides(c) if g[4] in proches]
            if liste:
                largeurs[c] = statistics.median(liste)
                b = m.boite(c)
                if c.isalnum() and b[2] > b[0]:
                    ecarts.append(largeurs[c] - modele["echelle"] * (b[2] - b[0]))
        largeurs[None] = statistics.median(ecarts) if len(ecarts) >= 3 else 0.0
        return largeurs

    def _noirceur(self, crop, fond, encre):
        """Noirceur 0..1 de chaque pixel (0 = papier, 1 = encre pleine)."""
        import numpy as np
        gris = np.asarray(crop.convert("L"), dtype=np.float32)
        lf, le = sum(fond) / 3, sum(encre) / 3
        return np.clip((lf - gris) / max(1.0, lf - le), 0, 1)

    def _degradation(self, m, modele, proches):
        """Flou du scanner et épaisseur du trait (courbe de ton) mesurés en redessinant les vraies lettres
        de la page dans la police : les réglages qui les reproduisent le mieux sont gardés."""
        import numpy as np
        fond, encre = self._couleurs()
        exemples = []
        for c in sorted(self.glyphes, key=lambda c: -len(self.glyphes[c])):
            if not c.isalnum():
                continue
            liste = [g for g in self.valides(c) if g[4] in proches][:2]
            exemples += [(c, g) for g in liste]
            if len(exemples) >= 24:
                break
        reglage = {"flou": 0.7, "graisse": 0, "bas": 0.15, "haut": 0.85, "encres": [encre]}
        if len(exemples) < 4:
            return reglage
        flous = (0.3, 0.55, 0.8, 1.1, 1.5)
        graisses = (-2, 0, 2, 4, 6)  # épaisseur ajoutée au trait, en quarts de pixel
        bas_l = np.array([0.0, 0.1, 0.2, 0.3, 0.4])
        haut_l = np.array([0.5, 0.6, 0.75, 0.9, 1.0])
        erreurs = np.zeros((len(flous), len(graisses), len(bas_l), len(haut_l)))
        # grain de l'encre : pixels du cœur des vraies lettres ; une lettre dessinée n'est jamais plus noire
        # que ce cœur (« plein » : sa noirceur moyenne), le réglage du trait en tient compte
        encres = []
        for c, g in exemples:
            vrai = self._noirceur(g[0], fond, encre)
            px = np.asarray(g[0].convert("RGB"), dtype=np.float32).reshape(-1, 3)
            encres += [tuple(int(v) for v in p) for p in px[vrai.reshape(-1) > 0.85][:40]]
        plein = 1.0
        if encres:
            moyenne = np.asarray(encres, dtype=np.float32).mean(axis=0).sum() / 3
            plein = float(np.clip((sum(fond) / 3 - moyenne) / max(1.0, sum(fond) / 3 - sum(encre) / 3), 0.5, 1.0))
        quantite = np.zeros(erreurs.shape)  # encre dessinée, pour la comparer à l'encre vraie
        pic = np.zeros(erreurs.shape)       # noirceur du cœur du trait dessiné, à comparer à celle des vraies lettres
        total_vrai, pic_vrai = 0.0, 0.0
        for c, g in exemples:
            vrai = self._noirceur(g[0], fond, encre)
            total_vrai += float(vrai.sum())
            pic_vrai += float(np.percentile(vrai, 97))
            for i, flou in enumerate(flous):
                for gi, graisse in enumerate(graisses):
                    alpha = self._aligne(m, modele, c, flou, vrai, graisse)
                    if alpha is None:
                        continue
                    for j, bas in enumerate(bas_l):
                        for k, haut in enumerate(haut_l):
                            if haut <= bas + 0.15:
                                erreurs[i, gi, j, k] += 1e9
                                continue
                            essai = plein * np.clip((alpha - bas) / (haut - bas), 0, 1)
                            erreurs[i, gi, j, k] += float(np.abs(essai - vrai).mean())
                            quantite[i, gi, j, k] += float(essai.sum())
                            pic[i, gi, j, k] += float(np.percentile(essai, 97))
        # parmi les réglages presque aussi fidèles que le meilleur, celui qui met autant d'encre que la page
        # (l'écart pixel à pixel favorise un trait trop fin dès que les formes diffèrent un peu)
        rapport = quantite / max(total_vrai, 1e-6)
        # un trait aussi noir que celui de la page (sinon, sur une photo floue, les lettres dessinées pâlissent
        # jusqu'à disparaître : c'est l'écart pixel à pixel le plus petit quand les formes diffèrent)
        noir_ok = pic >= 0.8 * pic_vrai
        if noir_ok.any():
            erreurs = np.where(noir_ok, erreurs, erreurs + 1e6)
        proches_min = erreurs <= erreurs.min() * 1.03
        ecart_encre = np.where(proches_min, np.abs(rapport - 1), np.inf)
        i, gi, j, k = np.unravel_index(int(np.argmin(ecart_encre)), erreurs.shape)
        if not 0.8 <= rapport[i, gi, j, k] <= 1.25:
            # lettres petites et floues (photo) : l'écart pixel à pixel préfère presque « pas de lettre » ; on
            # garde le plus fidèle parmi les réglages qui mettent autant d'encre que la page
            justes = (rapport >= 0.8) & (rapport <= 1.25)
            if justes.any():
                i, gi, j, k = np.unravel_index(int(np.argmin(np.where(justes, erreurs, np.inf))), erreurs.shape)
            else:
                i, gi, j, k = np.unravel_index(int(np.argmin(np.abs(rapport - 1) + erreurs / max(erreurs.min(), 1e-9)
                                                             * 0)), erreurs.shape)
        reglage.update(flou=flous[i], graisse=graisses[gi], bas=float(bas_l[j]), haut=float(haut_l[k]))
        if encres:
            reglage["encres"] = encres
        return reglage

    def _couleurs(self):
        if not hasattr(self, "_fond_encre"):
            from PIL import Image
            exemples = [g[0] for liste in self.glyphes.values() for g in liste[:3]][:60]
            if exemples:
                planche = Image.new("RGB", (sum(e.width for e in exemples), max(e.height for e in exemples)))
                x = 0
                for e in exemples:
                    planche.paste(e, (x, 0))
                    x += e.width
                self._fond_encre = couleurs_fond_encre(planche)
            else:
                self._fond_encre = ((255, 255, 255), (0, 0, 0))
        return self._fond_encre

    def _aligne(self, m, modele, c, flou, vrai, graisse=0):
        """Lettre « c » dessinée (noirceur 0..1, même taille que « vrai »), centrée sur l'encre de « vrai »."""
        import numpy as np
        h, w = vrai.shape
        total = float(vrai.sum())
        if total < 1:
            return None
        ys, xs = np.indices(vrai.shape)
        cx, cy = float((xs * vrai).sum() / total), float((ys * vrai).sum() / total)
        dessin = self.dessiner(m, modele, c, flou, graisse=graisse)
        if dessin is None:
            return None
        alpha, (ox, oy), (gx, gy) = dessin  # origine dans le calque, centre de l'encre dans le calque
        decale = self.dessiner(m, modele, c, flou, decalage=(cx - gx) % 1, decalage_y=(cy - gy) % 1,
                               graisse=graisse)
        alpha, (ox, oy), (gx, gy) = decale
        x0, y0 = int(round(cx - gx)), int(round(cy - gy))
        sortie = np.zeros((h, w), dtype=np.float32)
        ha, wa = alpha.shape
        sx0, sy0 = max(0, -x0), max(0, -y0)
        dx0, dy0 = max(0, x0), max(0, y0)
        lw, lh = min(wa - sx0, w - dx0), min(ha - sy0, h - dy0)
        if lw <= 0 or lh <= 0:
            return None
        sortie[dy0:dy0 + lh, dx0:dx0 + lw] = alpha[sy0:sy0 + lh, sx0:sx0 + lw]
        return sortie

    def dessiner(self, m, modele, c, flou, decalage=0.0, decalage_y=0.0, graisse=None, absolu=False):
        """Lettre « c » de la police, à la taille de la page, floutée comme le scan : (noirceur 0..1 en tableau,
        origine (x, y) sur la ligne d'écriture dans le tableau, centre de l'encre dans le tableau).
        decalage : position de l'origine au quart de pixel près."""
        import numpy as np
        from PIL import Image, ImageDraw, ImageFilter
        k = SURECH
        taille = modele["s"] * Metrique.EM * k
        if c.isupper() or c.isdigit():
            taille *= modele.get("rapport_maj", 1.0)
        police = self._police_a(m.fichier, taille)
        b = police.getbbox(c, anchor="ls")
        if b[2] - b[0] <= 0 or b[3] - b[1] <= 0:
            return None
        marge = int(math.ceil(3 * flou * k)) + 2 * k
        if absolu:  # l'origine tombera à la fraction de pixel demandée (decalage, decalage_y) après réduction
            dx = int(round(decalage * k - (marge - b[0]))) % k
            dy = int(round(decalage_y * k - (marge - b[1]))) % k
        else:       # décalage relatif (recalage sur une vraie lettre)
            dx = int(round(decalage * k)) % k
            dy = int(round(decalage_y * k)) % k
        largeur = b[2] - b[0] + 2 * marge + k
        hauteur = b[3] - b[1] + 2 * marge + k
        largeur += (-largeur) % k
        hauteur += (-hauteur) % k
        calque = Image.new("L", (largeur, hauteur), 0)
        ox, oy = marge - b[0] + dx, marge - b[1] + dy
        graisse = modele.get("graisse", 0) if graisse is None else graisse
        ImageDraw.Draw(calque).text((ox, oy), c, font=police, fill=255, anchor="ls",
                                    stroke_width=max(0, graisse // 2), stroke_fill=255)
        if graisse < 0:  # trait plus fin que la police
            calque = calque.filter(ImageFilter.MinFilter(2 * (-graisse // 2) + 1))
        etire = modele["sx"] / modele["s"]
        if abs(etire - 1) > 0.02:
            nouvelle = max(k, int(round(calque.width * etire / k)) * k)
            calque = calque.resize((nouvelle, calque.height), Image.LANCZOS)
            ox = ox * nouvelle / largeur
        if flou > 0:
            calque = calque.filter(ImageFilter.GaussianBlur(flou * k))
        petit = calque.resize((calque.width // k, calque.height // k), Image.BOX)
        alpha = np.asarray(petit, dtype=np.float32) / 255
        total = float(alpha.sum())
        if total <= 0:
            return None
        ys, xs = np.indices(alpha.shape)
        centre = (float((xs * alpha).sum() / total), float((ys * alpha).sum() / total))
        return alpha, (ox / k, oy / k), centre

    def _police_a(self, fichier, taille):
        cle = (str(fichier), int(round(taille)))
        if not hasattr(self, "_polices"):
            self._polices = {}
        if cle not in self._polices:
            self._polices[cle] = _police(fichier, taille)
        return self._polices[cle]

    # -------------------------------------------------------------- lettres reconstruites

    def derivee(self, c, cible):
        """Lettre absente reconstruite à partir des vraies lettres de la page (retournée, en miroir, accent
        ajouté…) puis contrôlée contre le dessin de la police : [(image, haut, bas, largeur, ligne)] ou []."""
        cle = (c, self.lignes.index(cible))
        if cle in self._derivees:
            return self._derivees[cle]
        from PIL import Image, ImageOps
        resultat = []
        modele = self.modele(cible)
        m = modele["metrique"]
        fichier, _ = self.police()
        ref, _ = self.forme_police(fichier, c) if c.strip() else (None, 1)
        haut_attendu = modele["s"] * m.boite(c)[1] - modele["d"] / 2 - 1
        bas_attendu = modele["s"] * m.boite(c)[3] + modele["d"] / 2 + 1

        def place(crop, num, transforme=True):
            """Lettre transformée : sa hauteur par rapport à la ligne d'écriture vient du dessin de la police."""
            k = cible["xh"] / self.lignes[num]["xh"]
            if abs(k - 1) > 0.04:
                crop = crop.resize((max(1, round(crop.width * k)), max(1, round(crop.height * k))), Image.LANCZOS)
            milieu = (haut_attendu + bas_attendu) / 2
            haut = milieu - crop.height / 2
            return crop, haut, haut + crop.height, crop.width - 2, self.lignes.index(cible)

        def acceptable(crop):
            if ref is None:
                return True
            f = self.forme(crop.convert("L"))
            if f is None:
                return False
            hauteur_ok = abs(crop.height - 2 - (bas_attendu - haut_attendu - 2)) <= max(3, 0.2 * (bas_attendu - haut_attendu))
            largeur_ok = abs(crop.width - 2 - (modele["sx"] * (m.boite(c)[2] - m.boite(c)[0]) + modele["dx"])) <= \
                max(1.5, 0.1 * crop.width)
            return hauteur_ok and largeur_ok and self.accord(f, ref) >= 0.8

        sources = []
        for table, operation in ((ROTATION, lambda im: im.rotate(180)), (MIROIR, ImageOps.mirror),
                                 (RENVERSE, ImageOps.flip), (VOISINES, lambda im: im)):
            for source, cible_c in table.items():
                if cible_c == c and source != c:
                    sources.append((source, operation))
        for source, operation in sources:
            for g in self.valides(source)[:6]:
                crop = operation(g[0])
                if acceptable(crop):
                    resultat.append(place(crop, g[4]))
            if resultat:
                break
        if not resultat and c in ACCENTS:
            resultat = self._avec_accent(c, cible, modele)
        if not resultat and c in CEDILLES:
            resultat = self._avec_accent(c, cible, modele, base_c=CEDILLES[c], dessous=True)
        self._derivees[cle] = resultat
        return resultat

    def _avec_accent(self, c, cible, modele, base_c=None, dessous=False):
        """« é » = un vrai « e » de la page + l'accent pris sur une autre lettre accentuée de la page (ou dessiné
        comme la page s'il n'y en a aucune)."""
        from PIL import Image, ImageOps
        fond, encre = self._couleurs()
        base_c, accent = (base_c, None) if dessous else ACCENTS[c]
        sans_point = base_c == "ı"
        bases = self.valides("i" if sans_point else base_c)
        if not bases:
            return []
        g = bases[0]
        crop, haut, bas, largeur, num = g
        if sans_point:  # « î » : le point du « i » est effacé
            limite = int(round(-self.lignes[num]["xh"] * 1.12 - haut))
            if limite > 0:
                crop = crop.copy()
                crop.paste(Image.new("RGB", (crop.width, limite), fond), (0, 0))
        # morceau d'accent : sur une vraie lettre portant le même accent (ou son miroir)
        morceau = None
        if accent:
            for autre, (autre_base, autre_accent) in ACCENTS.items():
                if autre == c or autre_base.isupper() != base_c.isupper():
                    continue
                if autre_accent == accent or {autre_accent, accent} == {"aigu", "grave"}:
                    for h in self.valides(autre)[:3]:
                        limite = int(round(-self.lignes[h[4]]["xh"] * 1.08 - h[1]))
                        if limite > 2:
                            piece = h[0].crop((0, 0, h[0].width, limite))
                            if autre_accent != accent:
                                piece = ImageOps.mirror(piece)
                            morceau = (piece, h[1])
                            break
                if morceau:
                    break
        if morceau is None:  # accent dessiné dans la police, abîmé comme la page
            dessin = self.dessiner(modele["metrique"], modele, c, modele["flou"])
            if dessin is None:
                return []
            alpha, (ox, oy), _ = dessin
            import numpy as np
            alpha = np.clip((alpha - modele["bas"]) / max(0.05, modele["haut"] - modele["bas"]), 0, 1)
            if dessous:
                debut = int(oy + 1)
                alpha = alpha[debut:]
                y_haut = 1.0
            else:
                hauteur_base = (cible.get("cap") or cible["xh"] * 1.45) if base_c.isupper() else cible["xh"]
                fin = int(oy - hauteur_base * 1.06)
                alpha = alpha[:max(1, fin)]
                y_haut = -oy
            lignes_encre = np.where(alpha.max(axis=1) > 0.3)[0]
            colonnes = np.where(alpha.max(axis=0) > 0.3)[0]
            if not len(lignes_encre) or not len(colonnes):
                return []
            alpha = alpha[lignes_encre[0]:lignes_encre[-1] + 1, colonnes[0]:colonnes[-1] + 1]
            y_haut += lignes_encre[0]
            piece = self._composer(alpha, fond, modele)
            morceau = (piece, y_haut)
        piece, piece_haut = morceau
        nouveau_haut = min(haut, piece_haut)
        nouveau_bas = max(bas, piece_haut + piece.height)
        image = Image.new("RGB", (max(crop.width, piece.width), int(round(nouveau_bas - nouveau_haut))), fond)
        image.paste(crop, ((image.width - crop.width) // 2, int(round(haut - nouveau_haut))))
        noir = piece.convert("L").point(lambda v: 255 if v < (sum(fond) / 3 + sum(encre) / 3) / 2 + 30 else 0)
        image.paste(piece, ((image.width - piece.width) // 2, int(round(piece_haut - nouveau_haut))), noir)
        return [(image, nouveau_haut, nouveau_bas, image.width - 2, num)]

    def _composer(self, alpha, fond, modele, rng=None):
        """Image RVB d'une lettre dessinée : papier + encre (grain pris dans les vraies lettres de la page)."""
        import numpy as np
        from PIL import Image
        rng = rng or random.Random(0)
        h, w = alpha.shape
        encres = modele.get("encres") or [(0, 0, 0)]
        grain = np.array([encres[rng.randrange(len(encres))] for _ in range(h * w)], dtype=np.float32).reshape(h, w, 3)
        papier = np.empty((h, w, 3), dtype=np.float32)
        papier[:] = fond
        sortie = papier * (1 - alpha[..., None]) + grain * alpha[..., None]
        return Image.fromarray(np.clip(sortie, 0, 255).astype("uint8"), "RGB")

    # -------------------------------------------------------------- écriture

    def preparer(self, cible, fond, encre, graine):
        """Réglages d'écriture pour une ligne (modèle de l'écriture, hasard reproductible, compteurs)."""
        lum_fond = sum(fond) / 3
        return {"cible": cible, "rang": self.lignes.index(cible), "hasard": random.Random(graine),
                "modele": self.modele(cible), "lum_fond": lum_fond, "lum_encre": min(sum(encre) / 3, lum_fond - 30),
                "encre": encre, "fond": fond, "recopiees": 0, "reconstruites": [], "dessinees": [], "zones_jpeg": []}

    def largeur(self, r, c):
        """Largeur habituelle (pixels) de l'encre de la lettre « c » sur la ligne à écrire."""
        modele = r["modele"]
        largeurs = modele["largeurs"]
        if c in largeurs:
            return largeurs[c]
        b = modele["metrique_esp"].boite(c)
        return max(1.0, modele["echelle"] * (b[2] - b[0]) + largeurs[None])

    def distance(self, r, a, b, entre_mots=False):
        """Distance (pixels) entre le centre de la lettre « a » et celui de « b » qui la suit."""
        modele = r["modele"]
        m = modele["metrique_esp"]
        prevue = m.avance(a) + m.centre(b) - m.centre(a)
        if entre_mots:
            espace = modele["espaces_ligne"].get(r["rang"], modele["espace"])
            if espace is None:  # trop peu de mots sur la page : espace de la police, calé sur la ligne
                espace = r["cible"]["espace"] - modele["echelle"] * (m.avance(a) - m.boite(a)[2] + m.boite(b)[0]
                                                                     + m.avance(" ")) + modele["largeurs"][None]
            prevue += m.avance(" ")
        else:
            espace = modele["approche"]
            prevue += modele["crenage"] * m.crenage(a, b)
        return (modele["echelle"] * prevue + espace + modele["droite"].get(a, 0.0) + modele["gauche"].get(b, 0.0))

    def centre_depuis_origine(self, r, c):
        """Centre de l'encre de la lettre « c » par rapport à l'origine du mot (pixels)."""
        modele = r["modele"]
        return modele["echelle"] * modele["metrique_esp"].centre(c) + modele["gauche"].get(c, 0.0)

    def ecrire(self, image, centre, mot, r):
        """Écrit un mot sur la ligne r["cible"], le centre de l'encre de sa première lettre en « centre » (pixels
        de l'image, au centième près) ; chaque lettre est posée au centième de pixel près (décalage bicubique).
        Renvoie le centre de la dernière lettre."""
        cible = r["cible"]
        for i, c in enumerate(mot):
            if i:
                centre += self.distance(r, mot[i - 1], c)
            base = self.base(cible, centre)
            candidats = self.valides(c)
            reconstruite = False
            if not candidats:
                candidats = self.derivee(c, cible)
                reconstruite = bool(candidats)
            if candidats:
                crop, haut, cx = self._exemplaire(candidats, r, centre, base)
                crop, position = decaler(crop, centre - cx, base + haut, r["fond"])
                lf, le = r["lum_fond"], r["lum_encre"]
                # opacité = noirceur du pixel : l'usure, les manques et le grain de l'encre sont gardés
                # (le papier de la lettre découpée n'est pas recopié : seuls les pixels un peu encrés comptent)
                masque = crop.convert("L").point(
                    lambda v: max(0, min(255, int((2.2 * (lf - v) / max(1, lf - le) - 0.2) * 255))))
                image.paste(crop, position, masque)
                if reconstruite:
                    r["reconstruites"].append(c)
                else:
                    r["recopiees"] += 1
            else:
                self._ecrire_dessinee(image, centre, base, c, r)
                r["dessinees"].append(c)
        return centre

    def _exemplaire(self, candidats, r, centre, base):
        """(image, haut, centre de l'encre) de l'exemplaire de la lettre à recopier : de préférence sur la même
        ligne, et tombant presque pile sur la fraction de pixel voulue (moins de rééchantillonnage, donc un trait
        aussi net que l'original) ; un peu de hasard entre exemplaires équivalents."""
        from PIL import Image
        cible = r["cible"]
        if not hasattr(self, "_centres_crops"):
            self._centres_crops = {}
        notes = []
        for g in candidats:
            crop, haut, _bas, _largeur, num = g
            k = cible["xh"] / self.lignes[num]["xh"]
            cle = (id(crop), round(k, 3))
            if cle not in self._centres_crops:
                if abs(k - 1) > 0.04:
                    crop = crop.resize((max(1, round(crop.width * k)), max(1, round(crop.height * k))), Image.LANCZOS)
                    haut = haut * k
                cx, _cy = centre_encre(crop.convert("L"), (1, 1, crop.width - 1, crop.height - 1))
                self._centres_crops[cle] = (crop, haut, cx)
            crop, haut, cx = self._centres_crops[cle]
            fx = (centre - cx) % 1
            fy = (base + haut) % 1
            phase = min(fx, 1 - fx) + min(fy, 1 - fy)
            notes.append((phase + (0 if num == r["rang"] else 0.5) + r["hasard"].random() * 0.15, crop, haut, cx))
        _n, crop, haut, cx = min(notes, key=lambda e: e[0])
        return crop, haut, cx

    def _ecrire_dessinee(self, image, centre, base, c, r):
        """Lettre absente de la page : dessinée dans la police, floutée et encrée comme le scan, le milieu de
        son encre posé en « centre »."""
        import numpy as np
        modele = r["modele"]
        # position au quart de pixel : l'origine est calée pour que le centre de gravité de l'encre dessinée
        # (taille, étirement et capitales compris) tombe en « centre »
        essai = self.dessiner(modele["metrique"], modele, c, modele["flou"], absolu=True)
        if essai is None:
            return
        alpha, (ox, _oy), (gx, _gy) = essai
        origine_x = centre - (gx + 0.5 - ox)  # gx : rang du pixel ; son milieu est à gx + 0,5
        base += modele.get("decalage_base", 0.0)  # vraie ligne d'écriture
        dessin = self.dessiner(modele["metrique"], modele, c, modele["flou"], decalage=origine_x % 1,
                               decalage_y=base % 1, absolu=True)
        if dessin is None:
            return
        alpha, (ox, oy), _ = dessin
        brut = alpha
        alpha = np.clip((alpha - modele["bas"]) / max(0.05, modele["haut"] - modele["bas"]), 0, 1)
        # cœur du trait aussi noir que celui des vraies lettres de la page : sur une photo floue, le réglage du
        # trait peut le rendre trop pâle, voire réduit à quelques points ; la lettre floutée est alors gardée
        # entière (forme intacte) et foncée comme la page
        cible_noir = self.noirceur_lettres(r["fond"], r["encre"])
        if brut.max() > 0.02 and (alpha > 0.5 * cible_noir).sum() < 0.6 * (brut > 0.5 * brut.max()).sum():
            flou = min(modele["flou"], 1.3)
            net = self.dessiner(modele["metrique"], modele, c, flou, decalage=origine_x % 1, decalage_y=base % 1,
                                absolu=True, graisse=0)
            if net is not None and net[0].max() > 0.02:
                alpha, (ox, oy), _ = net
                alpha = np.clip(alpha / alpha.max(), 0, 1) * cible_noir
            else:
                alpha = np.clip(brut / brut.max(), 0, 1) * cible_noir
        elif alpha.max() > cible_noir * 1.1:  # pas plus noire que les vraies lettres
            alpha = alpha * (cible_noir / alpha.max())
        alpha = self._flou_comme_la_page(alpha, cible_noir, r["fond"], r["encre"])
        if not (alpha > 0.1).any():
            return
        # origine posée au quart de pixel près (le calque est déjà décalé de la partie fractionnaire)
        gauche = int(round(origine_x - ox))
        haut = int(round(base - oy))
        region = (gauche, haut, gauche + alpha.shape[1], haut + alpha.shape[0])
        if region[0] < 0 or region[1] < 0 or region[2] > image.width or region[3] > image.height:
            return
        papier = np.asarray(image.crop(region).convert("RGB"), dtype=np.float32)
        encres = modele.get("encres") or [r["encre"]]
        hasard = r["hasard"]
        grain = np.array([encres[hasard.randrange(len(encres))] for _ in range(alpha.size)],
                         dtype=np.float32).reshape(alpha.shape + (3,))
        sortie = papier * (1 - alpha[..., None]) + grain * alpha[..., None]
        from PIL import Image
        image.paste(Image.fromarray(np.clip(sortie, 0, 255).astype("uint8"), "RGB"), region[:2])
        r["zones_jpeg"].append(region)

    @staticmethod
    def _bord(n):
        """Part de pixels « de bord » (ni papier ni cœur du trait) : grande quand l'écriture est floue."""
        milieu = int(((n > 0.2) & (n < 0.65)).sum())
        coeur = int((n >= 0.65).sum())
        return milieu / max(1, coeur + milieu)

    def bord_lettres(self, fond, encre):
        """Flou des vraies lettres de la page, mesuré directement sur leurs bords."""
        if not hasattr(self, "_bord_lettres"):
            import numpy as np
            f, e = sum(fond) / 3, sum(encre) / 3
            valeurs = []
            for liste in self.glyphes.values():
                for g in liste[:3]:
                    gris = np.asarray(g[0].convert("L"), dtype=np.float32)
                    if gris.size and f - e > 10:
                        valeurs.append(self._bord(np.clip((f - gris) / (f - e), 0, 1)))
            self._bord_lettres = float(np.median(valeurs)) if len(valeurs) >= 5 else None
        return self._bord_lettres

    def _flou_comme_la_page(self, alpha, cible_noir, fond, encre):
        """Lettre dessinée floutée juste assez pour que ses bords ressemblent à ceux des vraies lettres
        (le réglage appris peut échouer sur une photo : lettres trop nettes à côté des vraies)."""
        import numpy as np
        from PIL import Image, ImageFilter
        voulu = self.bord_lettres(fond, encre)
        if voulu is None or voulu < 0.55 or alpha.max() <= 0.02:  # écriture floue (photo) seulement
            return alpha
        n = alpha / max(cible_noir, 1e-3)
        if self._bord(n) >= voulu - 0.12:  # seulement si la lettre est nettement plus nette que la page
            return alpha
        meilleur, ecart = alpha, abs(self._bord(n) - voulu)
        marge = 4
        image = Image.fromarray(np.pad(np.clip(alpha * 255, 0, 255), marge).astype("uint8"))
        for sigma in (0.4, 0.6, 0.8, 1.0, 1.3, 1.6, 2.0):
            essai = np.asarray(image.filter(ImageFilter.GaussianBlur(sigma)), dtype=np.float32)[marge:-marge, marge:-marge] / 255
            if essai.max() <= 0.02:
                break
            essai = np.clip(essai / np.percentile(essai[essai > 0.02], 97) * cible_noir, 0, 1) \
                if (essai > 0.02).any() else essai
            e = abs(self._bord(essai / max(cible_noir, 1e-3)) - voulu)
            if e < ecart:
                meilleur, ecart = essai, e
        return meilleur

    def noirceur_lettres(self, fond, encre):
        """Noirceur (0 = papier, 1 = encre) du cœur du trait des vraies lettres de la page."""
        if not hasattr(self, "_noirceur_lettres"):
            import numpy as np
            valeurs = []
            for liste in self.glyphes.values():
                for g in liste[:3]:
                    gris = np.asarray(g[0].convert("L"), dtype=np.float32)
                    if gris.size:
                        valeurs.append(float(np.percentile(gris, 8)))
            f, e = sum(fond) / 3, sum(encre) / 3
            if valeurs and f - e > 10:
                self._noirceur_lettres = float(np.clip((f - float(np.median(valeurs))) / (f - e), 0.3, 1.0))
            else:
                self._noirceur_lettres = 1.0
        return self._noirceur_lettres

    def finir(self, image, r):
        """Lettres dessinées : passées par la même compression JPEG que le scan (petits défauts identiques)."""
        if not self.qualite_jpeg or not r["zones_jpeg"]:
            return
        import io
        from PIL import Image
        for x0, y0, x1, y1 in r["zones_jpeg"]:
            # blocs de 8 × 8 pixels alignés sur ceux du scan d'origine
            x0, y0 = max(0, x0 - x0 % 8), max(0, y0 - y0 % 8)
            x1, y1 = min(image.width, x1 + (-x1) % 8), min(image.height, y1 + (-y1) % 8)
            morceau = image.crop((x0, y0, x1, y1))
            tampon = io.BytesIO()
            morceau.save(tampon, "JPEG", quality=self.qualite_jpeg)
            image.paste(Image.open(io.BytesIO(tampon.getvalue())).convert(image.mode), (x0, y0))

    @staticmethod
    def explication(r):
        total = r["recopiees"] + len(r["reconstruites"]) + len(r["dessinees"])
        morceaux = [f"{r['recopiees']}/{total} lettres recopiées du document (même encre, même usure)"]
        if r["reconstruites"]:
            morceaux.append("reconstruites à partir des lettres de la page : " +
                            "".join(dict.fromkeys(r["reconstruites"])))
        if r["dessinees"]:
            morceaux.append("absentes de la page, dessinées dans la police la plus ressemblante et abîmées comme le "
                            "scan : " + "".join(dict.fromkeys(r["dessinees"])))
        return " ; ".join(morceaux)


# ------------------------------------------------------------------ réécriture d'une ligne

def encre_voisine(gris, haut, bas, seuil):
    """Masque (lignes haut..bas de « gris », tableau numpy) de l'encre des lignes voisines qui déborde dans la bande
    de la ligne : traits qui continuent au-delà du haut ou du bas de la bande (jambages de la ligne du dessus,
    majuscules de la ligne du dessous quand les lignes sont serrées)."""
    import numpy as np
    encre = gris < seuil
    hauteur, largeur = encre.shape
    etranger = np.zeros_like(encre)

    def voisins(ligne):
        v = ligne.copy()
        v[1:] |= ligne[:-1]
        v[:-1] |= ligne[1:]
        return v
    # du bas vers le haut : ce qui touche l'encre sous la bande
    courant = encre[min(bas, hauteur - 1)] if bas < hauteur else np.zeros(largeur, bool)
    for y in range(min(bas, hauteur) - 1, haut - 1, -1):
        courant = encre[y] & voisins(courant)
        etranger[y] |= courant
    courant = encre[haut - 1] if haut > 0 else np.zeros(largeur, bool)
    for y in range(haut, min(bas, hauteur)):
        courant = encre[y] & voisins(courant)
        etranger[y] |= courant
    return etranger


def reecrire_ligne_redressee(image, boite, mots, nouveau, banque, cible, fond, encre):
    """Comme reecrire_ligne, en protégeant ce qui n'est pas la ligne :
    - ligne penchée (photo, scan de travers) : la page est redressée le temps de la modification (cisaillement
      vertical : la ligne devient horizontale), puis remise penchée comme avant ;
    - encre des lignes voisines qui déborde dans la bande (lignes serrées) : mise de côté pendant la réécriture
      (ni effacée, ni décalée avec les mots), puis remise à sa place ;
    - seuls les pixels changés sont reportés dans la page."""
    import numpy as np
    from PIL import Image, ImageFilter
    pente = cible["pente"]
    penchee = abs(pente) * (boite[2] - boite[0]) >= 1.5
    xref = boite[0]

    def decale(x):
        return pente * (x - xref) if penchee else 0.0

    def boite_redressee(b):
        dy = decale((b[0] + b[2]) / 2)
        return (b[0], int(round(b[1] - dy)), b[2], int(round(b[3] - dy)))

    def cisailler(im, signe, filtre=Image.BICUBIC):
        if not penchee:
            return im.copy()
        return im.transform(im.size, Image.AFFINE, (1, 0, 0, signe * pente, 1, -signe * pente * xref), filtre)

    mots_r = [boite_redressee(m[:4]) + tuple(m[4:]) for m in mots]
    if penchee:
        boite_r = (boite[0], min([m[1] for m in mots_r] or [boite[1]]) - 2, boite[2],
                   max([m[3] for m in mots_r] or [boite[3]]) + 2)
    else:
        boite_r = tuple(boite)
    avant = cisailler(image, 1)
    travail = avant.copy()
    # encre des lignes voisines dans la bande : remplacée par le fond du papier (estimé autour) le temps de réécrire
    haut, bas = max(0, boite_r[1] - 3), min(image.height, boite_r[3] + 3)
    gris = np.asarray(avant.convert("L"), dtype=np.int16)
    seuil = (sum(fond) + sum(encre)) / 6 * 0.5 + max(sum(fond) / 3 - 25, 0) * 0.5
    voisine = np.zeros(gris.shape, bool)
    voisine[haut:bas] = encre_voisine(gris, haut, bas, seuil)[haut:bas]
    if voisine.any():
        voisine_img = Image.fromarray((voisine * 255).astype("uint8")).filter(ImageFilter.MaxFilter(5))
        marge = max(4, int(cible["xh"]))
        zone = (0, max(0, haut - marge), image.width, min(image.height, bas + marge))
        k = max(5, int(cible["xh"] * 0.8)) | 1
        papier = avant.crop(zone).filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k)) \
            .filter(ImageFilter.BoxBlur(2))
        fond_estime = avant.copy()
        fond_estime.paste(papier, zone[:2])
        travail.paste(fond_estime, (0, 0), voisine_img)
    else:
        voisine_img = None

    rang = banque.lignes.index(cible)
    sauvegarde = (cible["base0"], cible["pente"], list(banque.mots))
    ajoutes = []
    try:
        if penchee:
            cible["base0"], cible["pente"] = cible["base0"] + pente * xref, 0.0
            nouveaux_mots = []
            for m in banque.mots:
                if m[6] != rang:
                    nouveaux_mots.append(m)
                    continue
                lettres = []
                for c, *b in m[5]:
                    br = boite_redressee(b)
                    lettres.append((c,) + br)
                    if tuple(b) in banque.centres and br not in banque.centres:
                        cx, cy = banque.centres[tuple(b)]
                        banque.centres[br] = (cx, cy - decale(cx))
                        ajoutes.append(br)
                nouveaux_mots.append(boite_redressee(m[:4]) + (m[4], lettres, m[6]))
            banque.mots = nouveaux_mots
        resultat = reecrire_ligne(travail, boite_r, mots_r, nouveau, banque, cible, fond, encre)
    finally:
        cible["base0"], cible["pente"] = sauvegarde[0], sauvegarde[1]
        banque.mots = sauvegarde[2]
        for b in ajoutes:
            banque.centres.pop(b, None)
    if resultat is None:
        return None
    if voisine_img is not None:  # l'encre des lignes voisines revient exactement à sa place
        travail.paste(avant, (0, 0), voisine_img)
    # pixels changés, dans la bande de la ligne seulement
    a = np.asarray(avant.convert("L"), dtype=np.int16)
    b = np.asarray(travail.convert("L"), dtype=np.int16)
    change = np.abs(a - b) > 1
    hauteur = boite_r[3] - boite_r[1]
    garde = np.zeros_like(change)
    garde[max(0, boite_r[1] - hauteur // 4):boite_r[3] + hauteur // 4 + 1, max(0, boite_r[0] - hauteur):] = True
    change &= garde
    if not change.any():
        return resultat
    if not penchee:
        image.paste(travail, (0, 0), Image.fromarray((change * 255).astype("uint8")))
        return resultat
    masque = Image.fromarray((change * 255).astype("uint8")).filter(ImageFilter.MaxFilter(3))
    masque = cisailler(masque, -1, Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.6))
    image.paste(cisailler(travail, -1), (0, 0), masque)
    return resultat


def reecrire_ligne(image, boite, mots, nouveau, banque, cible, fond, encre):
    """Réécrit une ligne de scan : mots identiques gardés (pixels d'origine), et dans un mot modifié les lettres
    du début et de la fin qui ne changent pas sont gardées aussi ; seules les lettres nouvelles sont écrites
    (vraies lettres de la page, reconstruites ou dessinées comme la page). Renvoie l'explication, ou None si
    rien ne change. mots : [(x0, y0, x1, y1, mot)] en pixels de l'image."""
    import difflib
    # boîtes exactes des mots dans l'image (lettres découpées), plutôt que celles de l'OCR de la page
    exacts, decoupes = [], []
    for m in mots:
        trouve = banque.lettres_du_mot(m[:4])
        if trouve and trouve[0] == m[4]:
            lettres = trouve[1]
            exacts.append((lettres[0][1], min(l[2] for l in lettres), lettres[-1][3], max(l[4] for l in lettres), m[4]))
            decoupes.append(lettres)
        else:
            exacts.append(m)
            decoupes.append(None)
    mots = exacts
    anciens = [m[4] for m in mots]
    nouveaux = nouveau.split()
    blocs = difflib.SequenceMatcher(None, anciens, nouveaux, autojunk=False).get_opcodes()
    premier = next((b for b in blocs if b[0] != "equal"), None)
    if premier is None:
        return None
    r = banque.preparer(cible, fond, encre, nouveau)
    identiques, remplaces = {}, {}
    for op, i1, i2, j1, j2 in blocs:
        if op == "equal":
            for d in range(i2 - i1):
                identiques[j1 + d] = i1 + d
        elif op == "replace":
            for d in range(min(i2 - i1, j2 - j1)):
                remplaces[j1 + d] = i1 + d
    i_ancien, j_nouveau = premier[1], premier[3]
    haut_bande = max(0, boite[1] - 3)
    bande = image.crop((0, haut_bande, image.width, min(image.height, boite[3] + 3)))  # pixels d'origine

    def recopier(x0, x1, decalage):
        """Colonnes [x0, x1) d'origine décalées de « decalage » pixels (au centième près), à la même hauteur par
        rapport à la ligne d'écriture."""
        x0, x1 = max(0, int(x0)), min(bande.width, int(x1))
        if x1 <= x0:
            return
        dy = banque.base(cible, x0 + decalage) - banque.base(cible, x0)
        # 2 pixels de plus de chaque côté, retirés après le décalage : les bords interpolés avec la couleur de
        # remplissage laisseraient sinon de fines lignes claires aux jointures entre deux morceaux recopiés
        a0, a1 = max(0, x0 - 2), min(bande.width, x1 + 2)
        morceau, (px, py) = decaler(bande.crop((a0, 0, a1, bande.height)), a0 + decalage, haut_bande + dy, fond)
        retrait_g = x0 - a0
        largeur = x1 - x0 + 1
        morceau = morceau.crop((retrait_g, 0, min(morceau.width, retrait_g + largeur), morceau.height))
        image.paste(morceau, (px + retrait_g, py))

    gris_bande = bande.convert("L")
    # boîtes des mots élargies à toute leur encre (l'OCR coupe souvent le bord d'une lettre floue) : un mot recopié
    # ne perd pas un morceau de sa première ou de sa dernière lettre
    import numpy as np
    colonnes = np.asarray(gris_bande, dtype=np.int16).min(axis=0)
    seuil_encre = (sum(fond) + sum(encre)) / 6
    elargis = []
    for n, m in enumerate(mots):
        gauche_max = (mots[n - 1][2] + 1) if n > 0 else max(0, m[0] - int(cible["xh"]))
        droite_max = (mots[n + 1][0] - 1) if n + 1 < len(mots) else min(len(colonnes) - 1, m[2] + int(cible["xh"]))
        x0, x1 = int(m[0]), int(m[2])
        while x0 - 1 > gauche_max and 0 <= x0 - 1 < len(colonnes) and colonnes[x0 - 1] < seuil_encre:
            x0 -= 1
        while x1 + 1 < droite_max and 0 <= x1 + 1 < len(colonnes) and colonnes[x1 + 1] < seuil_encre:
            x1 += 1
        elargis.append((x0, m[1], x1) + tuple(m[3:]))
    mots = elargis

    def decalages(mot):
        """Centre de chaque lettre du mot par rapport à son origine, d'après le modèle de l'écriture."""
        d = [banque.centre_depuis_origine(r, mot[0])]
        for a, b in zip(mot, mot[1:]):
            d.append(d[-1] + banque.distance(r, a, b))
        return d

    def origine_globale(i):
        """Origine d'un ancien mot que l'OCR n'a pas su découper en lettres : le centre de gravité de toute son
        encre (mesuré au centième de pixel) comparé à celui que donne le modèle."""
        x0, y0, x1, y1, mot = mots[i]
        cx, _ = centre_encre(gris_bande, (x0, max(0, y0 - haut_bande), x1, max(1, y1 - haut_bande)))
        m = r["modele"]["metrique_esp"]
        masses = [m.masse(c) for c in mot]
        if sum(masses) <= 0:
            return x0 - banque.centre_depuis_origine(r, mot[0]) + banque.largeur(r, mot[0]) / 2
        return cx - sum(p * d for p, d in zip(masses, decalages(mot))) / sum(masses)

    def centre_lettre(i, rang, mot):
        """Centre de l'encre de la lettre n° rang de l'ancien mot i (déduit de tout le mot s'il n'est pas découpé)."""
        lettres = decoupes[i]
        if lettres is not None and len(lettres) == len(mot):
            b = lettres[rang]
            return banque.centres.get(b[1:5], ((b[1] + b[3]) / 2, 0))[0]
        return origine_globale(i) + decalages(mot)[rang]

    def origine_du_mot(i):
        """Origine de l'ancien mot i, estimée sur ses premières lettres (une seule lettre de forme un peu
        différente dans la police de l'ordinateur ne fausse pas tout le mot)."""
        mot, lettres = anciens[i], decoupes[i]
        if lettres is None or len(lettres) != len(mot):
            return origine_globale(i)
        decalage = banque.centre_depuis_origine(r, mot[0])
        estimations = []
        for t in range(min(4, len(mot))):
            if t:
                decalage += banque.distance(r, mot[t - 1], mot[t])
            estimations.append(centre_lettre(i, t, mot) - decalage)
        return statistics.median(estimations)

    # bords flous (photo, scan flou) : l'encre déborde des boîtes des mots ; un mot recopié emporte ce halo, sans
    # mordre sur le mot voisin
    halo = max(1, int(round(0.3 * cible["xh"])))

    def marge_gauche(k):
        voisin = mots[k - 1][2] if k > 0 else None
        return 1 if voisin is None and halo <= 1 else max(1, min(halo, int((mots[k][0] - voisin) / 2)) if voisin is not None else halo)

    def marge_droite(k):
        voisin = mots[k + 1][0] if k + 1 < len(mots) else None
        return max(1, min(halo, int((voisin - mots[k][2]) / 2)) if voisin is not None else halo)

    # état de l'écriture : centre de la dernière lettre posée (ou origine du premier mot changé)
    etat = {"centre": None, "lettre": None, "origine": None, "decalage": 0.0}
    if i_ancien < len(mots):
        # le premier mot changé part de l'origine de l'ancien (chaque lettre a sa marge : un W commence plus
        # près du bord qu'un B)
        etat["origine"] = origine_du_mot(i_ancien)
        efface = mots[i_ancien][0]
        if j_nouveau < len(nouveaux):  # (sinon : mots supprimés en fin de ligne, rien à écrire)
            neuve = nouveaux[j_nouveau][0]
            efface = min(efface, etat["origine"] + banque.centre_depuis_origine(r, neuve) - banque.largeur(r, neuve) / 2 - 1)
    else:  # mots ajoutés au bout de la ligne
        etat.update(centre=centre_lettre(len(mots) - 1, -1, anciens[-1]), lettre=anciens[-1][-1])
        efface = mots[-1][2] + 1
    fin = max(m[2] for m in mots) + 2 + halo
    effacer(image, (efface - 1, boite[1], fin, boite[3]), fond, encre)

    def place(c, entre_mots):
        """Centre voulu pour la lettre « c » posée après ce qui précède."""
        if etat["lettre"] is None:
            return etat["origine"] + banque.centre_depuis_origine(r, c)
        return etat["centre"] + banque.distance(r, etat["lettre"], c, entre_mots)

    precedent = None  # rang de l'ancien mot recopié juste avant
    for j in range(j_nouveau, len(nouveaux)):
        mot = nouveaux[j]
        k = identiques.get(j)
        entre_mots = etat["lettre"] is not None
        if k is not None:
            if precedent is not None and k == precedent + 1:
                d = etat["decalage"]  # espace d'origine
            else:
                d = place(mot[0], entre_mots) - centre_lettre(k, 0, mot)
            recopier(mots[k][0] - marge_gauche(k), mots[k][2] + marge_droite(k), d)
            etat.update(centre=centre_lettre(k, -1, mot) + d, lettre=mot[-1], decalage=d)
            r["recopiees"] += len(mot)
            precedent = k
            continue
        precedent = None
        ancien = remplaces.get(j)
        lettres = decoupes[ancien] if ancien is not None else None
        if lettres is not None and len(lettres) != len(anciens[ancien]):
            lettres = None  # découpe qui ne correspond pas au mot : le mot entier est réécrit
        if lettres is None:
            centre = banque.ecrire(image, place(mot[0], entre_mots), mot, r)
            etat.update(centre=centre, lettre=mot[-1])
            continue
        vieux = anciens[ancien]
        p = 0
        while p < min(len(vieux), len(mot)) and vieux[p] == mot[p]:
            p += 1
        q = 0
        while q < min(len(vieux), len(mot)) - p and vieux[-1 - q] == mot[-1 - q]:
            q += 1
        if p:  # début du mot gardé tel quel
            d = place(mot[0], entre_mots) - centre_lettre(ancien, 0, vieux)
            recopier(lettres[0][1] - 1, lettres[p - 1][3] + 1, d)
            etat.update(centre=centre_lettre(ancien, p - 1, vieux) + d, lettre=mot[p - 1])
            r["recopiees"] += p
            entre_mots = False
        milieu = mot[p:len(mot) - q]
        if milieu:
            centre = banque.ecrire(image, place(milieu[0], entre_mots), milieu, r)
            etat.update(centre=centre, lettre=milieu[-1])
            entre_mots = False
        if q:  # fin du mot gardée telle quelle
            premiere = len(vieux) - q
            d = place(mot[len(mot) - q], entre_mots) - centre_lettre(ancien, premiere, vieux)
            recopier(lettres[premiere][1] - 1, lettres[-1][3] + 1, d)
            etat.update(centre=centre_lettre(ancien, -1, vieux) + d, lettre=mot[-1])
            r["recopiees"] += q
    banque.finir(image, r)
    return banque.explication(r)
