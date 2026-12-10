"""Relecture des PDF avant caviardage : plusieurs documents ouverts ensemble, une seule table de
correspondance (même personne = même code dans tous les documents), corrections en direct.

Ce module ne contient que la logique (testable sans fenêtre) ; l'affichage est dans lecteur.py.
"""
import re
from pathlib import Path

import anonymiser as A

# Documents Office relus avec les PDF : aperçu du texte dans le lecteur, export dans le format d'origine
GENRES = {".docx": "Word", ".doc": "Word", ".xlsx": "Excel", ".xlsm": "Excel", ".xls": "Excel",
          ".pptx": "PowerPoint", ".pptm": "PowerPoint", ".ppt": "PowerPoint",
          ".txt": "Texte", ".md": "Texte", ".csv": "Texte"}
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
EXTENSIONS = {".pdf"} | set(GENRES) | IMAGES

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


def _texte_xml(element):
    """Texte d'un élément Office (paragraphe, cellule…), toutes les balises <t> réunies."""
    return "".join(t.text or "" for t in element.iter() if isinstance(t.tag, str) and t.tag.endswith("}t"))


def valeur_cellule(v):
    """Valeur Excel lisible : date « 03/12/2026 », nombre sans « .0 » ni décimales parasites."""
    import datetime
    if isinstance(v, datetime.datetime):
        return v.strftime("%d/%m/%Y") + ("" if (v.hour, v.minute) == (0, 0) else v.strftime(" %H:%M"))
    if isinstance(v, datetime.date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:.6f}".rstrip("0").rstrip(".")
    return str(v)


def blocs_office(chemin):
    """Texte d'un document Office, dans l'ordre, pour l'aperçu : [(titre ou None, [lignes])]."""
    chemin = Path(chemin)
    ext = chemin.suffix.lower()
    if ext in (".doc", ".xls", ".ppt"):
        chemin = A.convertir_ancien_format(chemin)  # via Word / Excel / PowerPoint installé
        ext = chemin.suffix.lower()
    blocs = []
    if ext in (".txt", ".md", ".csv"):
        texte = chemin.read_text(encoding="utf-8", errors="replace")
        if ext == ".csv":
            texte = texte.replace(";", "  |  ")
        blocs.append((None, texte.splitlines()))
    elif ext == ".docx":
        import docx
        d = docx.Document(str(chemin))
        for section in d.sections[:1]:
            haut = [p.text for p in section.header.paragraphs if p.text.strip()]
            if haut:
                blocs.append(("En-tête", haut))
        lignes = []
        for el in d.element.body.iterchildren():
            nom = el.tag.rsplit("}", 1)[-1]
            if nom == "p":
                lignes.append(_texte_xml(el))
            elif nom == "tbl":
                for ligne in el.iter(el.tag.rsplit("}", 1)[0] + "}tr"):
                    cellules = [_texte_xml(c) for c in ligne if c.tag.endswith("}tc")]
                    lignes.append("  |  ".join(x for x in cellules if x.strip()))
        blocs.append((None, lignes))
        for section in d.sections[:1]:
            bas = [p.text for p in section.footer.paragraphs if p.text.strip()]
            if bas:
                blocs.append(("Pied de page", bas))
    elif ext in (".xlsx", ".xlsm"):
        import openpyxl
        classeur = openpyxl.load_workbook(str(chemin), read_only=True, data_only=True)
        for feuille in classeur.worksheets:
            lignes = []
            for i, valeurs in enumerate(feuille.iter_rows(values_only=True)):
                if i >= 3000:
                    lignes.append("… (suite de l’onglet non affichée dans l’aperçu, mais traitée à l’export)")
                    break
                cellules = [valeur_cellule(v) for v in valeurs if v is not None and str(v).strip()]
                if cellules:
                    lignes.append("  |  ".join(cellules))
            blocs.append((f"Onglet « {feuille.title} »", lignes))
        classeur.close()
    elif ext in (".pptx", ".pptm"):
        from pptx import Presentation
        presentation = Presentation(str(chemin))
        for n, diapo in enumerate(presentation.slides, 1):
            lignes = []
            for forme in diapo.shapes:
                if forme.has_text_frame:
                    lignes += [p.text for p in forme.text_frame.paragraphs if p.text.strip()]
                if getattr(forme, "has_table", False) and forme.has_table:
                    for ligne in forme.table.rows:
                        lignes.append("  |  ".join(c.text for c in ligne.cells if c.text.strip()))
            if diapo.has_notes_slide and diapo.notes_slide.notes_text_frame.text.strip():
                lignes += ["Notes : " + diapo.notes_slide.notes_text_frame.text]
            blocs.append((f"Diapositive {n}", lignes))
    return blocs


