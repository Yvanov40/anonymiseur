"""Onglet « Lecteur PDF » : plusieurs PDF ouverts (arborescence repliable), lire, chercher, commenter, surligner,
organiser les pages (glisser, pivoter, supprimer, insérer), fractionner une page, rendre un scan cherchable (OCR)
et modifier le texte en gardant la police d'origine (voir edition_pdf.py)."""
import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import edition_pdf as E
import theme
from echelle import px
from theme import Bouton, Carte, Selecteur

MAC = sys.platform == "darwin"
OUTILS = [("lire", "Lire"), ("texte", "✎ Modifier le texte"), ("note", "💬 Note"), ("surligner", "🖍 Surligner"),
          ("ecrire", "T Ajouter du texte"), ("fractionner", "✂ Fractionner"), ("formulaire", "☑ Formulaire")]
AIDE_OUTILS = {
    "lire": "Lecture. Clic droit sur une page ou une vignette : commenter, pivoter, couper, organiser.",
    "texte": "Survolez un texte puis cliquez pour le modifier. Pages scannées : le texte est d’abord lu par OCR.",
    "note": "Cliquez sur la page à l’endroit du commentaire.",
    "surligner": "Glissez sur le texte à surligner (ou sur une zone à encadrer).",
    "ecrire": "Cliquez là où le texte doit commencer.",
    "fractionner": "Cliquez à la hauteur où couper la page en deux, ou où ouvrir un espace pour écrire.",
    "formulaire": "Dessinez une case (ou cliquez) : case à cocher VRAI/FAUX, cellule, ou formule comme dans Excel "
                  "(=SI(C1=0;SOMME(C2;C3);0)). Les noms (C1, C2…) s’affichent sur les cases.",
}


