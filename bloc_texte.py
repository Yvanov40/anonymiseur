"""Bloc de texte modifiable « comme dans PowerPoint » sur une page PDF numérique.

Le texte est tenu ici lettre par lettre, chaque lettre avec son style (la police, la taille et la couleur du
morceau d'origine). La mise en page (retours à la ligne dans le cadre, alignement, interligne d'origine) est
calculée avec les vraies mesures de la police : l'aperçu pendant la saisie et le texte écrit dans le PDF sont
donc identiques, à la même place. Le cadre se déplace et s'étire par ses bords.
"""

import pymupdf

ESPACES = "  "


class Style:
    """Police, taille et couleur d'un morceau d'origine. La police est celle du PDF (reprise telle quelle) ; une
    lettre tapée qui n'y figure pas est écrite avec la même police de l'ordinateur, sinon la plus proche."""

    def __init__(self, document, morceau):
        self.document, self.morceau = document, morceau
        self.taille, self.couleur = morceau.taille, morceau.couleur
        self._largeurs, self._choix = {}, {}
        reprise = document.police_reconstruite(morceau) if hasattr(document, "police_reconstruite") else None
        if reprise is not None:
            self.nom, self.tampon = reprise
            self.explication = f"police d’origine « {morceau.police.split('+', 1)[-1]} » (celle du PDF)"
        else:
            self.nom, self.tampon, self.explication = document.police_pour(morceau, morceau.texte)
        self.police = _police(self.nom, self.tampon)
        self._secours = None
        self.utilisees = set()

    def secours(self, c):
        """Police pour une lettre absente de la police d'origine."""
        nom, tampon, explication = self.document.police_pour(self.morceau, c)
        police = _police(nom, tampon)
        if not police.has_glyph(ord(c)):
            nom, tampon = "Uhelv", pymupdf.Font("helv").buffer  # intégrée en entier : €, œ, ’… bien écrits
            police, explication = _police(nom, tampon), "police standard (lettre absente des autres polices)"
        return nom, tampon, police, explication

    def choix(self, c):
        """(nom, données, police, explication) pour écrire la lettre c."""
        if c not in self._choix:
            if c in ESPACES or self.police.has_glyph(ord(c)):
                self._choix[c] = (self.nom, self.tampon, self.police, self.explication)
            else:
                self._choix[c] = self.secours(c)
        return self._choix[c]

    def largeur(self, c):
        if c not in self._largeurs:
            if c == "\n":
                self._largeurs[c] = 0.0
            elif c in ESPACES and not self.police.has_glyph(32):
                # police réduite sans espace (Word n'en dessine pas) : largeur d'une espace du même style
                from edition_pdf import police_standard, style_police
                famille, gras, italique = style_police(self.morceau.police, self.morceau.flags)
                std = _police(police_standard(famille, self.morceau.flags, gras, italique), None)
                self._largeurs[c] = std.text_length(" ", fontsize=self.taille)
            else:
                self._largeurs[c] = self.choix(c)[2].text_length(c, fontsize=self.taille)
        return self._largeurs[c]

    def sait_ecrire(self, c):
        return True

    def description(self):
        """(famille, gras, italique) affichés dans la barre de mise en forme."""
        if getattr(self, "choisi", None):
            return self.choisi
        from edition_pdf import style_police
        famille, gras, italique = style_police(self.morceau.police, self.morceau.flags)
        nom = self.morceau.police.split("+", 1)[-1]
        nom = nom.split("-")[0].split(",")[0]
        return nom, gras, italique

    def variante(self, famille=None, taille=None, gras=None, italique=None):
        """Même style avec une autre police (famille de FAMILLES), une autre taille, en gras / italique ou non."""
        import copy
        from edition_pdf import police_choisie
        v = copy.copy(self)
        v._largeurs, v._choix, v._secours, v.utilisees = {}, {}, None, set()
        if taille:
            v.taille = float(taille)
        if famille is not None or gras is not None or italique is not None:
            actuelle, g, i = self.description()
            famille = famille or getattr(self, "famille_cle", None) or actuelle
            g = g if gras is None else gras
            i = i if italique is None else italique
            v.nom, v.tampon, v.explication = police_choisie(famille, g, i)
            v.police = _police(v.nom, v.tampon)
            v.famille_cle = famille
            v.choisi = (libelle_famille(famille), g, i)
        return v