def apercu_office(chemin, dossier):
    """PDF d'aperçu du texte d'un document Office (pour l'afficher et le corriger dans le lecteur)."""
    import pymupdf
    chemin = Path(chemin)
    sortie = Path(dossier) / (chemin.name + ".apercu.pdf")
    doc = pymupdf.open()
    marge, largeur, hauteur = 50, 595, 842
    page, y = None, 0

    def nouvelle_page():
        nonlocal page, y
        page = doc.new_page(width=largeur, height=hauteur)
        page.insert_text((marge, 30), f"Aperçu du texte ({GENRES.get(chemin.suffix.lower(), 'Office')}) — la mise en "
                                      "forme d’origine est conservée à l’export", fontsize=7, color=(0.5, 0.5, 0.5))
        y = 60

    def ecrire(texte, taille=10, gras=False):
        nonlocal y
        import re
        police = "hebo" if gras else "helv"
        lignes = []
        # Retours à la ligne dans une cellule ou une zone de texte (Entrée, Maj+Entrée…) : vraies lignes
        for morceau in re.split(r"[\r\n\v\x0b\x0c\u2028\u2029]+", texte):
            mots, ligne = morceau.replace("\t", " ").split(" "), ""
            for mot in mots:
                essai = (ligne + " " + mot).strip()
                if pymupdf.get_text_length(essai, fontname=police, fontsize=taille) > largeur - 2 * marge and ligne:
                    lignes.append(ligne)
                    ligne = mot
                else:
                    ligne = essai
            lignes.append(ligne)
        for l in lignes:
            if page is None or y > hauteur - 50:
                nouvelle_page()
            page.insert_text((marge, y), l, fontsize=taille, fontname=police)
            y += taille * 1.45
        y += 3

    for titre, lignes in blocs_office(chemin):
        if titre:
            if page is not None:
                y += 8
            ecrire(titre, 11, gras=True)
        for l in lignes:
            if l.strip():
                ecrire(l)
    if page is None:
        nouvelle_page()
        page.insert_text((marge, y), "(document sans texte)", fontsize=10)
    doc.save(sortie)
    doc.close()
    return sortie


