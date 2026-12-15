"""Icônes de l'interface, dessinées au trait (même épaisseur, même style, quelle que soit la police choisie).

Chaque icône est tracée sur une grille de 24 × 24, en grand puis réduite (bords lissés), dans la couleur
demandée. icone(nom, couleur, taille) renvoie une image Tk gardée en mémoire (à réutiliser telle quelle).
"""
import math

from PIL import Image, ImageDraw

GRAND = 8  # tracé 8 fois plus grand, puis réduit : traits nets et lisses
_CACHE = {}


class Trace:
    def __init__(self, couleur, epaisseur=1.9):
        self.image = Image.new("RGBA", (24 * GRAND, 24 * GRAND), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.image)
        self.c = couleur
        self.w = max(1, round(epaisseur * GRAND))

    @staticmethod
    def _p(points):
        return [(x * GRAND, y * GRAND) for x, y in points]

    def _bouts(self, points):  # extrémités arrondies
        r = self.w / 2
        for x, y in self._p(points):
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=self.c)

    def ligne(self, *points):
        self.d.line(self._p(points), fill=self.c, width=self.w, joint="curve")
        self._bouts(points)

    def forme(self, *points, plein=False):
        pts = self._p(points)
        if plein:
            self.d.polygon(pts, fill=self.c)
        self.d.line(pts + pts[:1], fill=self.c, width=self.w, joint="curve")
        self._bouts(points)

    def rect(self, x0, y0, x1, y1, r=2.5, plein=False):
        self.d.rounded_rectangle((x0 * GRAND, y0 * GRAND, x1 * GRAND, y1 * GRAND), radius=r * GRAND,
                                 outline=self.c, width=self.w, fill=self.c if plein else None)

    def cercle(self, cx, cy, r, plein=False):
        b = ((cx - r) * GRAND, (cy - r) * GRAND, (cx + r) * GRAND, (cy + r) * GRAND)
        if plein:
            self.d.ellipse(b, fill=self.c)
        else:
            self.d.ellipse(b, outline=self.c, width=self.w)

    def arc(self, cx, cy, r, debut, fin):
        """Arc de cercle (angles en degrés, sens des aiguilles d'une montre depuis 3 h)."""
        self.d.arc(((cx - r) * GRAND, (cy - r) * GRAND, (cx + r) * GRAND, (cy + r) * GRAND), debut, fin,
                   fill=self.c, width=self.w)
        for a in (debut, fin):
            self._bouts([(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))])

    def point(self, x, y, r=1.3):
        self.cercle(x, y, r, plein=True)


def _page(t, x0=5, x1=19):
    t.forme((x0, 3), (x1 - 5, 3), (x1, 8), (x1, 21), (x0, 21))
    t.ligne((x1 - 5, 3), (x1 - 5, 8), (x1, 8))


def _rotation(t, sens):
    """Flèche en rond : vers la gauche (sens < 0) ou vers la droite."""
    if sens < 0:
        t.arc(12, 13, 7.5, 225, 495)
        x, y = 12 + 7.5 * math.cos(math.radians(225)), 13 + 7.5 * math.sin(math.radians(225))
        t.ligne((x, y - 5.5), (x, y), (x + 5.5, y))
    else:
        t.arc(12, 13, 7.5, 45, 315)
        x, y = 12 + 7.5 * math.cos(math.radians(315)), 13 + 7.5 * math.sin(math.radians(315))
        t.ligne((x, y - 5.5), (x, y), (x - 5.5, y))


def _engrenage(t, r_ext=9.5, r_int=7, dents=8):
    pts = []
    for k in range(dents * 4):
        a = 2 * math.pi * k / (dents * 4)
        r = r_ext if (k % 4) in (1, 2) else r_int
        pts.append((12 + r * math.cos(a), 12 + r * math.sin(a)))
    t.forme(*pts)
    t.cercle(12, 12, 3)


def _bulle(t):
    t.forme((5, 4), (19, 4), (21, 6), (21, 14), (19, 16), (11, 16), (6, 20.5), (6, 16), (5, 16), (3, 14), (3, 6))


def _surligneur(t):
    t.ligne((9, 11), (3.5, 16.5), (3.5, 20), (11.5, 20), (14.5, 17))
    t.forme((14, 4), (21, 11), (15.5, 16.5), (8.5, 9.5))


def _ciseaux(t):
    t.cercle(6, 6, 3)
    t.cercle(6, 18, 3)
    t.ligne((20, 4), (8.2, 15.8))
    t.ligne((14.5, 14.5), (20, 20))
    t.ligne((8.2, 8.2), (12, 12))


