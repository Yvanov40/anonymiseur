"""Relecture des PDF avant caviardage : plusieurs documents ouverts ensemble, une seule table de
correspondance (même personne = même code dans tous les documents), corrections en direct.

Ce module ne contient que la logique (testable sans fenêtre) ; l'affichage est dans lecteur.py.
"""
import re
from pathlib import Path

import anonymiser as A

TYPES_MANUELS = [("PERSONNE", "Personne"), ("ORGANISATION", "Société / organisation"), ("ADRESSE", "Adresse"),
                 ("REFERENCE", "Référence / numéro"), ("AUTRE", "Autre donnée")]


class Bande:
    __slots__ = ("doc", "page", "x0", "y0", "x1", "y1", "etiquette", "valeur", "actif", "source")

    def __init__(self, doc, page, x0, y0, x1, y1, etiquette, valeur, source="auto"):
        self.doc, self.page = doc, page
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.etiquette, self.valeur = etiquette, valeur
        self.actif, self.source = True, source

    @property
    def base(self):
        return A.base_etiquette(self.etiquette)

    @property
    def type(self):
        return self.base.strip("[]").rsplit("_", 1)[0]


def _norme(texte):
    return A.sans_accents(texte).lower()


def _jetons(texte):
    return re.findall(r"\w+", _norme(texte))