def apercu_image(chemin, dossier):
    """PDF d'aperçu d'une image (une page par image, plusieurs pour un TIFF multipage), lu par OCR."""
    import io
    import pymupdf
    from PIL import Image, ImageSequence
    chemin = Path(chemin)
    sortie = Path(dossier) / (chemin.name + ".apercu.pdf")
    doc = pymupdf.open()
    with Image.open(chemin) as img:
        for cadre in ImageSequence.Iterator(img):
            image = cadre.convert("RGB")
            largeur = 595
            hauteur = largeur * image.height / max(1, image.width)
            tampon = io.BytesIO()
            image.save(tampon, "PNG")
            page = doc.new_page(width=largeur, height=hauteur)
            page.insert_image(page.rect, stream=tampon.getvalue())
    doc.save(sortie)
    doc.close()
    return sortie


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
        import tempfile
        self.dossier_apercus = Path(tempfile.mkdtemp(prefix="anonymiseur_apercus_"))
        self.desactivees = set()   # données laissées visibles partout (gardé pour les documents ajoutés)
        self.manuels = []          # textes masqués « partout » à la main (rejoués sur les documents ajoutés)

    # ------------------------------------------------------------ analyse

    def analyser(self, progression=None):
        """Première ouverture : lecture et comparaison de tous les documents donnés à la création."""
        chemins, self.chemins = self.chemins, []
        self.integrer(self.preparer_ajout(chemins, progression))

    def _charger_cle(self, premier):
        """Clé du dossier du premier document : mêmes étiquettes que lors des traitements précédents."""
        anon = self.anon
        anon.alertes, anon.page, anon.stats, anon.utilisees = {}, None, {}, set()
        donnees = A.lire_cle(A.chemin_cle(premier, Path(premier).parent / A.DOSSIER_RESULTATS))
        anon.charger_table(donnees["table"], donnees.get("alias"), donnees.get("onglets"))
        anon.originaux = {k: v["valeur"] for k, v in donnees["etiquettes"].items()}
        self.cle_chargee = True

    def preparer_ajout(self, chemins, progression=None):
        """Lecture de nouveaux documents (en arrière-plan) puis repérage dans TOUS les documents, anciens
        compris : un nom vu dans un nouveau document est aussi masqué dans ceux déjà ouverts.
        Ne modifie pas la session : le résultat est appliqué ensuite par integrer() (dans la fenêtre)."""
        anon = self.anon
        deja_ouverts = {a.source.resolve() for a in self.analyses} | {c.resolve() for c in self.chemins}
        chemins = [Path(c) for c in dict.fromkeys(chemins) if Path(c).resolve() not in deja_ouverts]
        if chemins and not self.analyses and not getattr(self, "cle_chargee", False):
            self._charger_cle(chemins[0])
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
            genre = GENRES.get(chemin.suffix.lower()) or ("Image" if chemin.suffix.lower() in IMAGES else None)
            try:
                if genre == "Image":  # photo, scan : lu par OCR comme une page scannée
                    analyse = A.analyser_pdf(apercu_image(chemin, self.dossier_apercus), anon, progression=suivi)
                elif genre:  # Word, Excel, PowerPoint, texte : aperçu du texte, lu comme un PDF
                    analyse = A.analyser_pdf(apercu_office(chemin, self.dossier_apercus), anon, progression=suivi)
                else:
                    analyse = A.analyser_pdf(chemin, anon, progression=suivi)
            except Exception as e:  # noqa: BLE001 — PDF abîmé : lecture de secours, page par page en images
                try:
                    if genre:
                        raise
                    analyse = A.analyser_pdf(chemin, anon, secours=True)
                except Exception:  # noqa: BLE001
                    self.journal(f"✗ {chemin.name} : illisible ({str(e)[:80]})")
                    continue
            analyse.source, analyse.genre = chemin, genre or "PDF"
            nouvelles.append(analyse)
            lisibles.append(chemin)
        # 2e passage, une fois TOUS les documents lus : un nom vu dans le 3e document est masqué dans le 1er
        bandes = {}
        for i, analyse in enumerate(self.analyses + nouvelles):
            if progression:
                progression(f"100 % — comparaison et repérage dans {analyse.source.name}")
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

    def masquer_partout(self, texte, type_, docs=None, noter=True, comme=None):
        """Masque le texte dans TOUS les documents (même code partout). Renvoie le nombre d'endroits.
        comme : étiquette d'une donnée déjà dans la table, à laquelle rattacher ce texte (même code)."""
        cible = _jetons(texte)
        if not cible:
            return 0
        if comme:
            etiquette = self.anon.etiquette_comme(comme, texte)
            type_ = A.base_etiquette(etiquette).strip("[]").rsplit("_", 1)[0]
        else:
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

    def ajouter_bande(self, doc, page, x, y, base):
        """Pastille de la table (ex. P1) glissée sur la page au point (x, y) : bande de ce code sur le mot visé,
        ou, à côté du texte, petite zone à étirer (PDF seulement). Renvoie les bandes créées."""
        mots = [m for m in self.analyses[doc].mots.get(page, [])
                if m[0] - 1 <= x <= m[2] + 1 and m[1] - 1 <= y <= m[3] + 1]
        if mots:
            texte = self.texte_des(mots)
            etiquette = self.anon.etiquette_comme(base, texte) if texte else A.base_etiquette(base)
            nouvelles = self._bandes_pour(doc, page, mots, etiquette, texte, "manuel")
        elif self.analyses[doc].genre == "PDF":
            nouvelles = [Bande(doc, page, x - 45, y - 7, x + 45, y + 7, A.base_etiquette(base), "", "manuel")]
            self.bandes += nouvelles
        else:
            return []
        self.modifie = True
        return nouvelles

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

    def exporter(self, anonymiser_nom=True, journal=None, dossier_sortie=None):
        """Écrit un PDF caviardé par document (dans dossier_sortie, ou « Anonymisés » à côté de l'original) et
        complète la clé. Renvoie la liste des fichiers produits."""
        journal = journal or self.journal
        self.dossier_sortie = Path(dossier_sortie) if dossier_sortie else None
        anon = self.anon
        produits = []
        lignes_table = self.table()
        originaux = {Path(a.source).resolve() for a in self.analyses}
        for doc, analyse in enumerate(self.analyses):
            analyse.nom_export = (getattr(self, "noms", None) or {}).get(Path(analyse.source).resolve())
            anon.stats, anon.utilisees = {}, set()
            if analyse.genre == "Image":
                produits.append(self._exporter_image(doc, analyse, anonymiser_nom, journal))
                continue
            if analyse.genre != "PDF":
                produits.append(self._exporter_office(doc, analyse, lignes_table, anonymiser_nom, journal))
                continue
            bandes = {}
            for b in self.bandes:
                if b.doc == doc and b.actif:
                    bandes.setdefault(b.page, []).append((b.x0, b.y0, b.x1, b.y1, b.etiquette, b.valeur))
            dossier = self._dossier(analyse.chemin)
            dossier.mkdir(parents=True, exist_ok=True)
            nom = analyse.nom_export  # renommé dans Liasse : le fichier anonymisé porte exactement ce nom
            sortie = dossier / (f"{nom}.pdf" if nom else f"{analyse.chemin.stem}_caviarde.pdf")
            if nom and sortie.resolve() in originaux:  # export dans le dossier des originaux : rien n'est écrasé
                sortie = dossier / f"{nom}_caviarde.pdf"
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
                produit = A.renommer_produit(Path(sortie.stem + ".pdf") if nom else analyse.chemin, produit, anon)
            positions = [[p, round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2), v]
                         for p, liste in sorted(bandes.items()) for x0, y0, x1, y1, _e, v in liste if v]
            A.ecrire_cle(A.chemin_cle(analyse.chemin, dossier), anon,
                         {produit.name: {"pages": len(analyse.src), "bandes": positions,
                                         "empreinte": A.empreinte(produit)}})
            journal(f"✓ {analyse.chemin.name} → {produit.name} ({n} éléments masqués)")
            produits.append(produit)
        self.exporte, self.modifie = True, False
        return produits

    def _exporter_office(self, doc, analyse, lignes_table, anonymiser_nom, journal):
        """Word / Excel / PowerPoint : traitement habituel (mise en forme conservée, étiquettes [P1]…), avec les
        corrections de la relecture : textes ajoutés à la main masqués partout, données laissées visibles exclues."""
        anon = self.anon
        forces = list(dict.fromkeys(self.manuels + [(b.valeur, b.type) for b in self.bandes
                                                    if b.doc == doc and b.actif and b.source == "manuel"]))
        exclus, partielles = set(), []
        for ligne in lignes_table:
            ici = [b for b in self.bandes if b.base == ligne["etiquette"] and b.doc == doc]
            if ligne["etiquette"] in self.desactivees or (ici and not any(b.actif for b in ici)):
                exclus |= {A.valeur_normale(v) for v in ligne["valeurs"]}
            elif ici and not all(b.actif for b in ici):
                partielles.append(ligne["code"])
        anon.forces, anon.exclus = forces, exclus
        nom = getattr(analyse, "nom_export", None)
        try:
            produit, n, _ = A.traiter_fichier(analyse.source, anon, dossier_sortie=self._dossier(analyse.source),
                                              cle=False, anonymiser_nom=anonymiser_nom and not nom)
        finally:
            anon.forces, anon.exclus = [], set()
        if nom:  # renommé dans Liasse : le document anonymisé porte ce nom (avec son extension)
            cible = produit.with_name(nom + produit.suffix)
            if cible.resolve() == Path(analyse.source).resolve():
                cible = produit.with_name(f"{nom}_anonymise{produit.suffix}")
            produit.replace(cible)
            produit = A.renommer_produit(cible, cible, anon) if anonymiser_nom else cible
        A.ecrire_cle(A.chemin_cle(analyse.source, produit.parent), anon)
        journal(f"✓ {analyse.source.name} → {produit.name} ({n} éléments masqués)")
        if partielles:
            journal(f"  ⚠ {analyse.source.name} : {', '.join(partielles)} laissé(s) visible(s) à un seul endroit — "
                    "impossible dans un document Office, la donnée reste masquée partout dans ce document.")
        return produit

    def _exporter_image(self, doc, analyse, anonymiser_nom, journal):
        """Image (photo, scan) : les bandes actives sont posées sur l'image d'origine (EXIF non recopié)."""
        from PIL import Image, ImageSequence
        anon = self.anon
        source = analyse.source
        dossier = self._dossier(source)
        dossier.mkdir(parents=True, exist_ok=True)
        nom = getattr(analyse, "nom_export", None)
        sortie = dossier / (f"{nom}{source.suffix}" if nom else f"{source.stem}_caviarde{source.suffix}")
        if sortie.resolve() == Path(source).resolve():
            sortie = dossier / f"{nom}_caviarde{source.suffix}"
        pages, n, positions = [], 0, []
        with Image.open(source) as img:
            for i, cadre in enumerate(ImageSequence.Iterator(img)):
                image = cadre.convert("RGB")
                largeur_page = analyse.src[i].rect.width if i < len(analyse.src) else 595
                k = image.width / largeur_page  # points de l'aperçu -> pixels de l'image
                rects = [(b.x0 * k, b.y0 * k, b.x1 * k, b.y1 * k, b.etiquette) for b in self.bandes
                         if b.doc == doc and b.page == i and b.actif]
                positions += [[i, round(b.x0 * k, 1), round(b.y0 * k, 1), round(b.x1 * k, 1), round(b.y1 * k, 1),
                               b.valeur] for b in self.bandes if b.doc == doc and b.page == i and b.actif and b.valeur]
                for b in {(b.etiquette, b.valeur) for b in self.bandes if b.doc == doc and b.page == i and b.actif}:
                    anon.compter(A.base_etiquette(b[0]).strip("[]").rsplit("_", 1)[0])
                    n += 1
                pages.append(A.noircir_image(image, rects, anon=anon))
        if len(pages) > 1:
            pages[0].save(sortie, save_all=True, append_images=pages[1:])
        else:
            pages[0].save(sortie)
        produit = A.renommer_produit(Path(sortie.stem + source.suffix) if nom else source, sortie, anon) \
            if anonymiser_nom else sortie
        A.ecrire_cle(A.chemin_cle(source, dossier), anon, {produit.name: {"pages": len(pages), "bandes": positions,
                                                                          "empreinte": A.empreinte(produit)}})
        journal(f"✓ {source.name} → {produit.name} ({n} éléments masqués)")
        return produit

    def _dossier(self, original):
        """Dossier d'export choisi, sinon « Anonymisés » à côté de l'original."""
        return getattr(self, "dossier_sortie", None) or Path(original).parent / A.DOSSIER_RESULTATS

    def fermer(self):
        for a in self.analyses:
            a.fermer()
        import shutil
        shutil.rmtree(self.dossier_apercus, ignore_errors=True)