_POLICES = {}


def libelle_famille(cle):
    from edition_pdf import FAMILLES
    return next((libelle for libelle, k in FAMILLES if k == cle), cle)


def _police(nom, tampon):
    cle = (nom, len(tampon) if tampon else 0)
    if cle not in _POLICES:
        _POLICES[cle] = pymupdf.Font(fontbuffer=tampon) if tampon is not None else pymupdf.Font(nom)
    return _POLICES[cle]


class LigneAffichee:
    """Une ligne mise en page : lettres [debut, fin[, abscisse de chaque bord de lettre, ligne de base."""

    def __init__(self, debut, fin, xs, base):
        self.debut, self.fin, self.xs, self.base = debut, fin, xs, base


class BlocTexte:
    def __init__(self, document, bloc):
        self.document, self.bloc = document, bloc
        self.page = bloc.page
        self.styles, self.lettres = [], []  # lettres : [caractère, n° de style]
        par_morceau = {}
        for k, ligne in enumerate(bloc.lignes):
            if k:
                self.lettres.append(["\n", self.lettres[-1][1]])
            for avant, m in zip([None] + ligne[:-1], ligne):
                if id(m) not in par_morceau:
                    par_morceau[id(m)] = len(self.styles)
                    self.styles.append(Style(document, m))
                s = par_morceau[id(m)]
                if avant is not None and self.lettres and self.lettres[-1][0] != " " and not m.texte.startswith(" ") \
                        and m.rect.x0 - avant.rect.x1 > m.rect.height * 0.15:
                    self.lettres.append([" ", s])
                self.lettres += [[c, s] for c in m.texte]
        premier = bloc.lignes[0][0]
        # interligne et place de la première ligne de base : ceux d'origine
        bases = [l[0].origine[1] for l in bloc.lignes]
        self.pas = (bases[-1] - bases[0]) / (len(bases) - 1) if len(bases) > 1 else premier.taille * 1.2
        self.montee = premier.origine[1] - bloc.rect.y0
        self.alignement = self._alignement()
        r = bloc.rect
        self.x0, self.y0 = r.x0, r.y0
        # bloc qui commence au milieu d'une ligne (phrase après une autre, alinéa) : sa première ligne garde son
        # départ, les suivantes partent du bord du cadre
        self.retrait = max(0.0, bloc.rect_ligne(0).x0 - r.x0) if len(bloc.lignes) > 1 else 0.0
        if self.retrait < 1.0:
            self.retrait = 0.0
        largeur_utile = max(self._largeur_ligne(l) + (self.retrait if k == 0 else 0)
                            for k, l in enumerate(self._lignes_dures()))
        self.largeur = max(r.width, largeur_utile) + 0.5
        self.hauteur_min = 0.0  # cadre agrandi vers le bas à la main
        self._refondre()
        self.origine = self.texte
        self.cadre_origine = (self.x0, self.y0, self.largeur)
        self.curseur = len(self.lettres)
        self.mis_en_forme = False  # police, taille, alignement ou retrait changés à la main
        self.ancre = None  # début de la sélection (None : pas de sélection)
        self._annuler, self._retablir = [], []

    # ------------------------------------------------------------ état

    @property
    def texte(self):
        return "".join(c for c, _s in self.lettres)

    @property
    def change(self):
        return (self.texte != self.origine or (self.x0, self.y0, self.largeur) != self.cadre_origine
                or self.mis_en_forme)

    def explication(self):
        textes = []
        for c, st in self.lettres:
            if c not in ESPACES and c != "\n":
                textes.append(self.styles[st].choix(c)[3])
        textes = list(dict.fromkeys(textes))
        return "; ".join(textes) if textes else "texte effacé"

    # ------------------------------------------------------------ mise en page

    def _alignement(self):
        lignes = [self.bloc.rect_ligne(i) for i in range(len(self.bloc.lignes))]
        if len(lignes) < 2:
            return "gauche"
        departs = [l.x0 for l in lignes]
        if departs[0] - min(departs[1:]) > 1.0:  # première ligne commencée plus loin (retrait) : pas comptée
            departs = departs[1:]
        g = max(departs) - min(departs)
        d = max(l.x1 for l in lignes[:-1]) - min(l.x1 for l in lignes[:-1])
        centres = [(l.x0 + l.x1) / 2 for l in lignes]
        if g < 1.5 and d < 1.5 and len(lignes) > 2:
            return "justifie"
        if g < 1.5:
            return "gauche"
        if max(l.x1 for l in lignes) - min(l.x1 for l in lignes) < 1.5:
            return "droite"
        if max(centres) - min(centres) < 1.5:
            return "centre"
        return "gauche"

    def _lignes_dures(self):
        lignes, courante = [], []
        for lettre in self.lettres:
            if lettre[0] == "\n":
                lignes.append(courante)
                courante = []
            else:
                courante.append(lettre)
        lignes.append(courante)
        return lignes

    def _largeur_ligne(self, lettres):
        fin = len(lettres)
        while fin and lettres[fin - 1][0] in ESPACES:
            fin -= 1
        return sum(self.styles[s].largeur(c) for c, s in lettres[:fin])

    def _refondre(self):
        """Fins de ligne qui ne font que suivre la largeur du cadre : elles deviennent des espaces, et le paragraphe
        se réorganise d'un seul tenant quand on écrit ou qu'on tire le cadre (comme une zone de texte). On ne le
        fait que si la mise en page retrouve exactement les lignes d'origine."""
        retours = [i for i, (c, _s) in enumerate(self.lettres) if c == "\n"]
        if not retours:
            return
        avant = self._lignes_dures()
        essai = [list(l) for l in self.lettres]
        for i in retours:
            precedent = essai[i - 1][0] if i else ""
            suivant = essai[i + 1][0] if i + 1 < len(essai) else ""
            if precedent.strip() and suivant.strip() and precedent not in ":;" and suivant not in "•-–—*":
                essai[i][0] = " "
        sauve = self.lettres
        self.lettres = essai
        apres = [_sans_espace_final(self.lettres[l.debut:l.fin]) for l in self.mise_en_page()]
        if apres != [_sans_espace_final(l) for l in avant]:
            self.lettres = sauve

    def mise_en_page(self):
        """Lignes affichées, avec l'abscisse de chaque bord de lettre (points de la page)."""
        lignes = []
        largeur = self.largeur
        n = len(self.lettres)
        debut = 0
        k = 0
        while True:
            # une ligne : jusqu'au retour, ou jusqu'à ce que la largeur soit dépassée
            retrait = self.retrait if k == 0 else 0.0
            largeur = self.largeur - retrait
            x = 0.0
            coupure = None  # après la dernière espace de la ligne
            i = debut
            fin_paragraphe = False
            while i < n:
                c, s = self.lettres[i]
                if c == "\n":
                    fin_paragraphe = True
                    break
                w = self.styles[s].largeur(c)
                if c not in ESPACES and x + w > largeur and i > debut:
                    if coupure is not None:
                        i = coupure
                    break
                x += w
                i += 1
                if c in ESPACES:
                    coupure = i
            fin = i
            if i >= n:
                fin_paragraphe = True
            xs = [0.0]
            for c, s in self.lettres[debut:fin]:
                xs.append(xs[-1] + self.styles[s].largeur(c))
            pleine = self._largeur_ligne(self.lettres[debut:fin])
            decalage, extra = 0.0, 0.0
            derniers = fin  # sans les espaces de fin de ligne
            while derniers > debut and self.lettres[derniers - 1][0] in ESPACES:
                derniers -= 1
            if self.alignement == "centre":
                decalage = (largeur - pleine) / 2
            elif self.alignement == "droite":
                decalage = largeur - pleine
            elif self.alignement == "justifie" and not fin_paragraphe:
                interieur = sum(1 for j in range(debut, derniers) if self.lettres[j][0] in ESPACES)
                if interieur:
                    extra = max(0.0, largeur - pleine) / interieur
            if extra:
                xs = [0.0]
                for j in range(debut, fin):
                    c, s = self.lettres[j]
                    xs.append(xs[-1] + self.styles[s].largeur(c) + (extra if c in ESPACES and j < derniers else 0))
            xs = [self.x0 + retrait + decalage + v for v in xs]
            lignes.append(LigneAffichee(debut, fin, xs, self.y0 + self.montee + k * self.pas))
            k += 1
            if i >= n:
                break
            debut = i + 1 if self.lettres[i][0] == "\n" else i
            if debut >= n and self.lettres[i][0] == "\n":  # texte qui finit par un retour : ligne vide en dessous
                lignes.append(LigneAffichee(n, n, [self.x0], self.y0 + self.montee + k * self.pas))
                break
        return lignes

    def cadre(self):
        """(x0, y0, x1, y1) du cadre, en points de la page."""
        lignes = self.mise_en_page()
        descente = max((self.styles[s].taille for _c, s in self.lettres), default=self.pas) * 0.3
        bas = lignes[-1].base + descente
        return self.x0, self.y0, self.x0 + self.largeur, max(bas, self.y0 + self.hauteur_min)

    # ------------------------------------------------------------ curseur

    def ligne_du(self, i, lignes=None):
        lignes = lignes or self.mise_en_page()
        for k, l in enumerate(lignes):
            if i < l.fin or (i == l.fin and (k == len(lignes) - 1 or lignes[k + 1].debut > i)):
                if i >= l.debut:
                    return k
        return len(lignes) - 1

    def position(self, i):
        """(x, haut, bas) du curseur placé avant la lettre i."""
        lignes = self.mise_en_page()
        l = lignes[self.ligne_du(i, lignes)]
        x = l.xs[min(max(0, i - l.debut), len(l.xs) - 1)]
        taille = self._taille_autour(i)
        return x, l.base - taille * 0.9, l.base + taille * 0.25

    def _taille_autour(self, i):
        if not self.lettres:
            return self.styles[0].taille
        return self.styles[self.lettres[min(max(0, i - 1), len(self.lettres) - 1)][1]].taille

    def indice_sous(self, x, y):
        lignes = self.mise_en_page()
        k = min(range(len(lignes)), key=lambda j: abs(lignes[j].base - self.pas * 0.3 - y))
        l = lignes[k]
        meilleur = l.debut
        for j in range(l.fin - l.debut + 1):
            if abs(l.xs[j] - x) < abs(l.xs[meilleur - l.debut] - x):
                meilleur = l.debut + j
        return meilleur

    def selection(self):
        if self.ancre is None or self.ancre == self.curseur:
            return None
        return min(self.ancre, self.curseur), max(self.ancre, self.curseur)

    def rectangles_selection(self):
        sel = self.selection()
        if sel is None:
            return []
        a, b = sel
        rects = []
        for l in self.mise_en_page():
            d, f = max(a, l.debut), min(b, l.fin)
            if d < f or (d == f and a <= l.fin < b):
                x0 = l.xs[d - l.debut]
                x1 = l.xs[f - l.debut] if f > d else x0 + 3
                taille = self._taille_autour(max(d + 1, l.debut + 1))
                rects.append((x0, l.base - taille * 0.9, x1, l.base + taille * 0.25))
        return rects

    # ------------------------------------------------------------ modifications

    def memoriser(self):
        self._annuler.append(self._etat())
        self._annuler = self._annuler[-200:]
        self._retablir.clear()

    def _remettre(self, etat):
        (self.lettres, self.curseur, self.ancre, (self.x0, self.y0, self.largeur, self.hauteur_min),
         (self.alignement, self.retrait)) = etat

    def _etat(self):
        return ([list(l) for l in self.lettres], self.curseur, self.ancre,
                (self.x0, self.y0, self.largeur, self.hauteur_min), (self.alignement, self.retrait))

    def annuler(self):
        if self._annuler:
            self._retablir.append(self._etat())
            self._remettre(self._annuler.pop())
            return True
        return False

    def retablir(self):
        if self._retablir:
            self._annuler.append(self._etat())
            self._remettre(self._retablir.pop())
            return True
        return False

    def _style_a(self, i):
        if not self.lettres:
            return 0
        if i > 0:
            return self.lettres[i - 1][1]
        return self.lettres[0][1]

    def effacer_selection(self):
        sel = self.selection()
        if sel is None:
            return False
        a, b = sel
        del self.lettres[a:b]
        self.curseur, self.ancre = a, None
        return True

    def inserer(self, texte, memoriser=True):
        if memoriser:
            self.memoriser()
        self.effacer_selection()
        texte = texte.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
        s = self._style_a(self.curseur)
        nouvelles = [[c, s] for c in texte]
        self.lettres[self.curseur:self.curseur] = nouvelles
        self.curseur += len(nouvelles)
        self.ancre = None

    def effacer(self, vers_avant=False, mot=False):
        self.memoriser()
        if self.effacer_selection():
            return
        if vers_avant:
            fin = self.limite_mot(self.curseur, 1) if mot else min(len(self.lettres), self.curseur + 1)
            del self.lettres[self.curseur:fin]
        else:
            debut = self.limite_mot(self.curseur, -1) if mot else max(0, self.curseur - 1)
            del self.lettres[debut:self.curseur]
            self.curseur = debut

    def limite_mot(self, i, sens):
        n = len(self.lettres)
        if sens > 0:
            while i < n and not self.lettres[i][0].isalnum():
                i += 1
            while i < n and self.lettres[i][0].isalnum():
                i += 1
        else:
            while i > 0 and not self.lettres[i - 1][0].isalnum():
                i -= 1
            while i > 0 and self.lettres[i - 1][0].isalnum():
                i -= 1
        return i

    def mot_autour(self, i):
        return self.limite_mot(min(i + 1, len(self.lettres)), -1), self.limite_mot(max(i - 1, 0), 1)

    def aller(self, i, etendre=False):
        i = max(0, min(len(self.lettres), i))
        if etendre:
            if self.ancre is None:
                self.ancre = self.curseur
        else:
            self.ancre = None
        self.curseur = i

    def aller_ligne(self, sens, etendre=False):
        lignes = self.mise_en_page()
        k = self.ligne_du(self.curseur, lignes)
        x, _h, _b = self.position(self.curseur)
        cible = k + sens
        if cible < 0:
            return self.aller(0, etendre)
        if cible >= len(lignes):
            return self.aller(len(self.lettres), etendre)
        l = lignes[cible]
        meilleur = min(range(l.fin - l.debut + 1), key=lambda j: abs(l.xs[j] - x))
        self.aller(l.debut + meilleur, etendre)

    def debut_fin_ligne(self, fin, etendre=False):
        lignes = self.mise_en_page()
        l = lignes[self.ligne_du(self.curseur, lignes)]
        self.aller(l.fin if fin else l.debut, etendre)

    # ------------------------------------------------------------ mise en forme

    def style_courant(self):
        """Style des lettres choisies (ou de la lettre avant le curseur)."""
        sel = self.selection()
        i = sel[0] if sel else max(0, self.curseur - 1)
        if not self.lettres:
            return self.styles[0]
        return self.styles[self.lettres[min(i, len(self.lettres) - 1)][1]]

    def mettre_en_forme(self, **changes):
        """Police (famille=…), taille, gras, italique appliqués à la sélection, ou à tout le bloc sans sélection.
        Une étape à annuler."""
        self.memoriser()
        sel = self.selection()
        debut, fin = sel if sel else (0, len(self.lettres))
        nouveaux = {}
        for j in range(debut, fin):
            s = self.lettres[j][1]
            if s not in nouveaux:
                self.styles.append(self.styles[s].variante(**changes))
                nouveaux[s] = len(self.styles) - 1
            self.lettres[j][1] = nouveaux[s]
        self.mis_en_forme = True

    def aligner(self, alignement):
        self.memoriser()
        self.alignement = alignement
        self.mis_en_forme = True

    def changer_retrait(self, ecart):
        """Retrait de la première ligne augmenté (ou réduit) de `ecart` points, jamais négatif."""
        self.memoriser()
        self.retrait = max(0.0, min(self.largeur * 0.8, self.retrait + ecart))
        self.mis_en_forme = True

    def deplacer(self, dx, dy):
        self.x0 += dx
        self.y0 += dy

    def etirer(self, bord, x, y, page_rect=None):
        """Bord tiré (« g », « d », « h », « b » ou un coin « hg », « bd »…) jusqu'au point (x, y) de la page."""
        mini = max(self.styles[s].largeur("M") for s in range(len(self.styles))) * 2
        x1 = self.x0 + self.largeur
        _, _, _, bas = self.cadre()
        if "d" in bord:
            self.largeur = max(mini, x - self.x0)
        if "g" in bord:
            nouveau = min(x, x1 - mini)
            self.largeur = x1 - nouveau
            self.x0 = nouveau
        if "h" in bord:
            nouveau = min(y, bas - self.pas)
            self.hauteur_min = max(0.0, self.hauteur_min - (nouveau - self.y0))
            self.y0 = nouveau
        if "b" in bord:
            self.hauteur_min = max(0.0, y - self.y0)

    # ------------------------------------------------------------ écriture

    def morceaux(self):
        """[(x, ligne de base, texte, nom, données, taille, couleur)] : chaque mot écrit à sa place exacte (les
        espaces ne sont pas écrites : certaines polices du PDF n'en ont pas le dessin)."""
        resultat = []
        for l in self.mise_en_page():
            j, fin = l.debut, l.fin
            while j < fin:
                c, s = self.lettres[j]
                if c in ESPACES:
                    j += 1
                    continue
                nom, tampon, _p, _e = self.styles[s].choix(c)
                k = j + 1
                while k < fin:
                    c2, s2 = self.lettres[k]
                    if c2 in ESPACES or s2 != s or self.styles[s2].choix(c2)[0] != nom:
                        break
                    k += 1
                st = self.styles[s]
                resultat.append((l.xs[j - l.debut], l.base, "".join(c for c, _s in self.lettres[j:k]), nom, tampon,
                                 st.taille, st.couleur))
                j = k
        return resultat

    def ecrire(self, page):
        """Écrit le texte dans la page (qui ne contient plus le texte d'origine)."""
        inserees = set()
        for x, base, texte, nom, tampon, taille, couleur in self.morceaux():
            if tampon is not None and nom not in inserees:
                page.insert_font(fontname=nom, fontbuffer=tampon)
                inserees.add(nom)
            page.insert_text(pymupdf.Point(x, base), texte, fontname=nom, fontsize=taille, color=couleur)

    def apercu(self, echelle, zone):
        """Image (PIL, RGBA) du texte seul sur fond transparent, pour la zone (Rect de la page) à cette échelle."""
        from PIL import Image
        if getattr(self, "_brouillon", None) is None or self._brouillons > 150:
            self._brouillon, self._brouillons = pymupdf.open(), 0
        doc = self._brouillon
        self._brouillons += 1
        if len(doc):
            doc.delete_page(0)
        p = doc.new_page(width=self.document.doc[self.page].rect.width, height=self.document.doc[self.page].rect.height)
        # aperçu : tous les mots d'une couleur écrits d'un coup (bien plus rapide que mot par mot à chaque frappe)
        ecrivains = {}
        for x, base, texte, nom, tampon, taille, couleur in self.morceaux():
            cle = tuple(couleur) if couleur else (0, 0, 0)
            if cle not in ecrivains:
                ecrivains[cle] = pymupdf.TextWriter(p.rect, color=cle)
            try:
                ecrivains[cle].append(pymupdf.Point(x, base), texte, font=_police(nom, tampon), fontsize=taille)
            except Exception:  # noqa: BLE001 — lettre impossible dans cette police : aperçu sans elle
                pass
        for cle, ecrivain in ecrivains.items():
            ecrivain.write_text(p, color=cle)
        pix = p.get_pixmap(matrix=pymupdf.Matrix(echelle, echelle), clip=zone, alpha=True)
        return Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)


def _sans_espace_final(ligne):
    ligne = [tuple(l) for l in ligne]
    while ligne and ligne[-1][0] in ESPACES:
        ligne.pop()
    return tuple(ligne)


