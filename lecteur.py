"""Lecteur de relecture : les PDF s'affichent avec les bandes de caviardage en direct, la table de
correspondance est à droite, et l'on corrige à la souris avant d'exporter.

  - clic sur une bande : la retirer ici, ou retirer cette donnée partout ;
  - glisser sur du texte : le masquer partout (même code dans tous les documents) ou seulement ici ;
  - glisser sur une zone sans texte : masquer la zone (logo, signature, tampon, photo…) ;
  - table : interrupteur = masquer / laisser visible partout ; clic sur une ligne = aller à ses occurrences.
"""
import sys
import tkinter as tk
from tkinter import messagebox, ttk

import anonymiser as A
import relecture as R
import theme
from echelle import px
from theme import Bouton, Carte, Interrupteur

MAC = sys.platform == "darwin"


def hexa(rvb):
    return "#%02x%02x%02x" % tuple(rvb)


class Espace(tk.Frame):
    """Fonction « Anonymiser » : pages avec les bandes proposées au centre (à la place du lecteur), table de
    correspondance et Suivi dans une colonne posée dans `colonne` (à gauche de la liste des documents, qui est
    celle du lecteur). La relecture (app.session) peut être vide."""

    def __init__(self, parent, app, colonne=None):
        self.colonne = colonne
        self.app, self.th = app, app.th
        super().__init__(parent, bg=self.th.fond)
        import pymupdf
        self.pymupdf = pymupdf
        self.session = None
        self.affichage = []     # documents ouverts en lecture seule pour l'affichage (l'export rouvre des copies)
        self.doc = 0
        self.zoom = 1.0
        self.voir_dessous = tk.BooleanVar(value=False)
        self.images = {}        # (doc, page, échelle) -> PhotoImage
        self.positions = []     # [(y haut, y bas, x gauche, échelle)] des pages du document affiché
        self.hauteur_totale = 1
        self.depart = None      # début d'un glissement (sélection)
        self.filtre = tk.StringVar()
        self.filtre.trace_add("write", lambda *a: self.remplir_table())
        self.parcours = {}      # étiquette -> rang de la prochaine occurrence à montrer
        self.occupe = False     # analyse de documents en cours
        self.construire()
        if app.session is not None:
            self.attacher(app.session)
        else:
            self.after(50, self.mise_en_page)

    @property
    def vide(self):
        return self.session is None or not self.session.analyses

    def statut(self, texte):
        self.app.afficher_etat(texte)

    # ------------------------------------------------------------ construction

    def construire(self):
        th = self.th
        # La liste des documents est celle du lecteur (à droite de la fenêtre) : celle-ci reste cachée
        self.liste_docs = tk.Frame(self, bg=th.carte)

        # Colonne : table de correspondance, puis Suivi
        droite = self.colonne_droite = tk.Frame(self.colonne or self, bg=th.fond, width=px(340))
        if self.colonne is None:
            droite.pack(side="right", fill="y")
        droite.pack_propagate(False)
        carte_table = Carte(droite, th, marge=6)
        carte_table.pack(fill="both", expand=True)
        tete = tk.Frame(carte_table.interieur, bg=th.carte)
        tete.pack(fill="x")
        tk.Label(tete, text="Table de correspondance", bg=th.carte, fg=th.texte, font=th.f(11, "bold"),
                 anchor="w").pack(fill="x")
        self.resume = tk.Label(tete, text="", bg=th.carte, fg=th.discret, font=th.f(9), anchor="w", justify="left",
                               wraplength=px(290))
        self.resume.pack(fill="x")
        recherche = tk.Entry(tete, textvariable=self.filtre, bg=th.carte_haute, fg=th.texte, relief="flat",
                             insertbackground=th.texte, font=th.f(10), highlightthickness=1,
                             highlightbackground=th.bordure, highlightcolor=th.accent)
        recherche.pack(fill="x", pady=(px(8), px(6)), ipady=px(4))
        self._indication(recherche, "Rechercher un nom, un code…")
        cadre = tk.Frame(carte_table.interieur, bg=th.carte)
        cadre.pack(fill="both", expand=True)
        self.toile_table = tk.Canvas(cadre, bg=th.carte, highlightthickness=0, width=px(300))
        defil = ttk.Scrollbar(cadre, command=self.toile_table.yview)
        self.toile_table.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.toile_table.pack(side="left", fill="both", expand=True)
        self.table = tk.Frame(self.toile_table, bg=th.carte)
        fen = self.toile_table.create_window(0, 0, window=self.table, anchor="nw")
        self.table.bind("<Configure>", lambda e=None: self.toile_table.configure(scrollregion=self.toile_table.bbox("all")))
        self.toile_table.bind("<Configure>", lambda e=None: e is not None and self.toile_table.itemconfigure(fen, width=e.width))
        carte_suivi = Carte(droite, th, marge=2)
        carte_suivi.pack(fill="x", pady=(px(2), 0))
        self.app.construire_suivi(carte_suivi.interieur)

        # Centre : pages
        centre = Carte(self, th, marge=2)
        centre.pack(side="left", fill="both", expand=True)
        outils = tk.Frame(centre.interieur, bg=th.carte)
        outils.pack(fill="x", pady=(0, px(6)))
        self.titre_doc = tk.Label(outils, text="", bg=th.carte, fg=th.texte, font=th.f(11, "bold"), anchor="w")
        self.titre_doc.pack(side="left")
        Bouton(outils, th, "+", lambda: self.zoomer(1.2), "neutre", petit=True).pack(side="right")
        self.lib_zoom = tk.Label(outils, text="100 %", bg=th.carte, fg=th.discret, font=th.f(9), width=6)
        self.lib_zoom.pack(side="right")
        Bouton(outils, th, "−", lambda: self.zoomer(1 / 1.2), "neutre", petit=True).pack(side="right")
        Interrupteur(outils, th, "Voir sous les bandes", self.voir_dessous,
                     commande=self.redessiner_bandes).pack(side="right", padx=(0, px(16)))
        cadre = tk.Frame(centre.interieur, bg=th.carte)
        cadre.pack(fill="both", expand=True)
        self.toile = tk.Canvas(cadre, bg=theme.melange(th.fond, th.texte, 0.06), highlightthickness=0,
                               cursor="crosshair")
        defil = ttk.Scrollbar(cadre, command=self._defiler)
        self.toile.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.toile.pack(side="left", fill="both", expand=True)
        self.toile.bind("<Configure>", lambda e=None: self.after_idle(self.mise_en_page))
        self.toile.bind("<ButtonPress-1>", self.appui)
        self.toile.bind("<B1-Motion>", self.glisse)
        self.toile.bind("<ButtonRelease-1>", self.relache)
        self.toile.bind("<Motion>", self.survol_bord)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.toile.bind(seq, self.molette)
            self.toile_table.bind(seq, lambda e=None: e is not None and self._molette_table(e))
            self.table.bind(seq, lambda e=None: e is not None and self._molette_table(e))
        self.remplir_docs()
        self.remplir_table()
        self.activer_depot([self, self.toile, self.toile_table, self.table, carte_table.interieur,
                            centre.interieur])

    # ------------------------------------------------------------ ajout de documents

    def activer_depot(self, widgets):
        """Glisser des documents n'importe où : ils sont ajoutés et comparés automatiquement."""
        try:
            from tkinterdnd2 import DND_FILES
        except ImportError:
            return
        for w in widgets:
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", lambda e=None: e is not None and self.app.deposer(self.tk.splitlist(e.data)))
                w.dnd_bind("<<DropEnter>>", lambda e=None: self.statut(
                    "Lâchez les documents : ils seront ajoutés et comparés avec ceux déjà ouverts."))
            except Exception:  # noqa: BLE001 — glisser-déposer indisponible : le bouton reste
                pass

    def choisir_fichiers(self):
        if getattr(self.app, "lecteur_pdf", None) is not None:  # un seul endroit pour ouvrir des documents
            return self.app.ajouter_choisis()
        from tkinter import filedialog
        fichiers = filedialog.askopenfilenames(
            parent=self, title="Ajouter des documents",
            filetypes=[("Documents pris en charge", " ".join("*" + e for e in sorted(R.EXTENSIONS))),
                       ("Tous les fichiers", "*.*")])
        if fichiers:
            self.ajouter_fichiers(fichiers)

    def ajouter_fichiers(self, chemins):
        import re
        from pathlib import Path
        if self.app.moteur_ko:
            self.app.ecrire("✗ Documents non traités : l’outil n’est pas complètement installé (voir plus haut).")
            return
        if self.occupe:
            self.statut("Une analyse est déjà en cours : patientez quelques instants.")
            return
        if any(Path(c).suffix.lower() == ".json" for c in chemins):
            self.app.ajouter_remise(chemins)  # fichiers anonymisés + clé : retour aux vrais noms
            return
        ouverts = {a.source.resolve() for a in self.session.analyses} if self.session else set()
        nouveaux, ignores = [], []
        for c in map(Path, chemins):
            if not c.exists():
                self.app.ecrire(f"✗ {c.name or c} : fichier introuvable sur le disque. S’il vient d’un e-mail, "
                                "d’un zip ou du navigateur, enregistrez-le d’abord dans un dossier.")
                continue
            for f in (sorted(x for x in c.rglob("*") if x.suffix.lower() in R.EXTENSIONS) if c.is_dir() else [c]):
                if f.name == A.NOM_CLE:
                    self.app.ecrire(f"✗ {f.name} : c’est la clé de pseudonymes, elle n’est jamais anonymisée.")
                elif f.suffix.lower() not in R.EXTENSIONS:
                    self.app.ecrire(f"✗ {f.name} : format non pris en charge.")
                elif (f.name.startswith("~$") or A.DOSSIER_RESULTATS in f.parts
                      or re.search(r"_(caviarde|anonymise|clair)(_INCOMPLET)?$", f.stem)):
                    ignores.append(f)
                elif f.resolve() not in ouverts and f not in nouveaux:
                    nouveaux.append(f)
        if ignores:
            self.app.ecrire(f"{len(ignores)} fichier(s) ignoré(s) : résultats déjà produits par l’outil ou fichiers "
                            "temporaires. Déposez les originaux — ou, pour remettre les vrais noms, déposez-les "
                            "avec la clé de pseudonymes (.json).", "info")
        if not nouveaux:
            self.statut("Rien de nouveau à ajouter.")
            return
        self.occupe = True
        self.configure(cursor="watch")
        self.statut(f"Analyse de {len(nouveaux)} document(s)…")
        self.app.ecrire(f"{len(nouveaux)} document(s) ajouté(s) : analyse en cours…", "info")
        if self.session is None:
            self.app.travaux.put(("relire", nouveaux, self.app.options()))
        else:
            self.app.travaux.put(("ajouter_relecture", (self.session, nouveaux), self.app.options()))
        self.dessiner()

    def attacher(self, session):
        """Relecture prête (première analyse terminée) : documents affichés, table remplie."""
        self.session = session
        for d in self.affichage:
            d.close()
        self.affichage = [self.pymupdf.open(a.chemin) for a in session.analyses]
        self.doc = min(self.doc, max(0, len(self.affichage) - 1))
        self.occupe = False
        self.configure(cursor="")
        self.images.clear()
        self.remplir_docs()
        self.remplir_table()
        self.mise_en_page()
        self.app.apres_analyse()

    def progression(self, texte):
        if self.occupe:
            self.statut(f"Analyse en cours — {texte}")

    def analyse_echouee(self):
        self.occupe = False
        self.configure(cursor="")
        self.dessiner()
        self.app.apres_analyse()

    def ajout_termine(self, preparation):
        """Résultat de l'analyse en arrière-plan : appliqué ici (les corrections déjà faites sont gardées)."""
        self.occupe = False
        self.configure(cursor="")
        if preparation is None:
            self.statut("L’ajout n’a pas abouti (voir le Suivi).")
            self.dessiner()
            self.app.apres_analyse()
            return
        avant = len(self.session.analyses)
        n, anciennes = self.session.integrer(preparation)
        for a in self.session.analyses[avant:]:
            self.affichage.append(self.pymupdf.open(a.chemin))
        self.remplir_docs()
        self.remplir_table()
        if len(self.session.analyses) > avant:
            self.ouvrir(avant)
        self.dessiner()
        message = f"✓ {len(self.session.analyses) - avant} document(s) ajouté(s) : {n} nouvelle(s) bande(s)"
        if anciennes:
            message += f", dont {anciennes} dans les documents déjà ouverts (noms trouvés dans les nouveaux)"
        self.statut(message + ".")
        self.app.ecrire(message + ".")
        self.app.apres_analyse()

    def _indication(self, champ, texte):
        th = self.th

        def entrer(e=None):
            if champ.get() == texte:
                champ.delete(0, "end")
                champ.configure(fg=th.texte)

        def sortir(e=None):
            if not champ.get():
                champ.insert(0, texte)
                champ.configure(fg=th.discret)
        champ.bind("<FocusIn>", entrer)
        champ.bind("<FocusOut>", sortir)
        sortir()
        self._texte_indication = texte

    # ------------------------------------------------------------ documents

    def remplir_docs(self):
        th = self.th
        for w in self.liste_docs.winfo_children():
            try:
                w.destroy()
            except tk.TclError:
                pass
        if self.vide:
            tk.Label(self.liste_docs, text="Aucun document ouvert", bg=th.carte, fg=th.discret, font=th.f(9)).pack(
                fill="x", pady=px(10))
            return
        for i, analyse in enumerate(self.session.analyses):
            n = sum(1 for b in self.session.bandes if b.doc == i and b.actif)
            actif = i == self.doc
            nom = self.app.noms_export().get(analyse.source.resolve())
            nom = nom + ".pdf" if nom else analyse.source.name
            b = Bouton(self.liste_docs, th, self._court(nom, 22), lambda i=i: self.ouvrir(i),
                       "doux" if actif else "fantome", petit=True, largeur=180)
            b.pack(fill="x", pady=px(2))
            genre = "" if analyse.genre == "PDF" else f"{analyse.genre} · "
            tk.Label(self.liste_docs, text=f"{genre}{len(self.affichage[i])} p. · {n} bande(s)", bg=th.carte,
                     fg=th.discret, font=th.f(8), anchor="w").pack(fill="x", padx=px(14), pady=(0, px(4)))

    @staticmethod
    def _court(texte, n):
        return texte if len(texte) <= n else texte[:n - 1] + "…"

    def ouvrir(self, i, page=None, y=None):
        if i != self.doc:
            self.doc = i
            self.images.clear()
            self.remplir_docs()
            self.mise_en_page()
        self.app.relecture_choisie(i)  # même document en surbrillance dans la liste
        if page is not None:
            self.montrer(page, y)

    # ------------------------------------------------------------ pages

    def mise_en_page(self):
        """Place les pages du document affiché les unes sous les autres, à l'échelle du zoom."""
        c = self.toile
        l = max(200, c.winfo_width())
        if self.vide:
            self.positions = []
            c.configure(scrollregion=(0, 0, l, max(1, c.winfo_height())))
            self.titre_doc.configure(text="Relecture")
            self.dessiner()
            return
        doc = self.affichage[self.doc]
        largeur_max = max(p.rect.width for p in doc) if len(doc) else 595
        echelle = (l - px(40)) / largeur_max * self.zoom
        self.positions, y = [], px(16)
        for p in doc:
            h = p.rect.height * echelle
            x = max(px(20), (l - p.rect.width * echelle) / 2)
            self.positions.append((y, y + h, x, echelle))
            y += h + px(18)
        self.hauteur_totale = y
        c.configure(scrollregion=(0, 0, max(l, largeur_max * echelle + px(40)), y))
        analyse = self.session.analyses[self.doc]
        suffixe = "" if analyse.genre == "PDF" else f"  ·  aperçu ({analyse.genre})"
        self.titre_doc.configure(text=self._court(analyse.source.name, 34) + suffixe)
        self.lib_zoom.configure(text=f"{round(self.zoom * 100)} %")
        self.dessiner()

    def _defiler(self, *args):
        self.toile.yview(*args)
        self.dessiner()

    def molette(self, e):
        pas = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
        self.toile.yview_scroll(pas * 3, "units")
        self.dessiner()

    def _molette_table(self, e):
        pas = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
        self.toile_table.yview_scroll(pas * 2, "units")

    def zoomer(self, facteur):
        self.zoom = min(4.0, max(0.4, self.zoom * facteur))
        haut = self.toile.yview()[0]
        self.images.clear()
        self.mise_en_page()
        self.toile.yview_moveto(haut)
        self.dessiner()

    def pages_visibles(self):
        c = self.toile
        haut = c.canvasy(0)
        bas = haut + c.winfo_height()
        return [i for i, (y0, y1, _, _) in enumerate(self.positions) if y1 >= haut - 400 and y0 <= bas + 400]

    def dessiner(self):
        """Dessine les pages visibles (rendu à la demande) et leurs bandes."""
        c = self.toile
        c.delete("all")
        if self.vide:
            self.dessiner_accueil()
            return
        doc = self.affichage[self.doc]
        visibles = self.pages_visibles()
        for i in visibles:
            y0, y1, x0, echelle = self.positions[i]
            cle = (self.doc, i, round(echelle, 3))
            if cle not in self.images:
                pix = doc[i].get_pixmap(matrix=self.pymupdf.Matrix(echelle, echelle), alpha=False)
                from PIL import Image
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                self.images[cle] = theme.photo(image)
                if len(self.images) > 24:
                    for k in [k for k in self.images if k[1] not in visibles][:8]:
                        self.images.pop(k, None)
            c.create_rectangle(x0 + 3, y0 + 4, x0 + doc[i].rect.width * echelle + 3, y1 + 4,
                               fill=theme.melange(self.th.fond, "#000000", 0.18), outline="")
            c.create_image(x0, y0, image=self.images[cle], anchor="nw")
            c.create_text(x0 + doc[i].rect.width * echelle - 4, y1 + 2, anchor="ne",
                          text=f"page {i + 1}/{len(doc)}", fill=self.th.discret, font=self.th.f(8))
        self.redessiner_bandes(visibles)
        if not self.occupe:
            n = sum(1 for b in self.session.bandes if b.actif)
            self.statut(f"{n} bande(s) dans {len(self.session.analyses)} document(s)"
                        + (" · modifications non exportées" if self.session.modifie else ""))

    def redessiner_bandes(self, visibles=None):
        c = self.toile
        c.delete("bande")
        if self.vide:
            return
        visibles = self.pages_visibles() if visibles is None else visibles
        dessous = self.voir_dessous.get()
        for k, b in enumerate(self.session.bandes):
            if b.doc != self.doc or b.page not in visibles:
                continue
            y0p, _, x0p, e = self.positions[b.page]
            x0, y0, x1, y1 = x0p + b.x0 * e, y0p + b.y0 * e, x0p + b.x1 * e, y0p + b.y1 * e
            couleur = hexa(A.couleur_de(b.etiquette, self.session.anon))
            tags = ("bande", f"b{k}")
            if not b.actif:  # donnée laissée visible : simple contour pointillé
                c.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1, outline=self.th.discret, dash=(3, 3),
                                   width=1, tags=tags)
            elif dessous:
                c.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1, outline=couleur, width=2, tags=tags)
                c.create_text(x1 + 3, y0, anchor="nw", text=A.code_de(b.etiquette), fill=couleur,
                              font=self.th.f(8, "bold"), tags=tags)
            else:
                c.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1, fill=couleur, outline=couleur, tags=tags)
                if (x1 - x0) > 14 and (y1 - y0) > 7:
                    clair = hexa(A.texte_clair(A.couleur_de(b.etiquette, self.session.anon)))
                    c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=A.code_de(b.etiquette), fill=clair,
                                  font=(self.th.police, max(6, min(10, int((y1 - y0) * 0.6))), "bold"), tags=tags)

    def montrer(self, page, y=None, bande=None):
        """Fait défiler jusqu'à la page (et à la hauteur) voulue, et fait clignoter la bande."""
        if page >= len(self.positions):
            return
        y0, _, x0p, e = self.positions[page]
        cible = y0 + (y * e if y is not None else 0) - self.toile.winfo_height() / 3
        self.toile.yview_moveto(max(0, cible) / max(1, self.hauteur_totale))
        self.dessiner()
        if bande is not None:
            x0, yy0, x1, yy1 = x0p + bande.x0 * e, y0 + bande.y0 * e, x0p + bande.x1 * e, y0 + bande.y1 * e
            for i, couleur in enumerate((self.th.accent, self.th.second) * 3):
                self.after(i * 180, lambda c=couleur: self._cadre(x0, yy0, x1, yy1, c))
            self.after(6 * 180, lambda: self.toile.delete("repere"))

    def _cadre(self, x0, y0, x1, y1, couleur):
        self.toile.delete("repere")
        self.toile.create_rectangle(x0 - 5, y0 - 5, x1 + 5, y1 + 5, outline=couleur, width=3, tags="repere")

    # ------------------------------------------------------------ souris

    def point_page(self, x, y):
        """Coordonnées toile -> (page, x, y en points), ou None hors des pages."""
        for i, (y0, y1, x0, e) in enumerate(self.positions):
            if y0 <= y <= y1:
                return i, (x - x0) / e, (y - y0) / e
        return None

    def bande_sous(self, x, y):
        for item in reversed(self.toile.find_overlapping(x, y, x, y)):
            for t in self.toile.gettags(item):
                if t.startswith("b") and t[1:].isdigit():
                    return self.session.bandes[int(t[1:])]
        return None

    BORDS = {"g": "sb_h_double_arrow", "d": "sb_h_double_arrow", "h": "sb_v_double_arrow",
             "b": "sb_v_double_arrow"}

    def bord_sous(self, x, y):
        """Bord d'une bande (PDF) sous la souris : (bande, côté « g », « d », « h » ou « b »), sinon None."""
        if self.vide or self.session.analyses[self.doc].genre != "PDF":
            return None
        marge = px(4)
        for b in reversed(self.session.bandes):
            if b.doc != self.doc or b.page >= len(self.positions):
                continue
            y0p, _, x0p, e = self.positions[b.page]
            x0, y0, x1, y1 = x0p + b.x0 * e, y0p + b.y0 * e, x0p + b.x1 * e, y0p + b.y1 * e
            if y0 - marge <= y <= y1 + marge:
                if abs(x - x0) <= marge:
                    return b, "g"
                if abs(x - x1) <= marge:
                    return b, "d"
            if x0 <= x <= x1:
                if abs(y - y0) <= marge / 1.5:
                    return b, "h"
                if abs(y - y1) <= marge / 1.5:
                    return b, "b"
        return None

    def survol_bord(self, e):
        if self.occupe or getattr(self, "redim", None):
            return
        bord = self.bord_sous(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
        curseur = self.BORDS[bord[1]] if bord else ""
        if self.toile["cursor"] != curseur:
            self.toile.configure(cursor=curseur)

    def appui(self, e):
        self.redim = None
        if not self.vide and not self.occupe:
            x, y = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
            bord = self.bord_sous(x, y)
            if bord:  # bord d'une bande : on l'étire ou la rétrécit
                b = bord[0]
                self.redim = (b, bord[1], (b.x0, b.y0, b.x1, b.y1))
                self.depart = None
                return
        if self.vide:
            self.depart = None
            if not self.occupe:
                self.choisir_fichiers()
            return
        if self.occupe:
            self.depart = None
            self.statut("Analyse des documents ajoutés en cours : les corrections reprennent juste après.")
            return
        x, y = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        self.depart = (x, y)
        self.toile.delete("selection")

    def glisse(self, e):
        if getattr(self, "redim", None):
            b, cote, _ = self.redim
            y0p, _, x0p, ech = self.positions[b.page]
            x = (self.toile.canvasx(e.x) - x0p) / ech
            y = (self.toile.canvasy(e.y) - y0p) / ech
            mini = 3
            if cote == "g":
                b.x0 = min(x, b.x1 - mini)
            elif cote == "d":
                b.x1 = max(x, b.x0 + mini)
            elif cote == "h":
                b.y0 = min(y, b.y1 - mini)
            else:
                b.y1 = max(y, b.y0 + mini)
            self.redessiner_bandes()
            return
        if not self.depart:
            return
        x, y = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        self.toile.delete("selection")
        self.toile.create_rectangle(*self.depart, x, y, outline=self.th.accent, dash=(5, 3), width=2,
                                    fill="", tags="selection")

    def relache(self, e):
        if getattr(self, "redim", None):
            b, _, avant = self.redim
            self.redim = None
            if avant != (b.x0, b.y0, b.x1, b.y1):
                self.session.modifie = True
                self.apres_changement()
                self.statut(f"Bande {A.code_de(b.etiquette)} redimensionnée.")
            return
        if not self.depart:
            return
        x, y = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        x0, y0 = self.depart
        self.depart = None
        if abs(x - x0) < 4 and abs(y - y0) < 4:  # simple clic
            self.toile.delete("selection")
            bande = self.bande_sous(x, y)
            if bande is not None:
                self.menu_bande(bande, e)
            return
        debut, fin = self.point_page(x0, min(y0, y) + 1), self.point_page(x, max(y0, y) - 1)
        if debut is None or fin is None or debut[0] != fin[0]:
            self.toile.delete("selection")
            self.statut("Sélection impossible : restez sur une seule page.")
            return
        page = debut[0]
        rect = (min(debut[1], fin[1]), min(debut[2], fin[2]), max(debut[1], fin[1]), max(debut[2], fin[2]))
        mots = self.session.mots_dans(self.doc, page, *rect)
        self.menu_selection(page, rect, mots, e)

    def menu_bande(self, bande, e):
        th = self.th
        m = tk.Menu(self, tearoff=0, bg=th.carte, fg=th.texte, activebackground=th.accent_doux,
                    activeforeground=th.texte, font=th.f(10))
        nom = bande.valeur or ("zone dessinée" if bande.source == "zone" else "image")
        n = len(self.session.occurrences(bande.etiquette))
        m.add_command(label=f"{A.code_de(bande.etiquette)} — « {self._court(nom, 40)} »", state="disabled")
        m.add_separator()
        office = self.session.analyses[bande.doc].genre != "PDF"
        if bande.actif and office:
            m.add_command(label="Laisser visible dans ce document",
                          command=lambda: self.changer_dans_document(bande, False))
            if n > 1:
                m.add_command(label=f"Laisser visible partout ({n} endroits)",
                              command=lambda: self.changer_donnee(bande.etiquette, False))
        elif not bande.actif and office:
            m.add_command(label="Masquer à nouveau dans ce document",
                          command=lambda: self.changer_dans_document(bande, True))
        elif bande.actif:
            m.add_command(label="Laisser visible ici seulement", command=lambda: self.changer_bande(bande, False))
            if n > 1:
                m.add_command(label=f"Laisser visible partout ({n} endroits)",
                              command=lambda: self.changer_donnee(bande.etiquette, False))
        else:
            m.add_command(label="Masquer à nouveau ici", command=lambda: self.changer_bande(bande, True))
            if n > 1:
                m.add_command(label=f"Masquer à nouveau partout ({n} endroits)",
                              command=lambda: self.changer_donnee(bande.etiquette, True))
        if bande.source == "zone":
            m.add_command(label="Supprimer cette zone", command=lambda: self.supprimer_zone(bande))
        m.tk_popup(e.x_root, e.y_root)

    def menu_selection(self, page, rect, mots, e):
        th = self.th
        m = tk.Menu(self, tearoff=0, bg=th.carte, fg=th.texte, activebackground=th.accent_doux,
                    activeforeground=th.texte, font=th.f(10))
        if mots:
            texte = self.session.texte_des(mots)
            m.add_command(label=f"« {self._court(texte, 50)} »", state="disabled")
            m.add_separator()
            for type_, libelle in R.TYPES_MANUELS:
                m.add_command(label=f"Masquer partout (tous les documents) : {libelle}",
                              command=lambda t=type_: self.masquer_partout(texte, t))
            existantes = [l for l in self.session.table() if l["valeurs"] and l["type"] != "ZONE"]
            if existantes:
                sous = tk.Menu(m, tearoff=0, bg=th.carte, fg=th.texte, activebackground=th.accent_doux,
                               activeforeground=th.texte, font=th.f(10))
                for l in existantes[:60]:
                    sous.add_command(label=f"{l['code']}  —  {self._court(l['valeurs'][0], 40)}",
                                     command=lambda et=l["etiquette"]: self.masquer_partout(texte, None, et))
                m.add_cascade(label="Masquer partout comme une donnée existante (même code)…", menu=sous)
            if self.session.analyses[self.doc].genre == "PDF":
                m.add_separator()
                m.add_command(label="Masquer seulement ici", command=lambda: self.masquer_ici(page, mots))
        if self.session.analyses[self.doc].genre == "PDF":
            m.add_command(label="Masquer cette zone telle quelle (logo, signature, tampon…)",
                          command=lambda: self.masquer_zone(page, rect))
        elif not mots:
            m.add_command(label="Aperçu du texte : les logos et images du document sont traités à l’export",
                          state="disabled")
        m.add_separator()
        m.add_command(label="Annuler", command=lambda: self.toile.delete("selection"))
        m.bind("<Unmap>", lambda ev: self.after(200, lambda: self.toile.delete("selection")))
        m.tk_popup(e.x_root, e.y_root)

    # ------------------------------------------------------------ actions

    def apres_changement(self):
        self.remplir_docs()
        self.remplir_table()
        self.dessiner()

    def changer_bande(self, bande, actif):
        self.session.basculer_bande(bande, actif)
        self.apres_changement()

    def changer_donnee(self, etiquette, actif):
        self.session.basculer(etiquette, actif)
        self.apres_changement()

    def changer_dans_document(self, bande, actif):
        for b in self.session.bandes:
            if b.doc == bande.doc and b.base == bande.base:
                b.actif = actif
        self.session.modifie = True
        self.apres_changement()

    def supprimer_zone(self, bande):
        self.session.supprimer_zone(bande)
        self.apres_changement()

    def masquer_partout(self, texte, type_, comme=None):
        n = self.session.masquer_partout(texte, type_, comme=comme)
        self.apres_changement()
        code = f" sous le code {A.code_de(comme)}" if comme else ""
        self.statut(f"« {self._court(texte, 40)} » masqué{code} à {n} endroit(s), dans tous les documents.")

    def masquer_ici(self, page, mots):
        self.session.masquer_ici(self.doc, page, mots)
        self.apres_changement()

    def masquer_zone(self, page, rect):
        self.session.masquer_zone(self.doc, page, *rect)
        self.apres_changement()

    # ------------------------------------------------------------ table de correspondance

    def remplir_table(self):
        if not hasattr(self, "table"):  # appelé par le texte d'aide de la recherche, avant la construction
            return
        th = self.th
        try:
            if not self.table.winfo_exists():
                return
        except tk.TclError:
            return
        for w in self.table.winfo_children():
            try:
                w.destroy()
            except tk.TclError:  # Windows : élément déjà détruit par un changement de thème (« can't delete Tcl command »)
                pass
        if self.vide:
            self.resume.configure(text="Les données repérées apparaîtront ici, avec leur code\n(même code dans tous "
                                       "les documents).")
            return
        filtre = self.filtre.get().strip().lower()
        if filtre == getattr(self, "_texte_indication", "").lower():
            filtre = ""
        lignes = self.session.table()
        actives = sum(1 for l in lignes if l["actives"])
        self.resume.configure(text=f"{actives} donnée(s) masquée(s) sur {len(lignes)} · "
                                   f"{len(self.session.analyses)} document(s)\nInterrupteur : masquer ou laisser "
                                   "visible partout · Clic : voir où")
        self._images_table = []
        type_courant = None
        for ligne in lignes:
            texte = " / ".join(ligne["valeurs"]) or ("zone dessinée" if ligne["type"] == "ZONE" else "image")
            if filtre and filtre not in texte.lower() and filtre not in ligne["code"].lower():
                continue
            if ligne["type"] != type_courant:
                type_courant = ligne["type"]
                tk.Label(self.table, text=A.NOMS_TYPES.get(type_courant, type_courant.lower()).capitalize(),
                         bg=th.carte, fg=th.discret, font=th.f(8, "bold"), anchor="w").pack(
                    fill="x", pady=(px(10), px(2)))
            self.ligne_table(ligne, texte)

    def ligne_table(self, ligne, texte):
        th = self.th
        visible = ligne["actives"] == 0
        fond = th.carte if not visible else th.info_doux
        cadre = tk.Frame(self.table, bg=fond, cursor="hand2")
        cadre.pack(fill="x", pady=px(1))
        couleur = hexa(A.couleur_de(ligne["etiquette"], self.session.anon))
        pastille = theme.photo(theme.image_pilule(px(38), px(20), couleur if not visible else th.neutre_survol,
                                                  fond, px(6)))
        self._images_table.append(pastille)
        code = tk.Label(cadre, image=pastille, text=ligne["code"], compound="center", bd=0, bg=fond,
                        fg=hexa(A.texte_clair(A.couleur_de(ligne["etiquette"], self.session.anon)))
                        if not visible else th.discret, font=th.f(8, "bold"))
        code.pack(side="left", padx=(px(2), px(8)), pady=px(4))
        etat = tk.BooleanVar(value=ligne["actives"] > 0)
        bouton = tk.Label(cadre, bd=0, bg=fond, cursor="hand2")
        img = theme.photo(theme.image_interrupteur(etat.get(), th, fond))
        self._images_table.append(img)
        bouton.configure(image=img)
        bouton.pack(side="right", padx=(px(6), px(2)))
        textes = tk.Frame(cadre, bg=fond)
        textes.pack(side="left", fill="x", expand=True)
        principal = tk.Label(textes, text=self._court(texte, 34), bg=fond,
                             fg=th.texte if not visible else th.discret, font=th.f(10), anchor="w")
        principal.pack(fill="x")
        docs = len(ligne["docs"])
        mixte = 0 < ligne["actives"] < ligne["n"]
        detail = f"{ligne['n']} endroit(s)" + (f" · {docs} documents" if docs > 1 else "")
        if visible:
            detail += " · laissé visible"
        elif mixte:
            detail += f" · {ligne['n'] - ligne['actives']} laissé(s) visible(s)"
        if ligne["source"] != "auto":
            detail += " · ajouté à la main"
        secondaire = tk.Label(textes, text=detail, bg=fond, fg=th.discret, font=th.f(8), anchor="w")
        secondaire.pack(fill="x")
        bouton.bind("<Button-1>", lambda e=None, l=ligne: e is not None and self.changer_donnee(
            l["etiquette"], not l["actives"]))  # jamais sans un vrai clic
        for w in (cadre, textes, principal, secondaire):
            w.bind("<Button-1>", lambda e=None, l=ligne: e is not None and self.aller_a(l["etiquette"]))
        # la pastille se glisse sur la page pour y poser une bande de ce code (simple clic : voir où)
        from lecteur_pdf import Infobulle
        bulle = Infobulle(code, "Glissez la pastille sur la page pour masquer un mot avec ce code (à côté du "
                                "texte : une zone à étirer par ses bords)", th)
        code.configure(cursor="fleur")
        code.bind("<ButtonPress-1>", lambda e, l=ligne, b=bulle: (b.sortir(), self.pastille_appui(e, l)))
        code.bind("<B1-Motion>", self.pastille_glisse)
        code.bind("<ButtonRelease-1>", self.pastille_relache)
        for w in (cadre, code, textes, principal, secondaire, bouton):
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                w.bind(seq, self._molette_table)

    # ------------------------------------------------------------ pastille glissée de la table vers la page

    def pastille_appui(self, e, ligne):
        self._pastille = {"ligne": ligne, "depart": (e.x_root, e.y_root), "fenetre": None}

    def pastille_glisse(self, e):
        p = getattr(self, "_pastille", None)
        if not p:
            return
        if p["fenetre"] is None:
            if abs(e.x_root - p["depart"][0]) + abs(e.y_root - p["depart"][1]) < px(6):
                return
            th = self.th
            couleur = hexa(A.couleur_de(p["ligne"]["etiquette"], self.session.anon))
            f = tk.Toplevel(self)
            f.overrideredirect(True)
            try:
                f.attributes("-topmost", True)
                f.attributes("-alpha", 0.9)
            except tk.TclError:
                pass
            tk.Label(f, text=p["ligne"]["code"], bg=couleur, padx=px(10), pady=px(2), font=th.f(9, "bold"),
                     fg=hexa(A.texte_clair(A.couleur_de(p["ligne"]["etiquette"], self.session.anon)))).pack()
            p["fenetre"] = f
            self.statut(f"Lâchez {p['ligne']['code']} sur le mot à masquer (ou sur une zone de la page).")
        p["fenetre"].geometry(f"+{e.x_root + px(10)}+{e.y_root + px(6)}")

    def pastille_relache(self, e):
        p, self._pastille = getattr(self, "_pastille", None), None
        if not p:
            return
        if p["fenetre"] is None:  # simple clic : voir où se trouve la donnée
            return self.aller_a(p["ligne"]["etiquette"])
        try:
            p["fenetre"].destroy()
        except tk.TclError:
            pass
        self.deposer_pastille(p["ligne"]["etiquette"], e.x_root, e.y_root)

    def deposer_pastille(self, etiquette, x_root, y_root):
        """Pose une bande du code « etiquette » là où la pastille a été lâchée (coordonnées écran)."""
        if self.vide or self.occupe:
            return []
        t = self.toile
        x, y = x_root - t.winfo_rootx(), y_root - t.winfo_rooty()
        if not (0 <= x < t.winfo_width() and 0 <= y < t.winfo_height()):
            self.statut("Pastille lâchée hors de la page : rien n’a changé.")
            return []
        point = self.point_page(t.canvasx(x), t.canvasy(y))
        if point is None:
            self.statut("Pastille lâchée hors de la page : rien n’a changé.")
            return []
        nouvelles = self.session.ajouter_bande(self.doc, point[0], point[1], point[2], etiquette)
        if not nouvelles:
            self.statut("Lâchez la pastille sur un mot du document.")
            return []
        self.apres_changement()
        b = nouvelles[0]
        quoi = f"« {self._court(b.valeur, 30)} »" if b.valeur else "une zone (étirez-la par ses bords)"
        self.statut(f"{A.code_de(b.etiquette)} posé sur {quoi}.")
        return nouvelles

    def aller_a(self, etiquette):
        """Montre l'occurrence suivante de la donnée (dans tous les documents, l'une après l'autre)."""
        occ = self.session.occurrences(etiquette)
        if not occ:
            return
        rang = self.parcours.get(etiquette, 0) % len(occ)
        self.parcours[etiquette] = rang + 1
        b = occ[rang]
        self.ouvrir(b.doc)
        self.montrer(b.page, b.y0, bande=b)
        self.statut(f"{A.code_de(etiquette)} : endroit {rang + 1} sur {len(occ)} — "
                    f"{self.session.analyses[b.doc].source.name}, page {b.page + 1}")

    # ------------------------------------------------------------ accueil (aucun document)

    def dessiner_accueil(self):
        """Zone de dépôt au centre quand aucun document n'est ouvert."""
        th, c = self.th, self.toile
        l, h = c.winfo_width(), c.winfo_height()
        if l < 50 or h < 50:
            return
        k = px(1000) / 1000
        cx, cy = l / 2, h / 2 - 40 * k
        r = px(max(8, th.rayon))
        x0, y0, x1, y1 = cx - 260 * k, cy - 150 * k, cx + 260 * k, cy + 190 * k
        points = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
                  x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        c.create_polygon(points, smooth=True, fill=th.carte_haute, outline=theme.melange(th.accent, th.carte, 0.45),
                         dash=(8, 5), width=max(1, round(2 * k)))
        if self.occupe:
            c.create_text(cx, cy - 10 * k, text="Analyse en cours…", fill=th.texte, font=th.f(15, "bold"))
            c.create_text(cx, cy + 20 * k, text="L’avancement s’affiche en bas de la fenêtre.", fill=th.discret,
                          font=th.f(10))
            return
        self._page_accueil = theme.photo(theme.image_carte(int(70 * k), int(88 * k), th, th.carte, th.carte_haute,
                                                           ombre=True, rayon=6))
        c.create_image(cx, cy - 72 * k, image=self._page_accueil)
        lignes = [(0, 30, th.bordure), (0, 40, th.bordure), (22, 40, th.accent), (0, 34, th.bordure),
                  (0, 16, th.second), (20, 40, th.bordure), (0, 28, th.rouge)]
        for i, (a, b, couleur) in enumerate(lignes):
            yy = cy - 96 * k + i * 8 * k
            c.create_rectangle(cx + (a - 20) * k, yy, cx + (b - 20) * k, yy + 4 * k, fill=couleur, outline="")
        c.create_text(cx, cy + 20 * k, text="Déposez les documents à anonymiser ici", fill=th.texte,
                      font=th.f(16, "bold"))
        c.create_text(cx, cy + 50 * k, text=f"ou cliquez pour les choisir, ou {'⌘' if MAC else 'Ctrl+'}V",
                      fill=th.discret, font=th.f(10))
        c.create_text(cx, cy + 78 * k, text="PDF · Word · Excel · PowerPoint · images · texte", fill=th.accent,
                      font=th.f(10, "bold"))
        c.create_text(cx, cy + 112 * k, width=440 * k, justify="center", fill=th.discret, font=th.f(9),
                      text="Les documents ouverts sont analysés ensemble et le caviardage est proposé : corrigez en "
                           "direct, puis « Exporter ». Même personne = même code dans tous les documents.")

    # ------------------------------------------------------------ export, fermeture

    def exporter(self):
        if self.vide:
            self.statut("Aucun document à exporter : ajoutez d’abord des documents.")
            return
        if self.occupe:
            self.statut("Attendez la fin de l’analyse avant d’exporter.")
            return
        from pathlib import Path
        from tkinter import filedialog
        r = self.app.reglages
        premier = self.session.analyses[0].source.parent
        precedent = r.get("dossier_export")
        dossier = filedialog.askdirectory(
            parent=self, mustexist=False,
            title="Dossier où enregistrer les documents anonymisés (Annuler = ne pas exporter)",
            initialdir=precedent if precedent and Path(precedent).is_dir() else str(premier))
        if not dossier:
            self.statut("Export annulé.")
            return
        r["dossier_export"] = dossier
        try:
            theme.enregistrer(r)
        except OSError:
            pass
        self.statut("Export en cours…")
        self.session.noms = self.app.noms_export()  # documents renommés dans Liasse : l'export garde leur nom
        self.app.travaux.put(("exporter_relecture", self.session, {"dossier": dossier}))

    def export_termine(self, produits):
        if produits:
            self.statut(f"✓ {len(produits)} document(s) anonymisé(s) dans « {produits[0].parent} ». "
                        "Vous pouvez continuer à corriger puis exporter de nouveau.")

    def tout_fermer(self, confirmer=True):
        """Ferme tous les documents (nouvelle relecture)."""
        if self.vide or self.occupe:
            return
        if confirmer and self.session.modifie and not messagebox.askyesno(
                "Liasse", "Des corrections n’ont pas été exportées. Tout fermer quand même ?", parent=self):
            return
        for d in self.affichage:
            d.close()
        self.affichage = []
        self.session.fermer()
        self.session = self.app.session = None
        self.doc, self.parcours = 0, {}
        self.images.clear()
        self.remplir_docs()
        self.remplir_table()
        self.mise_en_page()
        self.app.apres_tout_fermer()
        self.statut("Prêt : ouvrez ou déposez de nouveaux documents.")


Lecteur = Espace  # ancien nom
