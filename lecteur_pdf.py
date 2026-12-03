"""Onglet « Lecteur PDF » : lire, chercher, organiser les pages, rendre un scan cherchable (OCR) et modifier
le texte en gardant la police d'origine (voir edition_pdf.py)."""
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
from theme import Bouton, Carte, Interrupteur

MAC = sys.platform == "darwin"


class LecteurPDF(tk.Frame):
    def __init__(self, parent, app):
        self.app, self.th = app, app.th
        super().__init__(parent, bg=self.th.fond)
        self.zoom = 1.0
        self.images, self.vignettes = {}, {}
        self.positions, self.hauteur_totale = [], 1
        self.edition = tk.BooleanVar(value=False)
        self.recherche = tk.StringVar()
        self.resultats, self.rang = [], -1
        self.survol = None
        self.ocr_en_cours = set()
        self.construire()
        if app.document_pdf is not None:
            self.apres_ouverture()
        else:
            self.after(50, self.mise_en_page)

    @property
    def pdf(self):
        return self.app.document_pdf

    # ------------------------------------------------------------ construction

    def construire(self):
        th = self.th
        outils = tk.Frame(self, bg=th.fond)
        outils.pack(fill="x", padx=px(10), pady=(px(10), px(4)))
        for texte, commande, variante, icone in (
                ("Ouvrir", self.choisir, "plein", "📂"), ("Enregistrer", self.enregistrer, "neutre", "💾"),
                ("Enregistrer sous", self.enregistrer_sous, "fantome", None),
                ("Imprimer", self.imprimer, "fantome", "🖨")):
            Bouton(outils, th, texte, commande, variante, petit=True, icone=icone).pack(side="left", padx=(0, px(6)))
        tk.Frame(outils, bg=th.bordure, width=1, height=px(24)).pack(side="left", padx=px(6))
        for texte, commande in (("↻ Pivoter", lambda: self.action_page("pivoter")),
                                ("Supprimer la page", lambda: self.action_page("supprimer")),
                                ("Extraire des pages", self.extraire), ("Ajouter un PDF", self.ajouter_pdf),
                                ("OCR : rendre cherchable", self.rendre_cherchable)):
            Bouton(outils, th, texte, commande, "neutre", petit=True).pack(side="left", padx=(0, px(6)))
        bas = tk.Frame(self, bg=th.fond)
        bas.pack(fill="x", side="bottom", padx=px(14), pady=(px(2), px(8)))
        self.etat = tk.Label(bas, text="Ouvrez ou déposez un PDF.", bg=th.fond, fg=th.discret, font=th.f(9),
                             anchor="w")
        self.etat.pack(side="left", fill="x", expand=True)

        corps = tk.Frame(self, bg=th.fond)
        corps.pack(fill="both", expand=True, padx=px(8))
        # vignettes
        gauche = Carte(corps, th, marge=2)
        gauche.pack(side="left", fill="y")
        tk.Label(gauche.interieur, text="Pages", bg=th.carte, fg=th.texte, font=th.f(10, "bold"), anchor="w").pack(
            fill="x", pady=(0, px(4)))
        cadre = tk.Frame(gauche.interieur, bg=th.carte)
        cadre.pack(fill="y", expand=True)
        self.toile_vignettes = tk.Canvas(cadre, bg=th.carte, width=px(130), highlightthickness=0)
        defil = ttk.Scrollbar(cadre, command=self._defiler_vignettes)
        self.toile_vignettes.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.toile_vignettes.pack(side="left", fill="y", expand=True)
        self.toile_vignettes.bind("<Button-1>", self.clic_vignette)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.toile_vignettes.bind(seq, lambda e: (self.toile_vignettes.yview_scroll(self._pas(e) * 2, "units"),
                                                      self.dessiner_vignettes()))
        # pages
        centre = Carte(corps, th, marge=2)
        centre.pack(side="left", fill="both", expand=True)
        haut = tk.Frame(centre.interieur, bg=th.carte)
        haut.pack(fill="x", pady=(0, px(6)))
        self.titre = tk.Label(haut, text="Lecteur PDF", bg=th.carte, fg=th.texte, font=th.f(11, "bold"), anchor="w")
        self.titre.pack(side="left")
        Interrupteur(haut, th, "Modifier le texte", self.edition, commande=self.basculer_edition).pack(
            side="right", padx=(px(16), 0))
        Bouton(haut, th, "+", lambda: self.zoomer(1.2), "neutre", petit=True).pack(side="right")
        self.lib_zoom = tk.Label(haut, text="100 %", bg=th.carte, fg=th.discret, font=th.f(9), width=6)
        self.lib_zoom.pack(side="right")
        Bouton(haut, th, "−", lambda: self.zoomer(1 / 1.2), "neutre", petit=True).pack(side="right")
        Bouton(haut, th, "▼", lambda: self.aller_resultat(1), "fantome", petit=True).pack(side="right",
                                                                                        padx=(0, px(12)))
        Bouton(haut, th, "▲", lambda: self.aller_resultat(-1), "fantome", petit=True).pack(side="right")
        champ = tk.Entry(haut, textvariable=self.recherche, width=24, bg=th.carte_haute, fg=th.texte,
                         relief="flat", insertbackground=th.texte, font=th.f(10), highlightthickness=1,
                         highlightbackground=th.bordure, highlightcolor=th.accent)
        champ.pack(side="right", ipady=px(4), padx=(0, px(4)))
        champ.bind("<Return>", lambda e: self.chercher())
        self.champ_recherche = champ
        tk.Label(haut, text="🔍", bg=th.carte, fg=th.discret, font=th.f(10)).pack(side="right", padx=(0, px(4)))
        cadre = tk.Frame(centre.interieur, bg=th.carte)
        cadre.pack(fill="both", expand=True)
        self.toile = tk.Canvas(cadre, bg=theme.melange(th.fond, th.texte, 0.06), highlightthickness=0)
        defil = ttk.Scrollbar(cadre, command=self._defiler)
        self.toile.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.toile.pack(side="left", fill="both", expand=True)
        self.toile.bind("<Configure>", lambda e: self.after_idle(self.mise_en_page))
        self.toile.bind("<Motion>", self.mouvement)
        self.toile.bind("<Button-1>", self.clic)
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
        pdfs = [c for c in chemins if c.lower().endswith(".pdf")]
        if pdfs:
            self.ouvrir(pdfs[0])

    def choisir(self):
        f = filedialog.askopenfilename(parent=self, title="Ouvrir un PDF", filetypes=[("PDF", "*.pdf")])
        if f:
            self.ouvrir(f)

    def confirmer_abandon(self):
        if self.pdf is not None and self.pdf.modifie:
            return messagebox.askyesno("Lecteur PDF", "Le PDF ouvert a des modifications non enregistrées. "
                                                      "Les abandonner ?", parent=self)
        return True

    def ouvrir(self, chemin):
        if not self.confirmer_abandon():
            return
        try:
            document = E.DocumentPDF(chemin)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Impossible d’ouvrir ce PDF : {e}", parent=self)
            return
        if self.pdf is not None:
            self.pdf.fermer()
        self.app.document_pdf = document
        self.apres_ouverture()

    def apres_ouverture(self):
        self.images.clear()
        self.vignettes.clear()
        self.resultats, self.rang = [], -1
        self.toile.yview_moveto(0)
        self.mise_en_page()
        self.statut(f"{len(self.pdf)} page(s). Cochez « Modifier le texte » pour changer un texte.")

    def enregistrer(self):
        if self.pdf is None:
            return
        try:
            self.pdf.enregistrer()
            self.statut(f"✓ Enregistré : {self.pdf.chemin.name}")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Enregistrement impossible ({e}). Le fichier est peut-être ouvert "
                                                "dans un autre logiciel : utilisez « Enregistrer sous ».", parent=self)
        self.mise_en_page()

    def enregistrer_sous(self):
        if self.pdf is None:
            return
        f = filedialog.asksaveasfilename(parent=self, title="Enregistrer le PDF sous", defaultextension=".pdf",
                                         initialfile=self.pdf.chemin.stem + "_modifie.pdf",
                                         initialdir=str(self.pdf.chemin.parent), filetypes=[("PDF", "*.pdf")])
        if f:
            self.pdf.enregistrer(f)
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

    # ------------------------------------------------------------ pages

    def page_courante(self):
        haut = self.toile.canvasy(self.toile.winfo_height() / 3)
        for i, (y0, y1, _, _) in enumerate(self.positions):
            if y0 <= haut <= y1 + px(18):
                return i
        return 0

    def action_page(self, action):
        if self.pdf is None:
            return
        n = self.page_courante()
        if action == "pivoter":
            self.pdf.pivoter(n)
        elif action == "supprimer":
            if len(self.pdf) == 1:
                self.statut("Impossible de supprimer la seule page du document.")
                return
            if not messagebox.askyesno("Lecteur PDF", f"Supprimer la page {n + 1} ?", parent=self):
                return
            self.pdf.supprimer_page(n)
        self.images.clear()
        self.vignettes.clear()
        self.mise_en_page()
        self.statut(f"Page {n + 1} : {'pivotée' if action == 'pivoter' else 'supprimée'} (pensez à enregistrer).")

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

    def ajouter_pdf(self):
        if self.pdf is None:
            return self.choisir()
        f = filedialog.askopenfilename(parent=self, title="Ajouter un PDF à la fin", filetypes=[("PDF", "*.pdf")])
        if f:
            self.pdf.ajouter_pdf(f)
            self.vignettes.clear()
            self.mise_en_page()
            self.statut(f"✓ {Path(f).name} ajouté à la fin (pensez à enregistrer).")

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
            self.dessiner()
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
        cle = (n, round(echelle, 3))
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
            c.create_text(l / 2, h / 2 - px(14), text="Ouvrez un PDF, ou déposez-le ici", fill=self.th.texte,
                          font=self.th.f(15, "bold"))
            c.create_text(l / 2, h / 2 + px(16), text="Lire, chercher, organiser les pages, rendre un scan cherchable "
                                                     "et modifier le texte en gardant la police d’origine",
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

    # ------------------------------------------------------------ vignettes

    def dessiner_vignettes(self):
        c = self.toile_vignettes
        c.delete("all")
        if self.pdf is None:
            return
        import pymupdf
        from PIL import Image
        largeur = px(110)
        y = px(6)
        haut = c.canvasy(0)
        bas = haut + c.winfo_height()
        self.pos_vignettes = []
        courante = self.page_courante() if self.positions else 0
        for page in self.pdf.doc:
            e = largeur / page.rect.width
            h = page.rect.height * e
            self.pos_vignettes.append((y, y + h))
            if y + h >= haut - 200 and y <= bas + 200:
                if page.number not in self.vignettes:
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(e, e), alpha=False)
                    self.vignettes[page.number] = theme.photo(Image.frombytes("RGB", (pix.width, pix.height),
                                                                              pix.samples))
                c.create_image(px(8), y, image=self.vignettes[page.number], anchor="nw")
            c.create_rectangle(px(8) - 2, y - 2, px(8) + largeur + 2, y + h + 2,
                               outline=self.th.accent if page.number == courante else self.th.bordure,
                               width=3 if page.number == courante else 1)
            c.create_text(px(8) + largeur / 2, y + h + px(9), text=str(page.number + 1), fill=self.th.discret,
                          font=self.th.f(8))
            y += h + px(24)
        c.configure(scrollregion=(0, 0, px(126), y))

    def _defiler_vignettes(self, *args):
        self.toile_vignettes.yview(*args)
        self.dessiner_vignettes()

    def clic_vignette(self, e):
        y = self.toile_vignettes.canvasy(e.y)
        for i, (y0, y1) in enumerate(getattr(self, "pos_vignettes", [])):
            if y0 <= y <= y1 + px(20):
                self.montrer(i)
                self.dessiner_vignettes()
                return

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

    # ------------------------------------------------------------ modification du texte

    def basculer_edition(self):
        self.survol = None
        self.toile.configure(cursor="xterm" if self.edition.get() else "")
        self.statut("Survolez un texte puis cliquez pour le modifier. Pages scannées : le texte est d’abord lu "
                    "par OCR." if self.edition.get() else "Modification du texte désactivée.")
        self.dessiner()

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

    def mouvement(self, e):
        if not self.edition.get() or self.pdf is None:
            return
        cible = self.ligne_sous(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
        nouvelle = cible if isinstance(cible, E.Ligne) else None
        if nouvelle is not self.survol:
            self.survol = nouvelle
            self.toile.delete("survol")
            if nouvelle is not None:
                self.encadrer(nouvelle, "survol")

    def clic(self, e):
        if self.pdf is None:
            return self.choisir()
        if not self.edition.get():
            return
        cible = self.ligne_sous(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
        if isinstance(cible, tuple):
            return self.lire_scan(cible[1])
        if cible is not None:
            self.fenetre_modification(cible)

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
        boutons = tk.Frame(i, bg=th.carte)
        boutons.pack(fill="x", pady=(px(10), 0))

        def valider(evenement=None):
            nouveau = valeur.get()
            f.destroy()
            if nouveau == ligne.texte:
                return
            try:
                explication = self.pdf.remplacer(ligne, nouveau)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Modification impossible : {e}", parent=self)
                return
            self.images = {k: v for k, v in self.images.items() if k[0] != ligne.page}
            self.vignettes.pop(ligne.page, None)
            self.survol = None
            self.mise_en_page()
            self.statut(f"✓ Texte modifié — {explication}. Pensez à enregistrer.")
        Bouton(boutons, th, "Remplacer", valider, "plein").pack(side="right")
        Bouton(boutons, th, "Annuler", f.destroy, "fantome").pack(side="right", padx=(0, px(6)))
        champ.bind("<Return>", valider)
        f.bind("<Escape>", lambda e: f.destroy())
        f.update_idletasks()
        f.geometry(f"+{self.winfo_rootx() + px(200)}+{self.winfo_rooty() + px(160)}")