class LecteurPDF(tk.Frame):
    def __init__(self, parent, app):
        self.app, self.th = app, app.th
        super().__init__(parent, bg=self.th.fond)
        self.zoom = 1.0
        self.images, self.vignettes = {}, {}
        self.positions, self.hauteur_totale = [], 1
        self.edition = tk.BooleanVar(value=False)   # = outil « Modifier le texte »
        self.outil = "lire"
        self.recherche = tk.StringVar()
        self.resultats, self.rang = [], -1
        self.survol = None
        self.ocr_en_cours = set()
        self.replies = set()                        # id() des PDF repliés dans l'arborescence
        self.tout_replier = tk.BooleanVar(value=False)
        self.zones_arbre, self.glisse, self.trace = [], None, None
        self.construire()
        if app.document_pdf is not None and app.document_pdf not in app.documents_pdf:
            app.documents_pdf.append(app.document_pdf)
        if self.pdf is not None:
            self.apres_ouverture()
        else:
            self.after(50, self.mise_en_page)

    @property
    def pdf(self):
        return self.app.document_pdf

    @property
    def documents(self):
        return self.app.documents_pdf

    # ------------------------------------------------------------ construction

    def construire(self):
        th = self.th
        outils = tk.Frame(self, bg=th.fond)
        outils.pack(fill="x", padx=px(10), pady=(px(10), px(4)))
        for texte, commande, variante, icone in (
                ("Ouvrir", self.choisir, "plein", "📂"), ("Enregistrer", self.enregistrer, "neutre", "💾"),
                ("Enregistrer sous", self.enregistrer_sous, "fantome", None),
                ("Imprimer", self.imprimer, "fantome", "🖨"), ("Fermer", lambda: self.fermer_document(), "fantome", None)):
            Bouton(outils, th, texte, commande, variante, petit=True, icone=icone).pack(side="left", padx=(0, px(6)))
        outils_pages = tk.Frame(self, bg=th.fond)
        outils_pages.pack(fill="x", padx=px(10), pady=(0, px(4)))
        tk.Label(outils_pages, text="Pages :", bg=th.fond, fg=th.discret, font=th.f(9)).pack(side="left",
                                                                                         padx=(0, px(6)))
        for texte, commande in (("↺", lambda: self.action_page("gauche")), ("↻", lambda: self.action_page("pivoter")),
                                ("Supprimer la page", lambda: self.action_page("supprimer")),
                                ("Page blanche", lambda: self.action_page("blanche")),
                                ("Extraire des pages", self.extraire), ("Insérer un PDF", self.ajouter_pdf),
                                ("OCR : rendre cherchable", self.rendre_cherchable)):
            Bouton(outils_pages, th, texte, commande, "neutre", petit=True).pack(side="left", padx=(0, px(6)))
        Bouton(outils, th, "Anonymiser ces PDF", self.anonymiser, "plein", petit=True, icone="🕶").pack(side="right")
        bas = tk.Frame(self, bg=th.fond)
        bas.pack(fill="x", side="bottom", padx=px(14), pady=(px(2), px(8)))
        self.etat = tk.Label(bas, text="Ouvrez ou déposez un ou plusieurs PDF.", bg=th.fond, fg=th.discret,
                             font=th.f(9), anchor="w")
        self.etat.pack(side="left", fill="x", expand=True)

        corps = tk.Frame(self, bg=th.fond)
        corps.pack(fill="both", expand=True, padx=px(8))
        # arborescence : PDF (repliables) et leurs pages
        gauche = Carte(corps, th, marge=2)
        gauche.pack(side="left", fill="y")
        entete = tk.Frame(gauche.interieur, bg=th.carte)
        entete.pack(fill="x", pady=(0, px(4)))
        tk.Label(entete, text="Documents", bg=th.carte, fg=th.texte, font=th.f(10, "bold"), anchor="w").pack(
            side="left")
        tk.Checkbutton(entete, text="Tout replier", variable=self.tout_replier, command=self.basculer_tout,
                       bg=th.carte, fg=th.discret, selectcolor=th.carte_haute, activebackground=th.carte,
                       activeforeground=th.texte, font=th.f(9), bd=0, highlightthickness=0).pack(side="right")
        cadre = tk.Frame(gauche.interieur, bg=th.carte)
        cadre.pack(fill="y", expand=True)
        self.toile_vignettes = tk.Canvas(cadre, bg=th.carte, width=px(170), highlightthickness=0)
        defil = ttk.Scrollbar(cadre, command=self._defiler_vignettes)
        self.toile_vignettes.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.toile_vignettes.pack(side="left", fill="y", expand=True)
        tv = self.toile_vignettes
        tv.bind("<ButtonPress-1>", self.arbre_appui)
        tv.bind("<B1-Motion>", self.arbre_glisse)
        tv.bind("<ButtonRelease-1>", self.arbre_relache)
        tv.bind("<Button-2>" if MAC else "<Button-3>", self.arbre_menu)
        if MAC:
            tv.bind("<Control-Button-1>", self.arbre_menu)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            tv.bind(seq, lambda e: (tv.yview_scroll(self._pas(e) * 2, "units"), self.dessiner_vignettes()))
        # pages
        centre = Carte(corps, th, marge=2)
        centre.pack(side="left", fill="both", expand=True)
        haut = tk.Frame(centre.interieur, bg=th.carte)
        haut.pack(fill="x", pady=(0, px(6)))
        self.titre = tk.Label(haut, text="Lecteur PDF", bg=th.carte, fg=th.texte, font=th.f(11, "bold"), anchor="w")
        self.titre.pack(side="left")
        Bouton(haut, th, "+", lambda: self.zoomer(1.2), "neutre", petit=True).pack(side="right")
        self.lib_zoom = tk.Label(haut, text="100 %", bg=th.carte, fg=th.discret, font=th.f(9), width=6)
        self.lib_zoom.pack(side="right")
        Bouton(haut, th, "−", lambda: self.zoomer(1 / 1.2), "neutre", petit=True).pack(side="right")
        Bouton(haut, th, "▼", lambda: self.aller_resultat(1), "fantome", petit=True).pack(side="right",
                                                                                        padx=(0, px(12)))
        Bouton(haut, th, "▲", lambda: self.aller_resultat(-1), "fantome", petit=True).pack(side="right")
        champ = tk.Entry(haut, textvariable=self.recherche, width=22, bg=th.carte_haute, fg=th.texte,
                         relief="flat", insertbackground=th.texte, font=th.f(10), highlightthickness=1,
                         highlightbackground=th.bordure, highlightcolor=th.accent)
        champ.pack(side="right", ipady=px(4), padx=(0, px(4)))
        champ.bind("<Return>", lambda e: self.chercher())
        self.champ_recherche = champ
        tk.Label(haut, text="🔍", bg=th.carte, fg=th.discret, font=th.f(10)).pack(side="right", padx=(0, px(4)))
        barre = tk.Frame(centre.interieur, bg=th.carte)
        barre.pack(fill="x", pady=(0, px(6)))
        self.selecteur_outil = Selecteur(barre, th, OUTILS, self.outil, self.choisir_outil)
        self.selecteur_outil.pack(side="left")
        cadre = tk.Frame(centre.interieur, bg=th.carte)
        cadre.pack(fill="both", expand=True)
        self.toile = tk.Canvas(cadre, bg=theme.melange(th.fond, th.texte, 0.06), highlightthickness=0)
        defil = ttk.Scrollbar(cadre, command=self._defiler)
        self.toile.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.toile.pack(side="left", fill="both", expand=True)
        self.toile.bind("<Configure>", lambda e: self.after_idle(self.mise_en_page))
        self.toile.bind("<Motion>", self.mouvement)
        self.toile.bind("<ButtonPress-1>", self.clic)
        self.toile.bind("<B1-Motion>", self.glisser_page)
        self.toile.bind("<ButtonRelease-1>", self.relacher_page)
        self.toile.bind("<Button-2>" if MAC else "<Button-3>", self.menu_page)
        if MAC:
            self.toile.bind("<Control-Button-1>", self.menu_page)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.toile.bind(seq, self.molette)
        try:
            from tkinterdnd2 import DND_FILES
            for w in (self, self.toile, self.toile_vignettes):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", lambda e: self.ouvrir_depot(self.tk.splitlist(e.data)))
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _pas(e):
        return -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1

    # ------------------------------------------------------------ ouverture / enregistrement

    def ouvrir_depot(self, chemins):
        for c in chemins:
            if c.lower().endswith(".pdf"):
                self.ouvrir(c)

    def choisir(self):
        for f in filedialog.askopenfilenames(parent=self, title="Ouvrir un ou plusieurs PDF",
                                             filetypes=[("PDF", "*.pdf")]):
            self.ouvrir(f)

    def confirmer_abandon(self, document=None):
        document = document or self.pdf
        if document is not None and document.modifie:
            return messagebox.askyesno("Lecteur PDF", f"« {document.chemin.name} » a des modifications non "
                                                      "enregistrées. Les abandonner ?", parent=self)
        return True

    def ouvrir(self, chemin):
        """Ouvre un PDF de plus (ou affiche celui-ci s'il est déjà ouvert)."""
        chemin = Path(chemin)
        for d in self.documents:
            if d.chemin.resolve() == chemin.resolve():
                return self.activer(d)
        try:
            document = E.DocumentPDF(chemin)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Impossible d’ouvrir « {chemin.name} » : {e}", parent=self)
            return
        self.documents.append(document)
        if self.tout_replier.get():
            self.replies.add(id(document))
        self.activer(document)

    def activer(self, document, page=0):
        if document is not self.pdf:
            self.app.document_pdf = document
            self.apres_ouverture()
        self.montrer(page)
        self.dessiner_vignettes()

    def apres_ouverture(self):
        self.images.clear()
        self.resultats, self.rang = [], -1
        self.survol = None
        self.toile.yview_moveto(0)
        self.mise_en_page()
        if self.pdf is not None:
            self.statut(f"{self.pdf.chemin.name} : {len(self.pdf)} page(s). {AIDE_OUTILS[self.outil]}")

    def fermer_document(self, document=None):
        document = document or self.pdf
        if document is None or not self.confirmer_abandon(document):
            return
        rang = self.documents.index(document)
        self.documents.remove(document)
        self.oublier_rendus(document)
        document.fermer()
        if document is self.pdf:
            self.app.document_pdf = self.documents[min(rang, len(self.documents) - 1)] if self.documents else None
            self.apres_ouverture()
        self.dessiner_vignettes()

    def enregistrer(self, document=None):
        document = document or self.pdf
        if document is None:
            return
        try:
            document.enregistrer()
            self.statut(f"✓ Enregistré : {document.chemin.name}")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Enregistrement impossible ({e}). Le fichier est peut-être ouvert "
                                                "dans un autre logiciel : utilisez « Enregistrer sous ».", parent=self)
        self.oublier_rendus(document)
        self.mise_en_page()

    def enregistrer_sous(self, document=None):
        document = document or self.pdf
        if document is None:
            return
        f = filedialog.asksaveasfilename(parent=self, title="Enregistrer le PDF sous", defaultextension=".pdf",
                                         initialfile=document.chemin.stem + "_modifie.pdf",
                                         initialdir=str(document.chemin.parent), filetypes=[("PDF", "*.pdf")])
        if f:
            document.enregistrer(f)
            self.statut(f"✓ Enregistré : {Path(f).name}")
            self.mise_en_page()

    def imprimer(self):
        if self.pdf is None:
            return
        if self.pdf.modifie and messagebox.askyesno("Lecteur PDF", "Enregistrer les modifications avant "
                                                                   "d’imprimer ?", parent=self):
            self.enregistrer()
        try:
            if sys.platform == "win32":
                os.startfile(str(self.pdf.chemin), "print")
            else:
                subprocess.Popen(["lp" if MAC else "lpr", str(self.pdf.chemin)])
            self.statut("Document envoyé à l’imprimante par défaut.")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Impression impossible : {e}", parent=self)

    def anonymiser(self):
        """Envoie les PDF ouverts à l'anonymisation (même fenêtre, fonction « Anonymiser »)."""
        if not self.documents:
            self.statut("Ouvrez d’abord un PDF.")
            return
        for d in self.documents:
            if d.modifie:
                if not messagebox.askyesno("Lecteur PDF", f"« {d.chemin.name} » a des modifications : les enregistrer "
                                                          "avant de l’anonymiser ?", parent=self):
                    return
                self.enregistrer(d)
        self.app.anonymiser_depuis_lecteur([str(d.chemin) for d in self.documents])

    # ------------------------------------------------------------ pages (organiser)

    def page_courante(self):
        haut = self.toile.canvasy(self.toile.winfo_height() / 3)
        for i, (y0, y1, _, _) in enumerate(self.positions):
            if y0 <= haut <= y1 + px(18):
                return i
        return 0

    def oublier_rendus(self, document, page=None):
        cle = id(document)
        self.images = {k: v for k, v in self.images.items() if k[0] != cle or (page is not None and k[1] != page)}
        self.vignettes = {k: v for k, v in self.vignettes.items()
                          if k[0] != cle or (page is not None and k[1] != page)}

    def apres_modification(self, document=None, page=None, message=None):
        document = document or self.pdf
        self.oublier_rendus(document, page)
        if page is None:
            document.oublier()
        self.survol = None
        self.mise_en_page()
        if message:
            self.statut(message + " (pensez à enregistrer)")

    def action_page(self, action, n=None, document=None):
        document = document or self.pdf
        if document is None:
            return
        n = self.page_courante() if n is None else n
        if action in ("pivoter", "gauche"):
            document.pivoter(n, 90 if action == "pivoter" else -90)
            message = f"Page {n + 1} pivotée"
        elif action == "supprimer":
            if len(document) == 1:
                self.statut("Impossible de supprimer la seule page du document.")
                return
            if not messagebox.askyesno("Lecteur PDF", f"Supprimer la page {n + 1} ?", parent=self):
                return
            document.supprimer_page(n)
            message = f"Page {n + 1} supprimée"
        elif action == "blanche":
            document.page_blanche(n)
            message = f"Page blanche insérée après la page {n + 1}"
        elif action == "haut" and n > 0:
            document.deplacer_page(n, n - 1)
            message = f"Page {n + 1} remontée"
        elif action == "bas" and n < len(document) - 1:
            document.deplacer_page(n, n + 2)
            message = f"Page {n + 1} descendue"
        else:
            return
        self.apres_modification(document, message=message)

    def deplacer(self, source, n, cible, position):
        """Glisser une vignette : dans le même PDF = déplacer, vers un autre PDF = copier la page."""
        if source is cible:
            if position in (n, n + 1):
                return
            source.deplacer_page(n, position if position < len(source) else -1)
            message = f"Page {n + 1} déplacée"
        else:
            cible.copier_page_de(source, n, position if position < len(cible) else -1)
            message = f"Page {n + 1} de « {source.chemin.name} » copiée dans « {cible.chemin.name} »"
        self.oublier_rendus(source)
        self.apres_modification(cible, message=message)

    def fractionner(self, n, y, espace=0):
        try:
            if espace:
                self.pdf.inserer_espace(n, y, espace)
                message = f"Espace de {espace / 72 * 2.54:.0f} cm ouvert dans la page {n + 1}"
            else:
                self.pdf.fractionner(n, y)
                message = f"Page {n + 1} coupée en deux (pages {n + 1} et {n + 2})"
        except ValueError as e:
            self.statut(f"✗ {e}")
            return
        self.apres_modification(message=message + " — l’outil « Ajouter du texte » permet d’y écrire")

    def extraire(self):
        if self.pdf is None:
            return
        from tkinter import simpledialog
        choix = simpledialog.askstring("Extraire des pages", "Pages à extraire (ex. 1-3, 5) :", parent=self)
        if not choix:
            return
        pages = []
        try:
            for morceau in choix.replace(" ", "").split(","):
                a, _, b = morceau.partition("-")
                pages += list(range(int(a) - 1, int(b or a)))
        except ValueError:
            self.statut("Pages non comprises : écrivez par exemple 1-3, 5")
            return
        pages = [p for p in pages if 0 <= p < len(self.pdf)]
        f = filedialog.asksaveasfilename(parent=self, title="Enregistrer les pages extraites",
                                         defaultextension=".pdf", initialdir=str(self.pdf.chemin.parent),
                                         initialfile=self.pdf.chemin.stem + "_extrait.pdf", filetypes=[("PDF", "*.pdf")])
        if f and pages:
            self.pdf.extraire(pages, f)
            self.statut(f"✓ {len(pages)} page(s) extraite(s) dans {Path(f).name}")

    def ajouter_pdf(self, apres=None):
        if self.pdf is None:
            return self.choisir()
        f = filedialog.askopenfilename(parent=self, title="PDF à insérer après la page affichée",
                                       filetypes=[("PDF", "*.pdf")])
        if f:
            apres = self.page_courante() if apres is None else apres
            self.pdf.ajouter_pdf(f, apres)
            self.apres_modification(message=f"✓ {Path(f).name} inséré après la page {apres + 1}")

    def rendre_cherchable(self):
        if self.pdf is None:
            return
        self.statut("Lecture des pages scannées (OCR)…")
        pdf = self.pdf

        def travail():
            try:
                n = pdf.rendre_cherchable(progression=lambda i, t: self.after(0, lambda: self.statut(
                    f"OCR : page {i + 1}/{t}…")))
                self.after(0, lambda: self.statut(
                    f"✓ {n} page(s) scannée(s) rendue(s) cherchables : texte sélectionnable et recherche possibles "
                    "(pensez à enregistrer)." if n else "Aucune page scannée : le texte est déjà sélectionnable."))
            except Exception as e:  # noqa: BLE001
                message = f"✗ OCR impossible : {e}"
                self.after(0, lambda: self.statut(message))
        threading.Thread(target=travail, daemon=True).start()

    # ------------------------------------------------------------ affichage

    def statut(self, texte):
        try:
            self.etat.configure(text=texte)
        except tk.TclError:
            pass

    def mise_en_page(self):
        c = self.toile
        l = max(200, c.winfo_width())
        if self.pdf is None:
            self.positions = []
            c.configure(scrollregion=(0, 0, l, c.winfo_height()))
            self.titre.configure(text="Lecteur PDF")
            self.dessiner()
            self.dessiner_vignettes()
            return
        doc = self.pdf.doc
        largeur_max = max(p.rect.width for p in doc) if len(doc) else 595
        echelle = (l - px(40)) / largeur_max * self.zoom
        self.positions, y = [], px(16)
        for p in doc:
            h = p.rect.height * echelle
            self.positions.append((y, y + h, max(px(20), (l - p.rect.width * echelle) / 2), echelle))
            y += h + px(18)
        self.hauteur_totale = y
        c.configure(scrollregion=(0, 0, max(l, largeur_max * echelle + px(40)), y))
        self.titre.configure(text=self.pdf.chemin.name + (" — modifié" if self.pdf.modifie else ""))
        self.lib_zoom.configure(text=f"{round(self.zoom * 100)} %")
        self.dessiner()
        self.dessiner_vignettes()

    def pages_visibles(self):
        haut = self.toile.canvasy(0)
        bas = haut + self.toile.winfo_height()
        return [i for i, (y0, y1, _, _) in enumerate(self.positions) if y1 >= haut - 300 and y0 <= bas + 300]

    def rendu(self, n, echelle):
        cle = (id(self.pdf), n, round(echelle, 3))
        if cle not in self.images:
            import pymupdf
            from PIL import Image
            pix = self.pdf.doc[n].get_pixmap(matrix=pymupdf.Matrix(echelle, echelle), alpha=False)
            self.images[cle] = theme.photo(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
            if len(self.images) > 20:
                for k in list(self.images)[:6]:
                    self.images.pop(k, None)
        return self.images[cle]

    def dessiner(self):
        c = self.toile
        c.delete("all")
        if self.pdf is None:
            l, h = c.winfo_width(), c.winfo_height()
            c.create_text(l / 2, h / 2 - px(14), text="Ouvrez des PDF, ou déposez-les ici", fill=self.th.texte,
                          font=self.th.f(15, "bold"))
            c.create_text(l / 2, h / 2 + px(16), text="Lire, commenter, organiser et couper les pages, rendre un scan "
                                                     "cherchable et modifier le texte en gardant la police d’origine",
                          fill=self.th.discret, font=self.th.f(10))
            return
        doc = self.pdf.doc
        for i in self.pages_visibles():
            y0, y1, x0, e = self.positions[i]
            l = doc[i].rect.width * e
            c.create_rectangle(x0 + 3, y0 + 4, x0 + l + 3, y1 + 4, fill=theme.melange(self.th.fond, "#000000", 0.18),
                               outline="")
            c.create_image(x0, y0, image=self.rendu(i, e), anchor="nw")
            c.create_text(x0 + l - 4, y1 + 2, anchor="ne", text=f"page {i + 1}/{len(doc)}", fill=self.th.discret,
                          font=self.th.f(8))
        for k, (n, r) in enumerate(self.resultats):  # résultats de recherche
            if n < len(self.positions):
                y0, _, x0, e = self.positions[n]
                c.create_rectangle(x0 + r.x0 * e - 2, y0 + r.y0 * e - 2, x0 + r.x1 * e + 2, y0 + r.y1 * e + 2,
                                   outline=self.th.second, width=3 if k == self.rang else 1)
        if self.survol is not None:
            self.encadrer(self.survol, "survol")
        if self.outil in ("formulaire", "lire"):
            self.dessiner_noms_champs()

    def dessiner_noms_champs(self):
        """Nom de chaque case (C1, C2…) au-dessus d'elle, pour écrire les formules."""
        visibles = set(self.pages_visibles())
        for c in self.pdf.champs():
            if c["page"] not in visibles:
                continue
            y0, _, x0, e = self.positions[c["page"]]
            r = c["rect"]
            if self.outil == "lire" and c["genre"] != "formule":
                continue
            texte = c["nom"] + (" ƒ" if c["genre"] == "formule" else "")
            self.toile.create_text(x0 + r.x0 * e, y0 + r.y0 * e - 1, anchor="sw", text=texte,
                                   fill=self.th.accent, font=self.th.f(7, "bold"))

    def encadrer(self, ligne, tag):
        if ligne.page >= len(self.positions):
            return
        y0, _, x0, e = self.positions[ligne.page]
        r = ligne.rect
        self.toile.create_rectangle(x0 + r.x0 * e - 3, y0 + r.y0 * e - 3, x0 + r.x1 * e + 3, y0 + r.y1 * e + 3,
                                    outline=self.th.accent, width=2, dash=(4, 2), tags=tag)

    def _defiler(self, *args):
        self.toile.yview(*args)
        self.dessiner()

    def molette(self, e):
        self.toile.yview_scroll(self._pas(e) * 3, "units")
        self.dessiner()

    def zoomer(self, facteur):
        self.zoom = min(4.0, max(0.3, self.zoom * facteur))
        haut = self.toile.yview()[0]
        self.images.clear()
        self.mise_en_page()
        self.toile.yview_moveto(haut)
        self.dessiner()

    def montrer(self, n, y=0):
        if n < len(self.positions):
            y0, _, _, e = self.positions[n]
            self.toile.yview_moveto(max(0, y0 + y * e - px(60)) / max(1, self.hauteur_totale))
            self.dessiner()

    def point_page(self, ex, ey):
        """(page, x, y en points) sous la souris, ou None."""
        x, y = self.toile.canvasx(ex), self.toile.canvasy(ey)
        for i, (y0, y1, x0, e) in enumerate(self.positions):
            if y0 <= y <= y1:
                return i, (x - x0) / e, (y - y0) / e
        return None

    # ------------------------------------------------------------ arborescence (PDF repliables + vignettes)

    def basculer_tout(self):
        if self.tout_replier.get():
            self.replies = {id(d) for d in self.documents}
        else:
            self.replies.clear()
        self.dessiner_vignettes()

    def dessiner_vignettes(self):
        c = self.toile_vignettes
        th = self.th
        c.delete("all")
        self.zones_arbre = []
        largeur_arbre = max(px(150), c.winfo_width() - px(4))
        largeur = largeur_arbre - px(40)
        y = px(4)
        haut = c.canvasy(0)
        bas = haut + max(c.winfo_height(), 200)
        courante = self.page_courante() if self.positions else 0
        import pymupdf
        from PIL import Image
        for d in self.documents:
            actif = d is self.pdf
            replie = id(d) in self.replies
            h_tete = px(26)
            c.create_rectangle(px(2), y, largeur_arbre, y + h_tete, outline="",
                               fill=th.accent_doux if actif else th.carte_haute)
            nom = d.chemin.name if len(d.chemin.name) <= 22 else d.chemin.name[:20] + "…"
            c.create_text(px(8), y + h_tete / 2, anchor="w", font=th.f(9, "bold"), fill=th.texte,
                          text=f"{'▸' if replie else '▾'} {nom}{' •' if d.modifie else ''}")
            c.create_text(largeur_arbre - px(6), y + h_tete / 2, anchor="e", text="✕", fill=th.discret,
                          font=th.f(9))
            self.zones_arbre.append((y, y + h_tete, "tete", d, None))
            y += h_tete + px(6)
            if replie:
                continue
            for page in d.doc:
                e = largeur / page.rect.width
                h = page.rect.height * e
                if y + h >= haut - 200 and y <= bas + 200:
                    cle = (id(d), page.number)
                    if cle not in self.vignettes:
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(e, e), alpha=False)
                        self.vignettes[cle] = theme.photo(Image.frombytes("RGB", (pix.width, pix.height),
                                                                          pix.samples))
                    c.create_image(px(22), y, image=self.vignettes[cle], anchor="nw")
                choisie = actif and page.number == courante
                c.create_rectangle(px(22) - 2, y - 2, px(22) + largeur + 2, y + h + 2,
                                   outline=th.accent if choisie else th.bordure, width=3 if choisie else 1)
                c.create_text(px(12), y + h / 2, text=str(page.number + 1), fill=th.discret, font=th.f(8))
                self.zones_arbre.append((y, y + h, "page", d, page.number))
                y += h + px(10)
            y += px(6)
        if not self.documents:
            c.create_text(largeur_arbre / 2, px(30), text="Aucun PDF ouvert", fill=th.discret, font=th.f(9))
        c.configure(scrollregion=(0, 0, largeur_arbre, y))

    def _defiler_vignettes(self, *args):
        self.toile_vignettes.yview(*args)
        self.dessiner_vignettes()

    def zone_arbre(self, ey):
        y = self.toile_vignettes.canvasy(ey)
        for zone in self.zones_arbre:
            if zone[0] - px(4) <= y <= zone[1] + px(4):
                return zone
        return None

    def cible_arbre(self, ey):
        """(PDF, position d'insertion) pour une vignette lâchée à la hauteur ey."""
        y = self.toile_vignettes.canvasy(ey)
        dernier = None
        for y0, y1, genre, d, n in self.zones_arbre:
            if genre == "tete":
                if y0 <= y <= y1:
                    return d, 0, y1
                dernier = (d, 0, y1)
            else:
                if y < (y0 + y1) / 2:
                    return d, n, y0 - px(5)
                dernier = (d, n + 1, y1 + px(5))
        return dernier

    def arbre_appui(self, e):
        self.glisse = (self.zone_arbre(e.y), e.x, e.y, False)

    def arbre_glisse(self, e):
        if not self.glisse or not self.glisse[0] or self.glisse[0][2] != "page":
            return
        zone, x0, y0, bouge = self.glisse
        if not bouge and abs(e.y - y0) + abs(e.x - x0) < 8:
            return
        self.glisse = (zone, x0, y0, True)
        c = self.toile_vignettes
        c.delete("insertion")
        cible = self.cible_arbre(e.y)
        if cible:
            c.create_line(px(14), cible[2], c.winfo_width() - px(6), cible[2], fill=self.th.accent, width=3,
                          tags="insertion")
        if e.y < 10:
            c.yview_scroll(-1, "units")
        elif e.y > c.winfo_height() - 10:
            c.yview_scroll(1, "units")

    def arbre_relache(self, e):
        if not self.glisse:
            return
        zone, x0, _y0, bouge = self.glisse
        self.glisse = None
        self.toile_vignettes.delete("insertion")
        if zone is None:
            return
        _a, _b, genre, d, n = zone
        if bouge and genre == "page":
            cible = self.cible_arbre(e.y)
            if cible:
                self.deplacer(d, n, cible[0], cible[1])
            return
        if genre == "tete":
            if x0 >= self.toile_vignettes.winfo_width() - px(24):
                return self.fermer_document(d)
            if d is self.pdf or id(d) in self.replies:
                (self.replies.discard if id(d) in self.replies else self.replies.add)(id(d))
            self.activer(d)
        else:
            self.activer(d, n)

    def arbre_menu(self, e):
        zone = self.zone_arbre(e.y)
        if zone is None:
            return
        _a, _b, genre, d, n = zone
        m = self._menu()
        if genre == "tete":
            m.add_command(label=d.chemin.name, state="disabled")
            m.add_separator()
            m.add_command(label="Enregistrer", command=lambda: self.enregistrer(d))
            m.add_command(label="Enregistrer sous…", command=lambda: self.enregistrer_sous(d))
            m.add_command(label="Replier / déplier", command=lambda: (
                (self.replies.discard if id(d) in self.replies else self.replies.add)(id(d)),
                self.dessiner_vignettes()))
            m.add_command(label="Fermer", command=lambda: self.fermer_document(d))
        else:
            if d is not self.pdf:
                self.activer(d, n)
            m.add_command(label=f"Page {n + 1}", state="disabled")
            m.add_separator()
            for libelle, action in (("↻ Pivoter à droite", "pivoter"), ("↺ Pivoter à gauche", "gauche"),
                                    ("Monter d’un cran", "haut"), ("Descendre d’un cran", "bas"),
                                    ("Insérer une page blanche après", "blanche"), ("Supprimer la page", "supprimer")):
                m.add_command(label=libelle, command=lambda a=action: self.action_page(a, n, d))
            m.add_command(label="Insérer un PDF après cette page…", command=lambda: self.ajouter_pdf(n))
            m.add_separator()
            m.add_command(label="Astuce : glissez une vignette pour la déplacer (ou la copier dans un autre PDF)",
                          state="disabled")
        m.tk_popup(e.x_root, e.y_root)

    def _menu(self):
        th = self.th
        return tk.Menu(self, tearoff=0, bg=th.carte, fg=th.texte, activebackground=th.accent_doux,
                       activeforeground=th.texte, font=th.f(10))

    # ------------------------------------------------------------ recherche

    def chercher(self):
        texte = self.recherche.get().strip()
        if not texte or self.pdf is None:
            return
        self.resultats = self.pdf.chercher(texte)
        self.rang = -1
        if not self.resultats:
            self.statut(f"« {texte} » : aucun résultat. (Scan ? « Rendre cherchable (OCR) » d’abord.)")
            self.dessiner()
            return
        self.aller_resultat(1)

    def aller_resultat(self, sens):
        if not self.resultats:
            return self.chercher()
        self.rang = (self.rang + sens) % len(self.resultats)
        n, r = self.resultats[self.rang]
        self.montrer(n, r.y0)
        self.statut(f"Résultat {self.rang + 1} sur {len(self.resultats)} — page {n + 1}")

    # ------------------------------------------------------------ outils (souris sur la page)

    def choisir_outil(self, outil):
        self.outil = outil
        self.edition.set(outil == "texte")
        self.selecteur_outil.choisir(outil)
        self.survol = None
        curseurs = {"texte": "xterm", "note": "hand2", "surligner": "crosshair", "ecrire": "xterm",
                    "fractionner": "sb_v_double_arrow", "formulaire": "crosshair"}
        self.toile.configure(cursor=curseurs.get(outil, ""))
        self.statut(AIDE_OUTILS[outil])
        self.dessiner()

    def basculer_edition(self):
        """Compatibilité : la case « Modifier le texte » = l'outil du même nom."""
        self.choisir_outil("texte" if self.edition.get() else "lire")

    def ligne_sous(self, x, y):
        for i, (y0, y1, x0, e) in enumerate(self.positions):
            if y0 <= y <= y1:
                px_, py_ = (x - x0) / e, (y - y0) / e
                if self.pdf.est_scannee(i) and i not in self.pdf.ocr:
                    return ("ocr", i)
                for l in self.pdf.lignes(i):
                    if l.rect.x0 - 2 <= px_ <= l.rect.x1 + 2 and l.rect.y0 - 2 <= py_ <= l.rect.y1 + 2:
                        return l
        return None

    def annotation_sous(self, ex, ey):
        point = self.point_page(ex, ey)
        if point is None:
            return None
        n, x, y = point
        for rect, genre, contenu, xref in self.pdf.annotations(n):
            if rect.x0 - 3 <= x <= rect.x1 + 3 and rect.y0 - 3 <= y <= rect.y1 + 3:
                return n, rect, genre, contenu, xref
        return None

    def mouvement(self, e):
        if self.pdf is None:
            return
        if self.outil == "fractionner":
            self.toile.delete("coupe")
            point = self.point_page(e.x, e.y)
            if point:
                y0, _, x0, ech = self.positions[point[0]]
                l = self.pdf.doc[point[0]].rect.width * ech
                yy = self.toile.canvasy(e.y)
                self.toile.create_line(x0 - px(10), yy, x0 + l + px(10), yy, fill=self.th.accent, width=2,
                                       dash=(6, 3), tags="coupe")
            return
        if self.outil != "texte":
            return
        cible = self.ligne_sous(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
        nouvelle = cible if isinstance(cible, E.Ligne) else None
        if nouvelle is not self.survol:
            self.survol = nouvelle
            self.toile.delete("survol")
            if nouvelle is not None:
                self.encadrer(nouvelle, "survol")

    def clic(self, e):
        self.trace = None
        if self.pdf is None:
            return self.choisir()
        point = self.point_page(e.x, e.y)
        if self.outil == "texte":
            cible = self.ligne_sous(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
            if isinstance(cible, tuple):
                return self.lire_scan(cible[1])
            if cible is not None:
                self.fenetre_modification(cible)
        elif point is None:
            return
        elif self.outil == "lire":
            champ = self.champ_sous(e.x, e.y)
            if champ:
                return self.remplir_champ(champ)
            annotation = self.annotation_sous(e.x, e.y)
            if annotation:
                self.menu_annotation(annotation, e)
        elif self.outil == "note":
            self.nouvelle_note(*point)
        elif self.outil == "ecrire":
            self.nouveau_texte(*point)
        elif self.outil in ("surligner", "formulaire"):
            self.trace = (point[0], self.toile.canvasx(e.x), self.toile.canvasy(e.y))
        elif self.outil == "fractionner":
            self.menu_fractionner(point, e)

    def glisser_page(self, e):
        if not self.trace:
            return
        _n, x0, y0 = self.trace
        self.toile.delete("trace")
        self.toile.create_rectangle(x0, y0, self.toile.canvasx(e.x), self.toile.canvasy(e.y),
                                    outline=self.th.second, width=2, dash=(4, 2), tags="trace")

    def relacher_page(self, e):
        if not self.trace:
            return
        n, x0, y0 = self.trace
        self.trace = None
        self.toile.delete("trace")
        x1, y1 = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        py0, _, px0, ech = self.positions[n]
        if self.outil == "formulaire":
            return self.menu_nouveau_champ(n, (min(x0, x1) - px0) / ech, (min(y0, y1) - py0) / ech,
                                           (max(x0, x1) - px0) / ech, (max(y0, y1) - py0) / ech, e)
        if abs(x1 - x0) < 4 and abs(y1 - y0) < 4:
            return
        rect = (min(x0, x1) - px0) / ech, (min(y0, y1) - py0) / ech, (max(x0, x1) - px0) / ech, \
            (max(y0, y1) - py0) / ech
        self.pdf.surligner(n, rect)
        self.apres_modification(page=n, message="Surligné")

    def menu_page(self, e):
        if self.pdf is None:
            return
        point = self.point_page(e.x, e.y)
        if point is None:
            return
        n, x, y = point
        m = self._menu()
        champ = self.champ_sous(e.x, e.y)
        if champ:
            self._entrees_champ(m, champ)
            m.add_separator()
        annotation = self.annotation_sous(e.x, e.y)
        if annotation:
            self._entrees_annotation(m, annotation)
            m.add_separator()
        m.add_command(label="💬 Ajouter une note ici", command=lambda: self.nouvelle_note(n, x, y))
        m.add_command(label="T Ajouter du texte ici", command=lambda: self.nouveau_texte(n, x, y))
        m.add_separator()
        m.add_command(label="✂ Couper la page en deux à cette hauteur", command=lambda: self.fractionner(n, y))
        for cm in (2, 5, 10):
            m.add_command(label=f"Ouvrir un espace de {cm} cm ici (pour écrire)",
                          command=lambda c=cm: self.fractionner(n, y, c / 2.54 * 72))
        m.add_separator()
        m.add_command(label="↻ Pivoter la page", command=lambda: self.action_page("pivoter", n))
        m.add_command(label="Supprimer la page", command=lambda: self.action_page("supprimer", n))
        m.tk_popup(e.x_root, e.y_root)

    def menu_fractionner(self, point, e):
        n, _x, y = point
        m = self._menu()
        m.add_command(label="✂ Couper la page en deux ici", command=lambda: self.fractionner(n, y))
        for cm in (2, 5, 10):
            m.add_command(label=f"Ouvrir un espace de {cm} cm ici (pour écrire)",
                          command=lambda c=cm: self.fractionner(n, y, c / 2.54 * 72))
        m.add_command(label="Annuler", command=lambda: None)
        m.tk_popup(e.x_root, e.y_root)

    def _entrees_annotation(self, m, annotation):
        n, _rect, genre, contenu, xref = annotation
        noms = {"Text": "Note", "FreeText": "Texte ajouté", "Highlight": "Surlignage", "Square": "Cadre"}
        m.add_command(label=f"{noms.get(genre, genre)} : « {contenu[:40]} »" if contenu else noms.get(genre, genre),
                      state="disabled")
        if genre in ("Text", "FreeText"):
            m.add_command(label="Modifier…", command=lambda: self.modifier_annotation(n, xref, contenu))
        m.add_command(label="Supprimer", command=lambda: (self.pdf.supprimer_annotation(n, xref),
                                                          self.apres_modification(page=n, message="Supprimé")))

    def menu_annotation(self, annotation, e):
        m = self._menu()
        self._entrees_annotation(m, annotation)
        m.tk_popup(e.x_root, e.y_root)

    # ------------------------------------------------------------ formulaire façon Excel

    def champ_sous(self, ex, ey):
        point = self.point_page(ex, ey)
        if point is None:
            return None
        n, x, y = point
        for c in self.pdf.champs(n):
            r = c["rect"]
            if r.x0 - 2 <= x <= r.x1 + 2 and r.y0 - 2 <= y <= r.y1 + 2:
                return c
        return None

    def menu_nouveau_champ(self, n, x0, y0, x1, y1, e):
        petit = (x1 - x0) < 6 and (y1 - y0) < 6  # simple clic : taille par défaut

        def creer(genre):
            if petit:
                rect = (x0, y0, x0 + 13, y0 + 13) if genre == "case" else (x0, y0, x0 + 110, y0 + 18)
            else:
                rect = (x0, y0, x1, y1)
            formule = None
            if genre == "formule":
                noms = ", ".join(c["nom"] for c in self.pdf.champs()) or "aucune case pour l’instant"
                formule = self.demander_texte("Cellule formule", "Formule comme dans Excel, par exemple "
                                              "=SI(C1=0;SOMME(C2;C3);0)\nCases existantes : " + noms, "=")
                if not formule or formule.strip() == "=":
                    return
            try:
                nom = self.pdf.ajouter_champ(n, rect, genre, formule=formule)
            except Exception as ex:  # noqa: BLE001
                messagebox.showerror("Formulaire", f"Case non créée : {ex}", parent=self)
                return
            self.apres_modification(message=f"☑ Case « {nom} » créée ({'VRAI/FAUX' if genre == 'case' else genre})")
        m = self._menu()
        m.add_command(label="☑ Case à cocher (VRAI / FAUX)", command=lambda: creer("case"))
        m.add_command(label="▭ Cellule (texte ou nombre)", command=lambda: creer("cellule"))
        m.add_command(label="ƒ Cellule formule (=SI, SOMME, ET, OU…)", command=lambda: creer("formule"))
        m.add_command(label="Annuler", command=lambda: None)
        m.tk_popup(e.x_root, e.y_root)

    def remplir_champ(self, champ):
        nom = champ["nom"]
        if champ["genre"] == "formule":
            erreur = getattr(self.pdf, "erreurs_formules", {}).get(nom)
            self.statut(f"{nom} = {champ['valeur']}   ({champ['formule']})" + (f" — ✗ {erreur}" if erreur else ""))
            return
        if champ["genre"] == "case":
            resultats = self.pdf.changer_valeur(nom, not champ["valeur"])
        else:
            texte = self.demander_texte(f"Cellule {nom}", f"Valeur de {nom} (texte ou nombre) :", champ["valeur"])
            if texte is None:
                return
            resultats = self.pdf.changer_valeur(nom, texte)
        self.oublier_rendus(self.pdf)
        self.mise_en_page()
        calculs = ", ".join(f"{k} = {v}" for k, v in resultats.items())
        self.statut(f"{nom} modifié" + (f" — {calculs}" if calculs else "") + " (pensez à enregistrer)")

    def _entrees_champ(self, m, champ):
        nom = champ["nom"]
        genre = {"case": "case à cocher", "cellule": "cellule", "formule": "formule"}[champ["genre"]]
        m.add_command(label=f"{nom} ({genre})" + (f" : {champ['formule']}" if champ["formule"] else ""),
                      state="disabled")
        if champ["genre"] != "formule":
            m.add_command(label="Changer la valeur" if champ["genre"] == "cellule" else "Cocher / décocher",
                          command=lambda: self.remplir_champ(champ))
        else:
            m.add_command(label="Modifier la formule…", command=lambda: self._modifier_champ(nom, formule=True,
                                                                                            actuelle=champ["formule"]))
        m.add_command(label="Renommer…", command=lambda: self._modifier_champ(nom))
        m.add_command(label="Supprimer la case", command=lambda: (self.pdf.supprimer_champ(nom),
                                                                  self.apres_modification(message=f"{nom} supprimée")))

    def _modifier_champ(self, nom, formule=False, actuelle=""):
        if formule:
            texte = self.demander_texte(f"Formule de {nom}", "Formule (comme dans Excel) :", actuelle)
            options = {"formule": texte}
        else:
            texte = self.demander_texte(f"Renommer {nom}", "Nouveau nom (les formules qui l’utilisent suivent) :", nom)
            options = {"nouveau_nom": (texte or "").strip()}
        if not texte:
            return
        try:
            self.pdf.modifier_champ(nom, **options)
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror("Formulaire", f"Modification impossible : {ex}", parent=self)
            return
        self.apres_modification(message=f"{nom} modifiée")

    def nouvelle_note(self, n, x, y):
        texte = self.demander_texte("Nouvelle note", "Commentaire (visible en survolant l’icône dans tous les "
                                                     "lecteurs PDF) :")
        if texte:
            self.pdf.ajouter_note(n, x, y, texte)
            self.apres_modification(page=n, message="💬 Note ajoutée")

    def nouveau_texte(self, n, x, y):
        texte = self.demander_texte("Ajouter du texte", "Texte à poser sur la page (plusieurs lignes possibles) :")
        if texte:
            self.pdf.texte_libre(n, x, y, texte)
            self.apres_modification(page=n, message="Texte ajouté")

    def modifier_annotation(self, n, xref, contenu):
        texte = self.demander_texte("Modifier", "Nouveau texte :", contenu)
        if texte is not None:
            self.pdf.modifier_annotation(n, xref, texte)
            self.apres_modification(page=n, message="Modifié")

    def demander_texte(self, titre, info, initial=""):
        """Petite fenêtre de saisie (plusieurs lignes). Renvoie le texte, ou None si annulé."""
        th = self.th
        f = tk.Toplevel(self)
        f.title(titre)
        f.configure(bg=th.fond)
        f.transient(self.winfo_toplevel())
        carte = Carte(f, th, marge=10)
        carte.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        i = carte.interieur
        tk.Label(i, text=info, bg=th.carte, fg=th.texte, font=th.f(10), anchor="w").pack(fill="x", pady=(0, px(6)))
        zone = tk.Text(i, width=50, height=5, bg=th.carte_haute, fg=th.texte, relief="flat", font=th.f(11),
                       insertbackground=th.texte, highlightthickness=1, highlightbackground=th.bordure,
                       highlightcolor=th.accent, wrap="word")
        zone.pack(fill="both", expand=True)
        zone.insert("1.0", initial)
        zone.focus_set()
        resultat = {"texte": None}

        def valider(evenement=None):
            resultat["texte"] = zone.get("1.0", "end").rstrip("\n")
            f.destroy()
            return "break"
        boutons = tk.Frame(i, bg=th.carte)
        boutons.pack(fill="x", pady=(px(10), 0))
        Bouton(boutons, th, "Valider", valider, "plein").pack(side="right")
        Bouton(boutons, th, "Annuler", f.destroy, "fantome").pack(side="right", padx=(0, px(6)))
        tk.Label(boutons, text="Ctrl+Entrée pour valider", bg=th.carte, fg=th.discret, font=th.f(8)).pack(side="left")
        zone.bind("<Control-Return>", valider)
        f.bind("<Escape>", lambda e: f.destroy())
        f.update_idletasks()
        f.geometry(f"+{self.winfo_rootx() + px(220)}+{self.winfo_rooty() + px(180)}")
        f.grab_set()
        self.wait_window(f)
        return resultat["texte"]

    # ------------------------------------------------------------ modification du texte

    def lire_scan(self, n):
        if n in self.ocr_en_cours:
            return
        self.ocr_en_cours.add(n)
        self.statut(f"Page {n + 1} scannée : lecture du texte (OCR), quelques secondes…")
        pdf = self.pdf

        def travail():
            try:
                lignes = pdf.lignes_ocr(n)
                self.after(0, lambda: self.statut(f"Page {n + 1} lue : {len(lignes)} ligne(s). Cliquez sur une ligne "
                                                  "pour la modifier."))
            except Exception as e:  # noqa: BLE001
                message = f"✗ OCR impossible : {e}"
                self.after(0, lambda: self.statut(message))
            finally:
                self.ocr_en_cours.discard(n)
        threading.Thread(target=travail, daemon=True).start()

    def _apercu_scan(self, parent, ligne, valeur):
        """Aperçu en direct (avant / après) d'une modification de scan, recalculé quand on s'arrête de taper."""
        th = self.th
        cadre = tk.Frame(parent, bg=th.carte)
        cadre.pack(fill="x", pady=(px(10), 0))
        info = tk.Label(cadre, text="Aperçu : tapez le nouveau texte…", bg=th.carte, fg=th.discret, font=th.f(9),
                        anchor="w", justify="left", wraplength=px(560))
        info.pack(fill="x")
        images = {}
        etiquettes = []
        for titre in ("Avant", "Après"):
            ligne_cadre = tk.Frame(cadre, bg=th.carte)
            ligne_cadre.pack(fill="x", pady=(px(4), 0))
            tk.Label(ligne_cadre, text=titre, width=6, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w").pack(
                side="left")
            e = tk.Label(ligne_cadre, bg="#ffffff", bd=1, relief="solid")
            e.pack(side="left")
            etiquettes.append(e)
        pdf = self.pdf
        try:
            scan = pdf._image_scan(ligne.page)  # lu ici (fil de la fenêtre) : le calcul ne touche plus au document
        except Exception as e:  # noqa: BLE001
            info.configure(text=f"Aperçu indisponible : {e}")
            return
        etat = {"demande": None, "travail": False, "minuterie": None}

        def montrer(avant, apres, explication, texte):
            if not cadre.winfo_exists() or texte != valeur.get():
                return
            largeur = px(560)
            for e, image in zip(etiquettes, (avant, apres)):
                k = min(2.0, largeur / max(1, image.width))
                petite = image.resize((max(1, int(image.width * k)), max(1, int(image.height * k))))
                images[e] = theme.photo(petite)
                e.configure(image=images[e])
            info.configure(text="Aperçu — " + explication)

        def calculer():
            texte = etat["demande"]
            etat["travail"] = True

            def travail():
                try:
                    avant, apres, explication = pdf.apercu(ligne, texte, scan=scan)
                    self.after(0, lambda: montrer(avant, apres, explication, texte))
                except Exception as e:  # noqa: BLE001
                    message = f"Aperçu indisponible : {e}"
                    self.after(0, lambda: info.winfo_exists() and info.configure(text=message))
                finally:
                    def fini():
                        etat["travail"] = False
                        if cadre.winfo_exists() and etat["demande"] != texte:
                            calculer()
                    self.after(0, fini)
            threading.Thread(target=travail, daemon=True).start()

        def changement(*_):
            if etat["minuterie"]:
                self.after_cancel(etat["minuterie"])

            def lancer():
                etat["minuterie"] = None
                if not cadre.winfo_exists() or valeur.get() == ligne.texte:
                    return
                etat["demande"] = valeur.get()
                if pdf._banques.get(ligne.page) is None:
                    info.configure(text="Aperçu : lecture des lettres de la page (quelques secondes, une seule fois)…")
                if not etat["travail"]:
                    calculer()
            etat["minuterie"] = self.after(450, lancer)
        valeur.trace_add("write", changement)
        self._apercu_etat = etat  # pour l'autotest

    def fenetre_modification(self, ligne):
        th = self.th
        f = tk.Toplevel(self)
        f.title("Modifier le texte")
        f.configure(bg=th.fond)
        f.transient(self.winfo_toplevel())
        carte = Carte(f, th, marge=10)
        carte.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        i = carte.interieur
        tk.Label(i, text="Modifier le texte", bg=th.carte, fg=th.texte, font=th.f(12, "bold"), anchor="w").pack(fill="x")
        if ligne.scan:
            info = "Page scannée : le texte sera redessiné dans la police la plus ressemblante, même taille et couleur."
        else:
            info = f"Police d’origine : {ligne.police.split('+', 1)[-1]}, {ligne.taille:.1f} pt"
        tk.Label(i, text=info, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w", justify="left",
                 wraplength=px(520)).pack(fill="x", pady=(0, px(8)))
        valeur = tk.StringVar(value=ligne.texte)
        champ = tk.Entry(i, textvariable=valeur, width=60, bg=th.carte_haute, fg=th.texte, relief="flat",
                         insertbackground=th.texte, font=th.f(11), highlightthickness=1,
                         highlightbackground=th.bordure, highlightcolor=th.accent)
        champ.pack(fill="x", ipady=px(6))
        champ.focus_set()
        champ.select_range(0, "end")
        if ligne.scan:
            self._apercu_scan(i, ligne, valeur)
        boutons = tk.Frame(i, bg=th.carte)
        boutons.pack(fill="x", pady=(px(10), 0))

        def valider(evenement=None):
            nouveau = valeur.get()
            f.destroy()
            if nouveau == ligne.texte:
                return
            if ligne.scan:
                self.statut("Modification du scan : lecture des lettres de la page…")
                self.update_idletasks()
            try:
                explication = self.pdf.remplacer(ligne, nouveau)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Modification impossible : {e}", parent=self)
                return
            self.apres_modification(page=ligne.page, message=f"✓ Texte modifié — {explication}")
        Bouton(boutons, th, "Remplacer", valider, "plein").pack(side="right")
        Bouton(boutons, th, "Annuler", f.destroy, "fantome").pack(side="right", padx=(0, px(6)))
        champ.bind("<Return>", valider)
        f.bind("<Escape>", lambda e: f.destroy())
        f.update_idletasks()
        f.geometry(f"+{self.winfo_rootx() + px(200)}+{self.winfo_rooty() + px(160)}")