class Session:
    """Un lot de PDF relus ensemble, avec le moteur d'anonymisation (et sa table) partagé."""

    def __init__(self, anon, chemins, journal=print):
        self.anon = anon
        self.chemins = [Path(c) for c in chemins]
        self.journal = journal
        self.analyses = []
        self.bandes = []
        self.modifie = False
        self.exporte = False
        self.desactivees = set()   # données laissées visibles partout (gardé pour les documents ajoutés)
        self.manuels = []          # textes masqués « partout » à la main (rejoués sur les documents ajoutés)

    # ------------------------------------------------------------ analyse

    def analyser(self, progression=None):
        """Première ouverture : clé du dossier chargée, puis lecture et comparaison de tous les documents."""
        anon = self.anon
        anon.alertes, anon.page, anon.stats, anon.utilisees = {}, None, {}, set()
        # Clé du dossier du premier document : mêmes étiquettes que lors des traitements précédents
        cle = A.chemin_cle(self.chemins[0], self.chemins[0].parent / A.DOSSIER_RESULTATS)
        donnees = A.lire_cle(cle)
        anon.charger_table(donnees["table"], donnees.get("alias"), donnees.get("onglets"))
        anon.originaux = {k: v["valeur"] for k, v in donnees["etiquettes"].items()}
        chemins, self.chemins = self.chemins, []
        self.integrer(self.preparer_ajout(chemins, progression))

    def preparer_ajout(self, chemins, progression=None):
        """Lecture de nouveaux documents (en arrière-plan) puis repérage dans TOUS les documents, anciens
        compris : un nom vu dans un nouveau document est aussi masqué dans ceux déjà ouverts.
        Ne modifie pas la session : le résultat est appliqué ensuite par integrer() (dans la fenêtre)."""
        anon = self.anon
        deja_ouverts = {c.resolve() for c in self.chemins}
        chemins = [Path(c) for c in dict.fromkeys(chemins) if Path(c).resolve() not in deja_ouverts]
        # nombre total de pages, pour afficher l'avancement (l'OCR des scans peut prendre plusieurs minutes)
        pages = []
        for chemin in chemins:
            try:
                import pymupdf
                with pymupdf.open(chemin) as d:
                    pages.append(len(d))
            except Exception:  # noqa: BLE001
                pages.append(1)
        total = max(1, sum(pages))
        nouvelles, lisibles = [], []
        for i, chemin in enumerate(chemins):
            deja = sum(pages[:i])

            def suivi(page, n, ocr, i=i, chemin=chemin, deja=deja):
                if progression:
                    pourcent = (deja + page) * 100 // total
                    progression(f"{pourcent} % — document {i + 1}/{len(chemins)} ({chemin.name}), "
                                f"page {page + 1}/{n}" + (" : lecture du scan (OCR)" if ocr else ""))
            try:
                analyse = A.analyser_pdf(chemin, anon, progression=suivi)
            except Exception:  # noqa: BLE001 — PDF abîmé : lecture de secours, page par page en images
                try:
                    analyse = A.analyser_pdf(chemin, anon, secours=True)
                except Exception as e:  # noqa: BLE001
                    self.journal(f"✗ {chemin.name} : illisible ({str(e)[:80]})")
                    continue
            nouvelles.append(analyse)
            lisibles.append(chemin)
        # 2e passage, une fois TOUS les documents lus : un nom vu dans le 3e document est masqué dans le 1er
        bandes = {}
        for i, analyse in enumerate(self.analyses + nouvelles):
            if progression:
                progression(f"100 % — comparaison et repérage dans {analyse.chemin.name}")
            bandes[i] = A.bandes_pdf(analyse, anon)
        return {"chemins": lisibles, "analyses": nouvelles, "bandes": bandes}

    def integrer(self, preparation):
        """Applique un ajout préparé. Les corrections faites à la main sont gardées : données laissées
        visibles, bandes retirées, zones dessinées ; les textes masqués « partout » le sont aussi dans les
        nouveaux documents. Renvoie (nouvelles bandes, dont dans les documents déjà ouverts)."""
        debut = len(self.analyses)
        self.analyses += preparation["analyses"]
        self.chemins += preparation["chemins"]
        connues = {(b.doc, b.page, round(b.x0), round(b.y0), round(b.x1), round(b.y1)) for b in self.bandes}
        ajoutees = anciennes = 0
        for doc, pages in preparation["bandes"].items():
            for page, liste in pages.items():
                for x0, y0, x1, y1, etiquette, valeur in liste:
                    if (doc, page, round(x0), round(y0), round(x1), round(y1)) in connues:
                        continue
                    bande = Bande(doc, page, x0, y0, x1, y1, etiquette, valeur)
                    bande.actif = bande.base not in self.desactivees
                    self.bandes.append(bande)
                    ajoutees += 1
                    anciennes += doc < debut
        for texte, type_ in self.manuels:  # corrections « partout » appliquées aux nouveaux documents
            ajoutees += self.masquer_partout(texte, type_, docs=range(debut, len(self.analyses)), noter=False)
        if debut and preparation["analyses"]:
            self.modifie = True
        return ajoutees, anciennes

    # ------------------------------------------------------------ table de correspondance

    def table(self):
        """Une ligne par donnée (même code) : étiquette, code, type, écritures, occurrences, documents, état."""
        lignes = {}
        for b in self.bandes:
            ligne = lignes.setdefault(b.base, {"etiquette": b.base, "code": A.code_de(b.base), "type": b.type,
                                               "valeurs": [], "n": 0, "docs": set(), "actives": 0,
                                               "source": b.source})
            if b.valeur and b.valeur not in ligne["valeurs"]:
                ligne["valeurs"].append(b.valeur)
            ligne["n"] += 1
            ligne["docs"].add(b.doc)
            ligne["actives"] += b.actif
        ordre = list(A.CODES)

        def cle(ligne):
            numero = re.search(r"_(\d+)\]", ligne["etiquette"])
            return (ordre.index(ligne["type"]) if ligne["type"] in ordre else 99, int(numero.group(1)) if numero else 0)
        return sorted(lignes.values(), key=cle)

    def basculer(self, etiquette, actif):
        """Masquer / laisser visible une donnée partout (tous les documents)."""
        base = A.base_etiquette(etiquette)
        for b in self.bandes:
            if b.base == base:
                b.actif = actif
        (self.desactivees.discard if actif else self.desactivees.add)(base)
        self.modifie = True

    def basculer_bande(self, bande, actif):
        bande.actif = actif
        self.modifie = True

    def occurrences(self, etiquette):
        base = A.base_etiquette(etiquette)
        return sorted((b for b in self.bandes if b.base == base), key=lambda b: (b.doc, b.page, b.y0, b.x0))

    # ------------------------------------------------------------ ajouts à la main

    def mots_dans(self, doc, page, x0, y0, x1, y1):
        """Mots dont le centre est dans le rectangle (coordonnées de la page)."""
        mots = self.analyses[doc].mots.get(page, [])
        return [m for m in mots if x0 <= (m[0] + m[2]) / 2 <= x1 and y0 <= (m[1] + m[3]) / 2 <= y1]

    @staticmethod
    def texte_des(mots):
        return A.assembler(mots)[0].replace("\n", " ").strip(" ,;:.()")

    def _couvert(self, doc, page, mot):
        cx, cy = (mot[0] + mot[2]) / 2, (mot[1] + mot[3]) / 2
        return any(b.actif and b.doc == doc and b.page == page and b.x0 <= cx <= b.x1 and b.y0 <= cy <= b.y1
                   for b in self.bandes)

    def _bandes_pour(self, doc, page, mots, etiquette, valeur, source):
        par_ligne = {}
        for x0, y0, x1, y1, _, ligne in mots:
            r = par_ligne.get(ligne)
            par_ligne[ligne] = (x0, y0, x1, y1) if r is None else (min(r[0], x0), min(r[1], y0),
                                                                   max(r[2], x1), max(r[3], y1))
        nouvelles = [Bande(doc, page, *r, etiquette, valeur, source) for r in par_ligne.values()]
        self.bandes += nouvelles
        return nouvelles

    def masquer_partout(self, texte, type_, docs=None, noter=True):
        """Masque le texte dans TOUS les documents (même code partout). Renvoie le nombre d'endroits."""
        cible = _jetons(texte)
        if not cible:
            return 0
        etiquette = self.anon._etiquette(type_, texte)
        self.desactivees.discard(A.base_etiquette(etiquette))
        if noter:
            self.manuels.append((texte, type_))
        n = 0
        for doc, analyse in enumerate(self.analyses):
            if docs is not None and doc not in docs:
                continue
            for page, mots in analyse.mots.items():
                jetons = [(j, i) for i, m in enumerate(mots) for j in _jetons(m[4])]
                k = 0
                while k <= len(jetons) - len(cible):
                    if [j for j, _ in jetons[k:k + len(cible)]] == cible:
                        indices = sorted({i for _, i in jetons[k:k + len(cible)]})
                        trouves = [mots[i] for i in indices]
                        if not all(self._couvert(doc, page, m) for m in trouves):
                            self._bandes_pour(doc, page, trouves, etiquette, texte, "manuel")
                            n += 1
                        k += len(cible)
                    else:
                        k += 1
        self.modifie = True
        return n

    def masquer_ici(self, doc, page, mots, type_="AUTRE"):
        texte = self.texte_des(mots)
        etiquette = self.anon._etiquette(type_, texte)
        self._bandes_pour(doc, page, mots, etiquette, texte, "manuel")
        self.modifie = True
        return etiquette

    def masquer_zone(self, doc, page, x0, y0, x1, y1):
        """Zone dessinée à la main (logo, signature, tampon, photo…)."""
        numeros = [int(re.search(r"\d+", b.base).group()) for b in self.bandes if b.type == "ZONE"]
        etiquette = f"[ZONE_{max(numeros, default=0) + 1}]"
        bande = Bande(doc, page, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), etiquette, "", "zone")
        self.bandes.append(bande)
        self.modifie = True
        return bande

    def supprimer_zone(self, bande):
        if bande in self.bandes:
            self.bandes.remove(bande)
            self.modifie = True

    # ------------------------------------------------------------ export

    def exporter(self, anonymiser_nom=True, journal=None):
        """Écrit un PDF caviardé par document (dans « Anonymisés » à côté de l'original) et complète la clé.
        Renvoie la liste des fichiers produits."""
        journal = journal or self.journal
        anon = self.anon
        produits = []
        for doc, analyse in enumerate(self.analyses):
            anon.stats, anon.utilisees = {}, set()
            bandes = {}
            for b in self.bandes:
                if b.doc == doc and b.actif:
                    bandes.setdefault(b.page, []).append((b.x0, b.y0, b.x1, b.y1, b.etiquette, b.valeur))
            dossier = analyse.chemin.parent / A.DOSSIER_RESULTATS
            dossier.mkdir(parents=True, exist_ok=True)
            sortie = dossier / f"{analyse.chemin.stem}_caviarde.pdf"
            # Copie fraîche du document : l'original ouvert pour la relecture n'est jamais modifié
            pymupdf, src = A.ouvrir_pdf(analyse.chemin, reparer=analyse.secours)
            copie = A.AnalysePDF(analyse.chemin, pymupdf, src, analyse.secours)
            copie.scans, copie.mots = analyse.scans, analyse.mots
            copie.non_lues, copie.par_couche = analyse.non_lues, analyse.par_couche
            try:
                anon.fichier_produit = None
                n = A.ecrire_pdf_caviarde(copie, bandes, anon, sortie)
            finally:
                copie.fermer()
            produit = anon.fichier_produit or sortie
            if anonymiser_nom:
                produit = A.renommer_produit(analyse.chemin, produit, anon)
            A.ecrire_cle(A.chemin_cle(analyse.chemin, dossier), anon)
            journal(f"✓ {analyse.chemin.name} → {produit.name} ({n} éléments masqués)")
            produits.append(produit)
        self.exporte, self.modifie = True, False
        return produits

    def fermer(self):
        for a in self.analyses:
            a.fermer()