def _enregistrer(t, x=0, y=0, k=1.0):
    def p(a, b):
        return x + a * k, y + b * k
    t.forme(p(4, 4), p(16, 4), p(20, 8), p(20, 20), p(4, 20))
    t.ligne(p(8, 4), p(8, 9), p(15, 9), p(15, 4))
    t.ligne(p(7.5, 20), p(7.5, 14), p(16.5, 14), p(16.5, 20))


def _plateau_fleche(t, haut):
    t.ligne((4, 15), (4, 20), (20, 20), (20, 15))
    t.ligne((12, 3.5), (12, 15))
    if haut:
        t.ligne((7, 8.5), (12, 3.5), (17, 8.5))
    else:
        t.ligne((7, 10), (12, 15), (17, 10))


def _dossier(t):
    t.forme((3, 19), (3, 5), (9, 5), (11, 7.5), (21, 7.5), (21, 19))


DESSINS = {
    # fichier
    "fichier": lambda t: _page(t),
    "ouvrir": lambda t: (t.ligne((3, 18), (3, 5), (9, 5), (11, 7.5), (19, 7.5), (19, 10.5)),
                         t.forme((3, 19), (6.5, 11), (22, 11), (18.5, 19))),
    "recents": lambda t: (t.cercle(12, 12, 9), t.ligne((12, 7), (12, 12), (15.5, 14))),
    "enregistrer": lambda t: _enregistrer(t),
    "enregistrer_sous": lambda t: _plateau_fleche(t, False),
    "tout_enregistrer": lambda t: (t.ligne((8, 3), (19, 3), (22, 6), (22, 16)), _enregistrer(t, -1.5, 2.5, 0.88)),
    "renommer": lambda t: (t.forme((15.5, 3.5), (20.5, 8.5), (9, 20), (4, 20), (4, 15)), t.ligne((13, 6), (18, 11)),
                           t.ligne((14, 20.5), (21, 20.5))),
    "imprimer": lambda t: (t.ligne((6.5, 9), (6.5, 3), (17.5, 3), (17.5, 9)),
                           t.ligne((6.5, 17), (4, 17), (3, 16), (3, 10), (4, 9), (20, 9), (21, 10), (21, 16),
                                   (20, 17), (17.5, 17)),
                           t.forme((6.5, 13.5), (17.5, 13.5), (17.5, 21), (6.5, 21))),
    "fermer": lambda t: (t.ligne((6, 6), (18, 18)), t.ligne((18, 6), (6, 18))),
    "tout_fermer": lambda t: (t.rect(3, 3, 21, 21), t.ligne((8.5, 8.5), (15.5, 15.5)), t.ligne((15.5, 8.5), (8.5, 15.5))),
    # organiser, pages
    "combiner": lambda t: (t.rect(2.5, 3, 9.5, 10, 1.5), t.rect(2.5, 14, 9.5, 21, 1.5), t.rect(14.5, 6.5, 21.5, 17.5, 1.5),
                           t.ligne((9.5, 6.5), (12, 6.5), (12, 17.5), (9.5, 17.5)), t.ligne((12, 12), (14.5, 12))),
    "fractionner": _ciseaux,
    "extraire": lambda t: (t.ligne((14, 21), (4, 21), (4, 3), (12, 3), (16, 7), (16, 10)),
                           t.ligne((9, 15.5), (21.5, 15.5)), t.ligne((18, 12), (21.5, 15.5), (18, 19))),
    "inserer": lambda t: (_page(t), t.ligne((12, 11), (12, 17.5)), t.ligne((8.75, 14.25), (15.25, 14.25))),
    "pivoter_gauche": lambda t: _rotation(t, -1),
    "pivoter_droite": lambda t: _rotation(t, 1),
    "page_blanche": lambda t: _page(t),
    "supprimer": lambda t: (t.ligne((3.5, 6), (20.5, 6)), t.ligne((9, 6), (9, 3.5), (15, 3.5), (15, 6)),
                            t.ligne((5.5, 6), (6.8, 21), (17.2, 21), (18.5, 6)),
                            t.ligne((10, 10.5), (10, 16.5)), t.ligne((14, 10.5), (14, 16.5))),
    "organiser": lambda t: (t.rect(3, 3, 10.5, 10.5, 1.5), t.rect(13.5, 3, 21, 10.5, 1.5),
                            t.rect(3, 13.5, 10.5, 21, 1.5), t.rect(13.5, 13.5, 21, 21, 1.5)),
    "pages": lambda t: (t.ligne((8, 3), (16, 3), (20, 7), (20, 17)), t.forme((4, 7), (12, 7), (16, 11), (16, 21), (4, 21))),
    # commentaires
    "commentaires": _bulle,
    "note": _bulle,
    "liste": lambda t: (t.ligne((9, 6), (21, 6)), t.ligne((9, 12), (21, 12)), t.ligne((9, 18), (21, 18)),
                        t.point(4, 6, 1.5), t.point(4, 12, 1.5), t.point(4, 18, 1.5)),
    "surligner": _surligneur,
    "copier": lambda t: (t.rect(8, 8, 21, 21), t.ligne((4.5, 16), (3, 16), (3, 3), (16, 3), (16, 4.5))),
    # document
    "document": lambda t: _engrenage(t),
    "ocr": lambda t: (t.ligne((3, 7.5), (3, 3), (7.5, 3)), t.ligne((16.5, 3), (21, 3), (21, 7.5)),
                      t.ligne((21, 16.5), (21, 21), (16.5, 21)), t.ligne((7.5, 21), (3, 21), (3, 16.5)),
                      t.ligne((7.5, 8.5), (16.5, 8.5)), t.ligne((7.5, 12), (16.5, 12)), t.ligne((7.5, 15.5), (13, 15.5))),
    "signet": lambda t: t.forme((6, 3), (18, 3), (18, 21), (12, 16.5), (6, 21)),
    "proprietes": lambda t: (t.cercle(12, 12, 9), t.ligne((12, 11), (12, 16.5)), t.point(12, 7.5, 1.4)),
    "reduire": lambda t: (t.ligne((4, 14), (10, 14), (10, 20)), t.ligne((20, 10), (14, 10), (14, 4)),
                          t.ligne((14, 10), (21, 3)), t.ligne((3, 21), (10, 14))),
    "proteger": lambda t: (t.rect(4.5, 11, 19.5, 21, 2), t.arc(12, 8.5, 4, 180, 360),
                           t.ligne((8, 8.5), (8, 11)), t.ligne((16, 8.5), (16, 11)), t.point(12, 16, 1.4)),
    "images": lambda t: (t.rect(3, 3, 21, 21), t.cercle(9, 9, 2), t.ligne((21, 15), (16, 10), (5, 21))),
    "defaut": lambda t: t.forme(*[(12 + (9.5 if k % 2 == 0 else 4.2) * math.cos(math.radians(-90 + 36 * k)),
                                   12.8 + (9.5 if k % 2 == 0 else 4.2) * math.sin(math.radians(-90 + 36 * k)))
                                  for k in range(10)]),
    "clavier": lambda t: (t.rect(2, 5.5, 22, 18.5, 2), t.ligne((7, 14.5), (17, 14.5)),
                          *[t.point(x, 9.8, 1.1) for x in (6, 9.3, 12.6, 15.9, 19)]),
    # anonymiser
    "anonymiser": lambda t: (t.cercle(7, 14, 4, plein=True), t.cercle(17, 14, 4, plein=True),
                             t.ligne((11, 13), (13, 13)), t.ligne((3, 13), (2, 8.5)), t.ligne((21, 13), (22, 8.5)),
                             t.ligne((3.5, 7), (20.5, 7))),
    "exporter": lambda t: _plateau_fleche(t, True),
    "options": lambda t: (t.ligne((3, 6), (21, 6)), t.ligne((3, 12), (21, 12)), t.ligne((3, 18), (21, 18)),
                          t.cercle(8, 6, 2.3, plein=True), t.cercle(16, 12, 2.3, plein=True),
                          t.cercle(10, 18, 2.3, plein=True)),
    "dossier": _dossier,
    "voir": lambda t: (t.forme(*[(12 + 10 * math.cos(math.radians(a)),
                                  12 + 6.5 * math.sin(math.radians(a)) * abs(math.sin(math.radians(a))) ** 0.2)
                                 for a in range(0, 360, 15)]), t.cercle(12, 12, 3)),
    "remettre": lambda t: _rotation(t, -1),
    "retour": lambda t: (t.ligne((19.5, 12), (4.5, 12)), t.ligne((10.5, 6), (4.5, 12), (10.5, 18))),
    # interface
    "personnaliser": lambda t: _engrenage(t),
    "panneau": lambda t: (t.rect(3, 4, 21, 20), t.ligne((9.5, 4), (9.5, 20))),
    "chevron_bas": lambda t: t.ligne((6, 9), (12, 15), (18, 9)),
    "chevron_droite": lambda t: t.ligne((9, 6), (15, 12), (9, 18)),
    "chevron_gauche": lambda t: t.ligne((15, 6), (9, 12), (15, 18)),
    "liasse": lambda t: (t.forme((8, 2.5), (19, 2.5), (19, 17.5), (8, 17.5)), t.ligne((5, 6), (5, 21), (16, 21)),
                         t.ligne((11, 7), (16, 7)), t.ligne((11, 10.5), (16, 10.5)), t.ligne((11, 14), (14, 14))),
    "png": lambda t: (t.rect(3, 3, 21, 21), t.cercle(9, 9, 2), t.ligne((21, 15), (16, 10), (5, 21))),
    "page": lambda t: _page(t),
    # palette d'outils du lecteur
    "lire": lambda t: t.forme((4, 4), (11, 21), (13.5, 13.5), (21, 11)),
    "texte": lambda t: (t.ligne((3, 6.5), (3, 4), (14, 4), (14, 6.5)), t.ligne((8.5, 4), (8.5, 17)),
                        t.ligne((6.5, 17), (10.5, 17)), t.forme((19, 9.5), (21.5, 12), (15, 18.5), (12.5, 19), (13, 16.5))),
    "souligner": lambda t: (t.ligne((7, 3.5), (7, 10)), t.arc(12, 10, 5, 0, 180), t.ligne((17, 10), (17, 3.5)),
                            t.ligne((5, 20.5), (19, 20.5))),
    "barrer": lambda t: (t.ligne((16.5, 4), (10, 4)), t.arc(10, 7.5, 3.5, 90, 270),
                         t.arc(13, 16, 4, -90, 90), t.ligne((13, 20), (6.5, 20)), t.ligne((3.5, 12), (20.5, 12))),
    "ecrire": lambda t: (t.ligne((4, 7), (4, 4), (20, 4), (20, 7)), t.ligne((12, 4), (12, 20)), t.ligne((8.5, 20), (15.5, 20))),
    "dessin": lambda t: (t.forme((16, 3.5), (20.5, 8), (8.5, 20), (3.5, 20.5), (4, 15.5)), t.ligne((13.5, 6), (18, 10.5))),
    "cadre": lambda t: t.rect(3, 5, 21, 19, 1.5),
    "cercle": lambda t: t.cercle(12, 12, 9),
    "fleche": lambda t: (t.ligne((5, 19), (19, 5)), t.ligne((9, 5), (19, 5), (19, 15))),
    "tampon": lambda t: (t.ligne((5, 21.5), (19, 21.5)), t.rect(4, 13, 20, 18, 2),
                         t.ligne((10, 13), (10, 10), (8.8, 7.5)), t.ligne((14, 13), (14, 10), (15.2, 7.5)),
                         t.arc(12, 5.5, 3.2, 150, 390)),
    "signer": lambda t: (t.ligne((3, 15), (5.5, 9), (8, 15.5), (10.5, 10), (13, 15.5), (15.5, 12), (17.5, 14), (21, 12)),
                         t.ligne((3, 20), (21, 20))),
    "formulaire": lambda t: (t.rect(3, 3, 21, 21), t.ligne((7.5, 12), (10.8, 15.3), (16.5, 9))),
    "gomme": lambda t: (t.forme((13, 3.5), (21, 11.5), (12.5, 20), (4.5, 12)), t.ligne((8.75, 7.75), (16.75, 15.75)),
                        t.ligne((9, 21), (21, 21))),
    # nouvelles commandes
    "remplacer": lambda t: (t.cercle(9.5, 9.5, 6), t.ligne((14, 14), (19, 19)),
                            t.ligne((14, 21), (21, 21)), t.ligne((18.5, 18.5), (21, 21), (18.5, 23.5))),
    "numeroter": lambda t: (_page(t), t.ligne((10, 17.5), (16, 17.5)), t.ligne((13, 14), (13, 17.5))),
    "comparer": lambda t: (t.rect(2.5, 4, 10.5, 20, 1.5), t.rect(13.5, 4, 21.5, 20, 1.5),
                           t.ligne((5, 9), (8, 9)), t.ligne((16, 9), (19, 9)), t.ligne((16, 13), (19, 13))),
    "aligner": lambda t: (t.ligne((4, 3), (4, 21)), t.rect(7, 5, 19, 10, 1), t.rect(7, 14, 14, 19, 1)),
    "bordereau": lambda t: (_page(t), t.ligne((8, 11), (16, 11)), t.ligne((8, 14.5), (16, 14.5)),
                            t.ligne((8, 18), (13, 18))),
}


def image(nom, couleur, taille):
    """Image PIL (RGBA) de l'icône."""
    t = Trace(couleur)
    DESSINS.get(nom, DESSINS["page"])(t)
    return t.image.resize((taille, taille), Image.LANCZOS)


def icone(nom, couleur, taille):
    """Image Tk de l'icône (gardée en mémoire : la même image sert partout)."""
    cle = (nom, couleur, taille)
    if cle not in _CACHE:
        from PIL import ImageTk
        _CACHE[cle] = ImageTk.PhotoImage(image(nom, couleur, taille))
    return _CACHE[cle]
