"""Onglet « Lecteur PDF » : plusieurs PDF ouverts (arborescence repliable), lire, sélectionner et copier le texte,
chercher, naviguer (signets, liens, présentation), commenter, surligner / souligner / barrer, dessiner, tampons,
signatures et images, organiser les pages (glisser, pivoter, supprimer, insérer), fractionner une page, rendre un
scan cherchable (OCR), modifier le texte en gardant la police d'origine (voir edition_pdf.py), annuler / rétablir,
imprimer. Conçu pour servir de lecteur PDF par défaut."""
import datetime
import io
import os
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import edition_pdf as E
import icones
import theme
from echelle import px
from theme import Bouton, Carte, Selecteur

MAC = sys.platform == "darwin"
CMD = "⌘" if MAC else "Ctrl+"
CURSEUR_COIN = "size_nw_se" if sys.platform == "win32" else "bottom_right_corner"
OUTILS = [("lire", "Lire, sélectionner et copier le texte"), ("texte", "Modifier le texte"),
          ("surligner", "Surligner"), ("souligner", "Souligner"), ("barrer", "Barrer"), ("note", "Note"),
          ("ecrire", "Ajouter du texte"), ("dessin", "Dessiner à main levée"), ("cadre", "Cadre"),
          ("cercle", "Cercle"), ("fleche", "Flèche"), ("tampon", "Tampon"), ("signer", "Signature ou image"),
          ("gomme", "Gomme (efface en refaisant le fond)"), ("fractionner", "Fractionner la page"),
          ("formulaire", "Formulaire")]
AIDE_OUTILS = {
    "lire": "Lecture. Glissez sur le texte pour le sélectionner (Ctrl+C pour copier, clic droit pour surligner…), "
            "glissez un commentaire, un tampon ou une signature pour le déplacer.",
    "texte": "Cliquez dans un bloc de texte et écrivez directement dans la page (clic à côté pour valider, Échap "
             "pour annuler) ; glissez-le pour le déplacer (Maj : une seule ligne). Scans : lus d’abord par OCR.",
    "surligner": "Glissez sur le texte à surligner (sur un scan sans texte : la zone est encadrée).",
    "souligner": "Glissez sur le texte à souligner.",
    "barrer": "Glissez sur le texte à barrer.",
    "note": "Cliquez sur la page à l’endroit du commentaire.",
    "ecrire": "Cliquez là où le texte doit commencer.",
    "dessin": "Dessinez à la souris (ou au stylet) ; chaque trait peut être déplacé ou supprimé ensuite.",
    "cadre": "Glissez pour tracer un cadre.",
    "cercle": "Glissez pour tracer un cercle ou une ellipse.",
    "fleche": "Glissez du début à la pointe de la flèche.",
    "tampon": "Cliquez où poser le tampon (Approuvé, Payé, Reçu le…). Glissez un tampon pour le déplacer.",
    "signer": "Cliquez où poser votre signature (dessinée une fois, gardée pour la suite) ou une image.",
    "gomme": "Glissez sur ce qu’il faut effacer : le fond est refait (papier du scan, couleur de la page autour), "
             "sans rectangle blanc. Ctrl+Z pour annuler.",
    "fractionner": "Cliquez à la hauteur où couper la page en deux, ou où ouvrir un espace pour écrire.",
    "formulaire": "Dessinez une case (ou cliquez) : case à cocher VRAI/FAUX, cellule, ou formule comme dans Excel "
                  "(=SI(C1=0;SOMME(C2;C3);0)). Les noms (C1, C2…) s’affichent sur les cases.",
}
COULEURS = [("Jaune", (1, 0.92, 0.2)), ("Vert", (0.45, 0.85, 0.3)), ("Bleu", (0.1, 0.35, 0.9)),
            ("Rouge", (0.85, 0.1, 0.1)), ("Orange", (1, 0.55, 0.1)), ("Violet", (0.55, 0.25, 0.8)),
            ("Rose", (1, 0.45, 0.7)), ("Noir", (0, 0, 0))]
COULEURS_DEFAUT = {"surligner": (1, 0.92, 0.2), "souligner": (0.1, 0.35, 0.9), "barrer": (0.85, 0.1, 0.1),
                   "dessin": (0.1, 0.2, 0.8), "forme": (0.85, 0.1, 0.1), "tampon": (0.8, 0.1, 0.1),
                   "ecrire": (0, 0, 0)}
GROUPE_COULEUR = {"surligner": "surligner", "souligner": "souligner", "barrer": "barrer", "dessin": "dessin",
                  "cadre": "forme", "cercle": "forme", "fleche": "forme", "tampon": "tampon", "ecrire": "ecrire"}
EPAISSEURS = [("Trait fin", 1.0), ("Trait moyen", 2.0), ("Trait épais", 4.0)]
TAMPONS = ["APPROUVÉ", "BON POUR ACCORD", "PAYÉ", "REÇU LE {date}", "VU LE {date}", "CONFIDENTIEL", "COPIE",
           "URGENT", "REFUSÉ"]
NOMS_ANNOTATIONS = {"Text": "Note", "FreeText": "Texte ajouté ou tampon", "Highlight": "Surlignage",
                    "Underline": "Soulignement", "StrikeOut": "Texte barré", "Square": "Cadre", "Circle": "Cercle",
                    "Line": "Flèche ou trait", "Ink": "Dessin", "Stamp": "Image ou signature"}
REDIMENSIONNABLES = ("Stamp", "FreeText", "Square", "Circle")
MARQUAGES = ("Highlight", "Underline", "StrikeOut", "Squiggly")  # sur le texte : ni glissés ni cliqués
RACCOURCIS = [(f"{CMD}O", "Ouvrir"), (f"{CMD}S / {CMD}Maj+S", "Enregistrer / Enregistrer sous"),
              (f"{CMD}P", "Imprimer"), (f"{CMD}W", "Fermer le PDF"), (f"{CMD}F, F3, Maj+F3", "Chercher, suivant, précédent"),
              (f"{CMD}H", "Rechercher et remplacer dans tout le PDF"),
              (f"{CMD}Z / {CMD}Y", "Annuler / Rétablir"), (f"{CMD}C / {CMD}A", "Copier la sélection / tout le texte de la page"),
              (f"{CMD}+ / {CMD}− / {CMD}0", "Zoom / ajuster à la largeur (ou Ctrl + molette)"),
              ("Page préc. / Page suiv., ← →", "Page précédente / suivante"), ("Début / Fin", "Première / dernière page"),
              ("Retour arrière", "Revenir après avoir suivi un lien ou un signet"), ("F5", "Présentation plein écran"),
              ("Échap", "Revenir à l’outil Lire, effacer la sélection")]


def couleur_hexa(c):
    return theme.hexa(tuple(v * 255 for v in c))


def taille_lisible(octets):
    return f"{octets / 1024:.0f} Ko" if octets < 1024 * 1024 else f"{octets / 1024 / 1024:.1f} Mo"


def date_pdf(texte):
    """« D:20240131143000+01'00' » -> « 31/01/2024 14:30 »."""
    t = (texte or "").removeprefix("D:")
    if len(t) >= 8 and t[:8].isdigit():
        date = f"{t[6:8]}/{t[4:6]}/{t[:4]}"
        if len(t) >= 12 and t[8:12].isdigit():
            date += f" {t[8:10]}:{t[10:12]}"
        return date
    return texte or "—"


def negatif_couleurs(image):
    """Mode nuit : fond noir et texte clair, mais les couleurs gardent leur teinte (surlignage toujours jaune)."""
    from PIL import Image, ImageOps
    t, s, v = ImageOps.invert(image).convert("HSV").split()
    t = t.point(lambda k: (k + 128) % 256)
    return Image.merge("HSV", (t, s, v)).convert("RGB")


class Infobulle:
    """Petite bulle d'aide au survol (palette d'outils)."""

    def __init__(self, widget, texte, th):
        self.widget, self.texte, self.th = widget, texte, th
        self.fenetre = self.minuterie = None
        widget.bind("<Enter>", self.entrer, add="+")
        widget.bind("<Leave>", self.sortir, add="+")
        widget.bind("<ButtonPress>", self.sortir, add="+")

    def entrer(self, evenement=None):
        self.sortir()
        self.minuterie = self.widget.after(450, self.montrer)

    def sous_la_souris(self):
        """Vrai si le bouton est encore affiché et que la souris est dessus."""
        try:
            w = self.widget
            if not w.winfo_viewable():
                return False
            x, y = w.winfo_pointerxy()
            return (w.winfo_rootx() <= x < w.winfo_rootx() + w.winfo_width()
                    and w.winfo_rooty() <= y < w.winfo_rooty() + w.winfo_height())
        except (tk.TclError, KeyError):
            return False

    def surveiller(self):
        """La bulle disparaît dès que son bouton est caché (colonne repliée, mode changé…) ou que la souris
        l'a quitté sans que Tk le signale."""
        self.minuterie = None
        if self.fenetre is None:
            return
        if not self.sous_la_souris():
            return self.sortir()
        self.minuterie = self.widget.after(250, self.surveiller)

    def montrer(self):
        self.minuterie = None
        if not self.sous_la_souris():
            return
        try:
            f = tk.Toplevel(self.widget)
            f.wm_overrideredirect(True)
            tk.Label(f, text=self.texte, bg=self.th.carte_haute, fg=self.th.texte, font=self.th.f(9), bd=1,
                     relief="solid", padx=px(6), pady=px(3)).pack()
            f.geometry(f"+{self.widget.winfo_rootx() + self.widget.winfo_width() + px(4)}"
                       f"+{self.widget.winfo_rooty()}")
            self.fenetre = f
            self.minuterie = self.widget.after(250, self.surveiller)
        except tk.TclError:
            self.fenetre = None

    def sortir(self, evenement=None):
        if self.minuterie:
            try:
                self.widget.after_cancel(self.minuterie)
            except tk.TclError:
                pass
            self.minuterie = None
        if self.fenetre is not None:
            try:
                self.fenetre.destroy()
            except tk.TclError:
                pass
            self.fenetre = None


TYPES_COMMENTAIRES = {"Text": ("💬", "Note"), "FreeText": ("T", "Texte"), "Highlight": ("🖍", "Surlignage"),
                      "Underline": ("U", "Soulignement"), "StrikeOut": ("S", "Barré"), "Squiggly": ("~", "Ondulé"),
                      "Ink": ("✏", "Dessin"), "Square": ("▭", "Cadre"), "Circle": ("◯", "Cercle"),
                      "Line": ("➝", "Flèche"), "Stamp": ("▣", "Tampon ou image"), "Polygon": ("⬠", "Forme"),
                      "PolyLine": ("⌇", "Trait"), "FileAttachment": ("📎", "Pièce jointe"), "Caret": ("‸", "Insertion")}


def fichier_libre(dossier, nom, extension=".pdf"):
    """dossier/nom.pdf, ou « nom (2).pdf »… si ce fichier existe déjà (rien n'est écrasé)."""
    cible = Path(dossier) / f"{nom}{extension}"
    k = 2
    while cible.exists():
        cible = Path(dossier) / f"{nom} ({k}){extension}"
        k += 1
    return cible


class LecteurPDF(tk.Frame):
    def __init__(self, parent, app):
        self.app, self.th = app, app.th
        super().__init__(parent, bg=self.th.fond)
        vue = dict(app.reglages.get("pdf_vue") or {})
        self.zoom = 1.0                              # multiplie l'ajustement choisi (largeur, page, taille réelle)
        self.ajustement = tk.StringVar(value=vue.get("ajustement", "largeur"))
        self.double = tk.BooleanVar(value=bool(vue.get("double", False)))
        self.nuit = tk.BooleanVar(value=bool(vue.get("nuit", False)))
        self.couleurs = dict(COULEURS_DEFAUT)
        for cle, valeur in (vue.get("couleurs") or {}).items():
            if cle in self.couleurs and isinstance(valeur, (list, tuple)) and len(valeur) == 3:
                self.couleurs[cle] = tuple(float(v) for v in valeur)
        self.epaisseur = float(vue.get("epaisseur", 2.0))
        self.images, self.vignettes = {}, {}
        self.positions, self.largeurs, self.hauteur_totale = [], [], 1
        self.edition = tk.BooleanVar(value=False)   # = outil « Modifier le texte »
        self.outil = "lire"
        self.recherche = tk.StringVar()
        self.resultats, self.rang = [], -1
        self.survol = None
        self.ocr_en_cours = set()
        self._conversions = set()                   # fichiers en cours de conversion en PDF
        self.replies = set()                        # id() des PDF repliés dans l'arborescence
        self.tout_replier = tk.BooleanVar(value=False)
        self.zones_arbre, self.glisse, self.geste = [], None, None
        self.selection = []                          # texte sélectionné : [(page, premier mot, dernier mot)]
        self._calques, self._infos, self._signets = [], {}, []
        self.historique = []                         # pages quittées en suivant un lien (Retour arrière)
        self.panneau = "pages"
        self._commentaires, self._renommage, self._sur_place = [], None, None
        self.construire()
        if app.document_pdf is not None and app.document_pdf not in app.documents_pdf:
            app.documents_pdf.append(app.document_pdf)
        if self.pdf is not None:
            self.apres_ouverture()
        else:
            self.after(50, self.mise_en_page)
        self.after(1200, self.verifier_lecteur_par_defaut)
        self.after(1500, E.prechauffer_polices)

    @property
    def pdf(self):
        return self.app.document_pdf

    @property
    def documents(self):
        return self.app.documents_pdf

    # ------------------------------------------------------------ construction

    def construire(self):
        th = self.th
        # les commandes (fichier, pages, document, anonymiser) sont dans la colonne « Fonctions » à gauche de la
        # fenêtre ; la barre d'état est celle de la fenêtre
        self.bouton_defaut = None
        self.corps = corps = tk.Frame(self, bg=th.fond)
        corps.pack(fill="both", expand=True, padx=px(8), pady=(px(8), 0))
        # à droite : tous les documents ouverts (repliables) et leurs pages, ou signets du document affiché
        self.carte_documents = gauche = Carte(corps, th, marge=2)
        gauche.pack(side="right", fill="y", padx=(px(6), 0))
        entete = tk.Frame(gauche.interieur, bg=th.carte)
        entete.pack(fill="x", pady=(0, px(4)))
        tk.Label(entete, text="Documents", bg=th.carte, fg=th.texte, font=th.f(10, "bold"), anchor="w").pack(
            side="left")
        tk.Checkbutton(entete, text="Tout replier", variable=self.tout_replier, command=self.basculer_tout,
                       bg=th.carte, fg=th.discret, selectcolor=th.carte_haute, activebackground=th.carte,
                       activeforeground=th.texte, font=th.f(9), bd=0, highlightthickness=0).pack(side="right")
        self.choix_panneau = Selecteur(gauche.interieur, th, [("pages", "Pages"), ("signets", "Signets"),
                                                              ("commentaires", "Notes")], "pages",
                                       self.choisir_panneau)
        self.choix_panneau.pack(fill="x", pady=(0, px(4)))
        self.cadre_pages = cadre = tk.Frame(gauche.interieur, bg=th.carte)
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
        tv.bind("<Double-Button-1>", self.arbre_double_clic)
        tv.bind("<Button-2>" if MAC else "<Button-3>", self.arbre_menu)
        if MAC:
            tv.bind("<Control-Button-1>", self.arbre_menu)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            tv.bind(seq, lambda e: (tv.yview_scroll(self._pas(e) * 2, "units"), self.dessiner_vignettes()))
        # signets (sommaire du PDF)
        self.cadre_signets = tk.Frame(gauche.interieur, bg=th.carte)
        self.liste_signets = tk.Listbox(self.cadre_signets, width=24, bg=th.carte, fg=th.texte, font=th.f(9),
                                        relief="flat", highlightthickness=0, activestyle="none",
                                        selectbackground=th.accent_doux, selectforeground=th.texte, bd=0)
        boutons_signets = tk.Frame(self.cadre_signets, bg=th.carte)
        boutons_signets.pack(side="bottom", fill="x", pady=(px(4), 0))
        self.liste_signets.pack(fill="both", expand=True)
        Bouton(boutons_signets, th, "Ajouter", self.ajouter_signet, "neutre", petit=True, icone="＋").pack(side="left")
        b = Bouton(boutons_signets, th, "✎", self.renommer_signet, "fantome", petit=True)
        b.pack(side="left", padx=(px(4), 0))
        Infobulle(b, "Renommer le signet choisi", th)
        b = Bouton(boutons_signets, th, "✕", self.supprimer_signet, "fantome", petit=True)
        b.pack(side="left")
        Infobulle(b, "Supprimer le signet choisi", th)
        self.liste_signets.bind("<<ListboxSelect>>", self.aller_signet)
        self.liste_signets.bind("<Double-Button-1>", lambda e: self.renommer_signet())
        self.liste_signets.bind("<Button-2>" if MAC else "<Button-3>", self.menu_signet)
        self.construire_commentaires(gauche.interieur)

        # pages
        self.centre = centre = Carte(corps, th, marge=2)
        centre.pack(side="left", fill="both", expand=True)
        haut = tk.Frame(centre.interieur, bg=th.carte)
        haut.pack(fill="x", pady=(0, px(4)))
        self.titre = tk.Label(haut, text="Lecteur PDF", bg=th.carte, fg=th.texte, font=th.f(11, "bold"), anchor="w")
        self.titre.pack(side="left")
        Bouton(haut, th, "▼", lambda: self.aller_resultat(1), "fantome", petit=True).pack(side="right")
        Bouton(haut, th, "▲", lambda: self.aller_resultat(-1), "fantome", petit=True).pack(side="right")
        champ = tk.Entry(haut, textvariable=self.recherche, width=22, bg=th.carte_haute, fg=th.texte,
                         relief="flat", insertbackground=th.texte, font=th.f(10), highlightthickness=1,
                         highlightbackground=th.bordure, highlightcolor=th.accent)
        champ.pack(side="right", ipady=px(4), padx=(0, px(4)))
        champ.bind("<Return>", lambda e: self.chercher())
        champ.bind("<Shift-Return>", lambda e: self.aller_resultat(-1))
        self.champ_recherche = champ
        tk.Label(haut, text="🔍", bg=th.carte, fg=th.discret, font=th.f(10)).pack(side="right", padx=(0, px(4)))
        # navigation, annuler, zoom, affichage
        nav = tk.Frame(centre.interieur, bg=th.carte)
        nav.pack(fill="x", pady=(0, px(6)))
        for texte, commande, aide in (("⏮", lambda: self.aller_page(0), "Première page"),
                                      ("◀", lambda: self.page_voisine(-1), "Page précédente")):
            b = Bouton(nav, th, texte, commande, "fantome", petit=True)
            b.pack(side="left")
            Infobulle(b, aide, th)
        self.champ_page = tk.Entry(nav, width=5, justify="center", bg=th.carte_haute, fg=th.texte, relief="flat",
                                   insertbackground=th.texte, font=th.f(10), highlightthickness=1,
                                   highlightbackground=th.bordure, highlightcolor=th.accent)
        self.champ_page.pack(side="left", ipady=px(3), padx=(px(2), px(4)))
        self.champ_page.bind("<Return>", self.page_tapee)
        self.lib_pages = tk.Label(nav, text="/ 0", bg=th.carte, fg=th.discret, font=th.f(10))
        self.lib_pages.pack(side="left", padx=(0, px(2)))
        for texte, commande, aide in (("▶", lambda: self.page_voisine(1), "Page suivante"),
                                      ("⏭", lambda: self.aller_page(10 ** 9), "Dernière page")):
            b = Bouton(nav, th, texte, commande, "fantome", petit=True)
            b.pack(side="left")
            Infobulle(b, aide, th)
        tk.Frame(nav, bg=th.bordure, width=1).pack(side="left", fill="y", padx=px(8), pady=px(4))
        self.b_annuler = Bouton(nav, th, "Annuler", self.annuler, "fantome", petit=True, icone="↶")
        self.b_annuler.pack(side="left")
        Infobulle(self.b_annuler, f"Annuler la dernière modification ({CMD}Z)", th)
        self.b_retablir = Bouton(nav, th, "Rétablir", self.retablir, "fantome", petit=True, icone="↷")
        self.b_retablir.pack(side="left")
        Infobulle(self.b_retablir, f"Rétablir ({CMD}Y)", th)
        b_aff = Bouton(nav, th, "Affichage", lambda: self.menu_affichage(b_aff), "neutre", petit=True, icone="▦")
        b_aff.pack(side="right")
        Bouton(nav, th, "+", lambda: self.zoomer(1.2), "neutre", petit=True).pack(side="right", padx=(0, px(8)))
        self.lib_zoom = tk.Label(nav, text="100 %", bg=th.carte, fg=th.discret, font=th.f(9), width=6)
        self.lib_zoom.pack(side="right")
        Bouton(nav, th, "−", lambda: self.zoomer(1 / 1.2), "neutre", petit=True).pack(side="right")

        cadre = tk.Frame(centre.interieur, bg=th.carte)
        cadre.pack(fill="both", expand=True)
        self.construire_palette(cadre)
        self.toile = tk.Canvas(cadre, bg=self._fond_toile(), highlightthickness=0, takefocus=1)
        defil = ttk.Scrollbar(cadre, command=self._defiler)
        defil_h = ttk.Scrollbar(cadre, orient="horizontal", command=self.toile.xview)
        self.toile.configure(yscrollcommand=defil.set, xscrollcommand=defil_h.set)
        defil.pack(side="right", fill="y")
        defil_h.pack(side="bottom", fill="x")
        self.toile.pack(side="left", fill="both", expand=True)
        self.toile.bind("<Configure>", lambda e: self.after_idle(self.mise_en_page))
        self.toile.bind_class("EditionBloc", "<KeyPress>", self._touche_bloc)
        self.toile.bind("<Motion>", self.mouvement)
        self.toile.bind("<ButtonPress-1>", self.clic)
        self.toile.bind("<B1-Motion>", self.glisser_page)
        self.toile.bind("<ButtonRelease-1>", self.relacher_page)
        self.toile.bind("<Double-Button-1>", self.double_clic)
        self.toile.bind("<Triple-Button-1>", self.triple_clic)
        self.toile.bind("<Button-2>" if MAC else "<Button-3>", self.menu_page)
        if MAC:
            self.toile.bind("<Control-Button-1>", self.menu_page)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.toile.bind(seq, self.molette)
        for seq in ("<Control-MouseWheel>", "<Control-Button-4>", "<Control-Button-5>") + (
                ("<Command-MouseWheel>",) if MAC else ()):
            self.toile.bind(seq, lambda e: (self.zoomer(1.1 if self._pas(e) < 0 else 1 / 1.1), "break")[1])
        for seq in ("<Shift-MouseWheel>", "<Shift-Button-4>", "<Shift-Button-5>"):
            self.toile.bind(seq, lambda e: (self.toile.xview_scroll(self._pas(e) * 3, "units"), "break")[1])
        try:
            from tkinterdnd2 import DND_FILES
            for w in (self, self.toile, self.toile_vignettes):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", lambda e: self.app.deposer(self.tk.splitlist(e.data)))
        except Exception:  # noqa: BLE001
            pass

    def construire_palette(self, parent):
        """Palette verticale des outils (icônes, bulle d'aide au survol) et choix de la couleur.
        Quand la fenêtre est trop basse, les outils passent sur plusieurs colonnes : aucun n'est caché."""
        th = self.th
        self.palette = tk.Frame(parent, bg=th.carte)
        self.palette.pack(side="left", fill="y", padx=(0, px(6)))
        self.boutons_outils = {}
        self._elements_palette = []  # (widget, est_separateur)
        separations = {"surligner", "note", "dessin", "tampon", "fractionner"}

        def separateur():
            self._elements_palette.append((tk.Frame(self.palette, bg=th.bordure, height=1), True))

        for cle, libelle in OUTILS:
            if cle in separations:
                separateur()
            b = tk.Label(self.palette, image=icones.icone(cle, th.texte, px(18)), bg=th.carte, cursor="hand2",
                         width=px(30), height=px(28))
            b.bind("<Button-1>", lambda e=None, c=cle: self.choisir_outil(c))
            b.bind("<Enter>", lambda e=None, c=cle: self._survol_outil(c, True), add="+")
            b.bind("<Leave>", lambda e=None, c=cle: self._survol_outil(c, False), add="+")
            Infobulle(b, libelle, th)
            self.boutons_outils[cle] = b
            self._elements_palette.append((b, False))
        separateur()
        self.pastille = tk.Canvas(self.palette, width=px(26), height=px(26), bg=th.carte, highlightthickness=0,
                                  cursor="hand2")
        self._elements_palette.append((self.pastille, False))
        self.pastille.bind("<Button-1>", self.menu_couleur)
        Infobulle(self.pastille, "Couleur et épaisseur de l’outil", th)
        self._disposition_palette = None
        self._ranger_palette(10 ** 6)
        parent.bind("<Configure>", lambda e: self._ranger_palette(e.height), add="+")
        self._peindre_palette()

    def _ranger_palette(self, hauteur):
        """Range les outils en colonnes de la hauteur disponible (une seule si tout tient)."""
        if hauteur <= 1:
            return
        hauteur = max(hauteur, px(80))
        places, col, ligne, y = [], 0, 0, 0
        for w, sep in self._elements_palette:
            h = (1 + 2 * px(3)) if sep else (w.winfo_reqheight() + 2 * px(1))
            if y and y + h > hauteur and not sep:
                col, ligne, y = col + 1, 0, 0
            if sep and y == 0:
                places.append(None)  # pas de trait en haut d'une colonne
                continue
            places.append((ligne, col))
            ligne, y = ligne + 1, y + h
        if places == self._disposition_palette:
            return
        self._disposition_palette = places
        for (w, sep), pl in zip(self._elements_palette, places):
            if pl is None:
                w.grid_forget()
            elif sep:
                w.grid(row=pl[0], column=pl[1], sticky="ew", pady=px(3), padx=px(4))
            else:
                w.grid(row=pl[0], column=pl[1], pady=px(1), padx=px(3))

    def _survol_outil(self, cle, dessus):
        b = self.boutons_outils.get(cle)
        if b is not None and cle != self.outil:
            try:  # bouton déjà détruit (thème changé pendant le survol)
                b.configure(bg=self.th.neutre if dessus else self.th.carte)
            except tk.TclError:
                pass

    def _peindre_palette(self):
        th = self.th
        for cle, b in self.boutons_outils.items():
            actif = cle == self.outil
            b.configure(bg=th.accent if actif else th.carte,
                        image=icones.icone(cle, th.sur_accent if actif else th.texte, px(18)))
        groupe = GROUPE_COULEUR.get(self.outil)
        p = self.pastille
        p.delete("all")
        t = px(26)
        if groupe:
            p.create_oval(px(4), px(4), t - px(4), t - px(4), fill=couleur_hexa(self.couleurs[groupe]),
                          outline=th.bordure)
        else:
            p.create_oval(px(6), px(6), t - px(6), t - px(6), fill="", outline=th.bordure, dash=(2, 2))

    def _fond_toile(self):
        return "#202124" if self.nuit.get() else self.th.document

    @staticmethod
    def _pas(e):
        return -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1

    def _menu(self):
        th = self.th
        return tk.Menu(self, tearoff=0, bg=th.carte, fg=th.texte, activebackground=th.accent_doux,
                       activeforeground=th.texte, font=th.f(10), selectcolor=th.accent)

    @staticmethod
    def _sous(m, widget):
        m.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    # ------------------------------------------------------------ menus

    def _remplir_recents(self, m):
        recents = [Path(c) for c in self.app.reglages.get("pdf_recents", [])]
        for chemin in recents[:12]:
            m.add_command(label=f"{chemin.name}   —   {chemin.parent}", command=lambda c=chemin: self.ouvrir(c),
                          state="normal" if chemin.exists() else "disabled")
        if recents:
            m.add_separator()
            m.add_command(label="Vider la liste", command=self.vider_recents)
        else:
            m.add_command(label="Aucun fichier récent", state="disabled")

    @staticmethod
    def dossier_court(dossier, n=2):
        """« …/Clients/2026 » plutôt que le chemin complet."""
        parties = Path(dossier).parts
        return str(Path(*parties[-n:])) if len(parties) <= n + 1 else "…" + os.sep + str(Path(*parties[-n:]))

    def menu_recents(self, bouton):
        """Fichiers récents : nom en clair, dossier en gris, dans un menu soigné."""
        m = theme.MenuJoli(self, self.th, largeur=320)
        m.titre("Fichiers récents")
        recents = [Path(c) for c in self.app.reglages.get("pdf_recents", [])]
        for chemin in recents[:12]:
            existe = chemin.exists()
            m.element(chemin.stem, (lambda c=chemin: self.ouvrir(c)) if existe else None,
                      icone="page" if chemin.suffix.lower() == ".pdf" else "document",
                      detail=self.dossier_court(chemin.parent) + ("" if existe else "  ·  introuvable"),
                      actif=existe)
        if recents:
            m.separateur()
            m.element("Vider la liste", self.vider_recents, icone="supprimer", discret=True)
        else:
            m.element("Aucun fichier récent", actif=False)
        m.montrer_a_cote(bouton) if bouton.winfo_rootx() < self.winfo_rootx() else m.montrer_sous(bouton)
        return m

    def vider_recents(self):
        self.app.reglages["pdf_recents"] = []
        self._sauver_reglages()

    def _remplir_affichage(self, m):
        for valeur, libelle, raccourci in (("largeur", "Ajuster à la largeur", f"{CMD}0"),
                                           ("page", "Page entière", None), ("reel", "Taille réelle", None)):
            m.add_radiobutton(label=libelle, value=valeur, variable=self.ajustement, accelerator=raccourci,
                              command=lambda v=valeur: self.ajuster(v))
        m.add_separator()
        m.add_checkbutton(label="Deux pages côte à côte", variable=self.double, command=self.changer_vue)
        m.add_checkbutton(label="Mode nuit (pages en négatif)", variable=self.nuit, command=self.changer_vue)
        m.add_separator()
        m.add_command(label="Présentation plein écran", accelerator="F5", command=self.presentation)

    def menu_affichage(self, bouton):
        m = self._menu()
        self._remplir_affichage(m)
        self._sous(m, bouton)

    def menu_couleur(self, evenement=None):
        groupe = GROUPE_COULEUR.get(self.outil)
        if groupe is None:
            self.statut("Choisissez d’abord un outil qui dessine (surligner, dessin, cadre, tampon…).")
            return
        m = self._menu()
        self._pastilles_menu = []
        for nom, c in COULEURS:
            from PIL import Image
            pastille = theme.photo(Image.new("RGB", (px(14), px(14)), tuple(round(v * 255) for v in c)))
            self._pastilles_menu.append(pastille)
            m.add_command(label=f"  {nom}", image=pastille, compound="left",
                          command=lambda c=c: self.changer_couleur(groupe, c))
        m.add_command(label="Autre couleur…", command=lambda: self.autre_couleur(groupe))
        if groupe in ("dessin", "forme"):
            m.add_separator()
            self._var_epaisseur = tk.DoubleVar(value=self.epaisseur)
            for nom, e in EPAISSEURS:
                m.add_radiobutton(label=nom, value=e, variable=self._var_epaisseur,
                                  command=lambda e=e: self.changer_epaisseur(e))
        widget = self.pastille
        m.tk_popup(widget.winfo_rootx() + widget.winfo_width(), widget.winfo_rooty())

    def changer_couleur(self, groupe, couleur):
        self.couleurs[groupe] = tuple(couleur)
        self._peindre_palette()
        self.memoriser_vue()

    def autre_couleur(self, groupe):
        from tkinter import colorchooser
        _rvb, hexa = colorchooser.askcolor(color=couleur_hexa(self.couleurs[groupe]), parent=self,
                                           title="Couleur de l’outil")
        if hexa:
            self.changer_couleur(groupe, tuple(v / 255 for v in theme.rvb(hexa)))

    def changer_epaisseur(self, epaisseur):
        self.epaisseur = epaisseur
        self.memoriser_vue()

    def aide_raccourcis(self):
        messagebox.showinfo("Raccourcis clavier", "\n".join(f"{a} : {b}" for a, b in RACCOURCIS), parent=self)

    # ------------------------------------------------------------ raccourcis clavier (relayés par interface.py)

    def _focus(self):
        try:
            return self.focus_get()
        except (KeyError, tk.TclError):  # liste déroulante ouverte…
            return None

    def raccourci(self, e):
        """Touche pressée alors que le lecteur est affiché. Renvoie « break » si elle a servi."""
        focus = self._focus()
        if focus is not None and focus.winfo_toplevel() is not self.winfo_toplevel():
            return None  # petite fenêtre ouverte (saisie d'une note…) : la touche est pour elle
        saisie = isinstance(focus, (tk.Entry, ttk.Entry, tk.Text, tk.Listbox, tk.Spinbox))
        commande = bool(e.state & (0x8 if MAC else 0x4))
        maj = bool(e.state & 0x1)
        touche = e.keysym.lower()
        if commande:
            if saisie and touche in ("z", "y", "a", "plus", "minus", "equal", "0"):
                return None
            actions = {"o": self.choisir, "s": self.enregistrer_sous if maj else self.enregistrer,
                       "p": self.imprimer, "w": self.fermer_document, "f": self.focus_recherche,
                       "h": self.rechercher_remplacer,
                       "z": self.retablir if maj else self.annuler, "y": self.retablir, "a": self.tout_selectionner,
                       "plus": lambda: self.zoomer(1.2), "equal": lambda: self.zoomer(1.2),
                       "kp_add": lambda: self.zoomer(1.2), "minus": lambda: self.zoomer(1 / 1.2),
                       "kp_subtract": lambda: self.zoomer(1 / 1.2), "0": lambda: self.ajuster("largeur")}
        else:
            actions = {"f3": lambda: self.aller_resultat(-1 if maj else 1), "f5": self.presentation}
            if not saisie:
                actions.update({"prior": lambda: self.page_voisine(-1), "next": lambda: self.page_voisine(1),
                                "home": lambda: self.aller_page(0), "end": lambda: self.aller_page(10 ** 9),
                                "up": lambda: self._defiler_unites(-3), "down": lambda: self._defiler_unites(3),
                                "left": lambda: self.page_voisine(-1), "right": lambda: self.page_voisine(1),
                                "escape": self.echap, "backspace": self.revenir})
        action = actions.get(touche)
        if action is None:
            return None
        action()
        return "break"

    def raccourci_copier(self):
        focus = self._focus()
        if isinstance(focus, (tk.Entry, ttk.Entry, tk.Text)) or not self.selection:
            return None
        self.copier()
        return "break"

    def echap(self):
        self.effacer_selection()
        if self.outil != "lire":
            self.choisir_outil("lire")

    def focus_recherche(self):
        self.champ_recherche.focus_set()
        self.champ_recherche.select_range(0, "end")
        if self.selection and not self.recherche.get():
            self.recherche.set(self.texte_selection()[:60])

    # ------------------------------------------------------------ ouverture / enregistrement

    def ouvrir_depot(self, chemins):
        if any(Path(c).suffix.lower() == ".json" for c in chemins):
            return self.app.ajouter_remise(chemins)  # documents anonymisés + clé : retour aux vrais noms
        for c in chemins:
            if Path(c).is_file():
                self.ouvrir(c)

    def choisir(self):
        dossier = None
        if self.pdf is not None:
            dossier = str(self.pdf.chemin.parent)
        import conversion_pdf
        for f in filedialog.askopenfilenames(parent=self, title="Ouvrir un ou plusieurs documents (convertis en PDF "
                                             "si besoin)", initialdir=dossier,
                                             filetypes=conversion_pdf.TYPES_FICHIERS):
            self.ouvrir(f)

    def confirmer_abandon(self, document=None):
        document = document or self.pdf
        if document is not None and document.modifie and getattr(document, "converti_depuis", None):
            return messagebox.askyesno("Lecteur PDF", f"« {document.converti_depuis.name} » a été converti en PDF "
                                                      "mais ce PDF n'est pas enregistré. Le fermer quand même ?",
                                       parent=self)
        if document is not None and getattr(document, "temporaire", False):
            return messagebox.askyesno("Lecteur PDF", f"« {document.titre}.pdf » est un nouveau PDF qui n’est pas "
                                                      "encore enregistré. Le fermer quand même ?", parent=self)
        if document is not None and document.modifie:
            return messagebox.askyesno("Lecteur PDF", f"« {document.chemin.name} » a des modifications non "
                                                      "enregistrées. Les abandonner ?", parent=self)
        return True

    def ouvrir(self, chemin):
        """Ouvre un PDF de plus (ou affiche celui-ci s'il est déjà ouvert), à la page où on l'avait laissé."""
        chemin = Path(chemin)
        for d in self.documents:
            if d.chemin.resolve() == chemin.resolve() or getattr(d, "converti_depuis", None) == chemin.resolve():
                return self.activer(d)
        import conversion_pdf
        if not conversion_pdf.est_pdf(chemin):
            return self.convertir_puis_ouvrir(chemin)
        try:
            document = E.DocumentPDF(chemin)
        except E.MotDePasseRequis:
            document = self.demander_mot_de_passe(chemin)
            if document is None:
                return
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Impossible d’ouvrir « {chemin.name} » : {e}", parent=self)
            return
        self.documents.append(document)
        if self.tout_replier.get():
            self.replies.add(id(document))
        self.ajouter_recent(document.chemin)
        position = (self.app.reglages.get("pdf_positions") or {}).get(str(document.chemin.resolve()))
        page = position.get("page", 0) if isinstance(position, dict) else 0
        self.activer(document, page if 0 <= page < len(document) else 0)
        if page:
            self.statut(f"{document.chemin.name} : {len(document)} page(s) — rouvert à la page {page + 1}, "
                        "là où vous l’aviez laissé.")

    def convertir_puis_ouvrir(self, chemin):
        """Un fichier qui n'est pas un PDF (Word, Excel, image, texte…) est converti en PDF (dans un dossier
        temporaire, sans bloquer la fenêtre) puis ouvert ; « Enregistrer » proposera de l'enregistrer en PDF."""
        import threading
        import conversion_pdf
        chemin = Path(chemin).resolve()
        if chemin in self._conversions:
            return
        self._conversions.add(chemin)
        resultat = {}

        def travail():
            try:
                resultat["pdf"] = conversion_pdf.convertir(chemin)
            except Exception as e:  # noqa: BLE001
                resultat["erreur"] = e

        threading.Thread(target=travail, daemon=True).start()
        self.statut(f"Conversion de « {chemin.name} » en PDF…")
        try:
            self.configure(cursor="watch")
        except tk.TclError:
            pass

        def attendre():
            if not resultat:
                return self.app.racine.after(100, attendre)
            self._conversions.discard(chemin)
            lp = self
            try:
                self.configure(cursor="")
            except tk.TclError:  # lecteur reconstruit pendant la conversion (thème changé…) : le nouveau prend la suite
                lp = getattr(self.app, "lecteur_pdf", None)
                if lp is None or lp is self:
                    return
            lp.ouvrir_converti(chemin, resultat)

        self.app.racine.after(100, attendre)

    def ouvrir_converti(self, chemin, resultat):
        """Ouvre le PDF issu d'une conversion (ou dit pourquoi elle a échoué)."""
        if "erreur" in resultat:
            messagebox.showerror("Lecteur PDF", f"Impossible de convertir « {chemin.name} » en PDF.\n\n"
                                                f"{resultat['erreur']}", parent=self)
            self.statut(f"Conversion de « {chemin.name} » impossible.")
            return
        pdf = Path(resultat["pdf"])
        try:
            document = E.DocumentPDF(pdf)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Impossible d’ouvrir la conversion de « {chemin.name} » : {e}",
                                 parent=self)
            return
        document.converti_depuis = chemin
        document.modifie = True  # pas encore enregistré nulle part : on le proposera à la fermeture
        self.documents.append(document)
        if self.tout_replier.get():
            self.replies.add(id(document))
        self.activer(document, 0)
        self.statut(f"« {chemin.name} » converti en PDF ({len(document)} page(s)). "
                    "« Enregistrer » pour garder ce PDF.")

    def demander_mot_de_passe(self, chemin):
        from tkinter import simpledialog
        message = f"« {chemin.name} » est protégé par un mot de passe.\nMot de passe :"
        for _essai in range(3):
            mot = simpledialog.askstring("PDF protégé", message, show="•", parent=self)
            if not mot:
                return None
            try:
                return E.DocumentPDF(chemin, mot)
            except E.MotDePasseRequis:
                message = f"Mot de passe incorrect pour « {chemin.name} ». Réessayez :"
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Impossible d’ouvrir « {chemin.name} » : {e}", parent=self)
                return None
        return None

    def activer(self, document, page=0):
        self.valider_sur_place()
        if document is not self.pdf:
            self.memoriser()
            self.app.document_pdf = document
            self.apres_ouverture()
        self.montrer(page)
        self.dessiner_vignettes()
        self.app.document_choisi(document, page)  # « Anonymiser » affiché : même document dans la relecture

    @staticmethod
    def original(document):
        """Fichier d'origine d'un document ouvert (le Word, l'Excel… pour un document converti en PDF)."""
        return Path(getattr(document, "converti_depuis", None) or document.chemin).resolve()

    def apres_ouverture(self):
        self.images.clear()
        self._infos.clear()
        self.resultats, self.rang = [], -1
        self.survol = None
        self.selection = []
        self.historique = []
        self.toile.yview_moveto(0)
        self.mise_en_page()
        self.rafraichir_panneau()
        if self.pdf is not None:
            self.statut(f"{self.pdf.titre} : {len(self.pdf)} page(s). {AIDE_OUTILS[self.outil]}")

    def fermer_document(self, document=None):
        document = document or self.pdf
        if document is None or not self.confirmer_abandon(document):
            return
        if document is self.pdf:
            self.memoriser()
        rang = self.documents.index(document)
        self.documents.remove(document)
        self.oublier_rendus(document)
        document.fermer()
        if getattr(document, "converti_depuis", None) or getattr(document, "temporaire", False):
            import conversion_pdf
            conversion_pdf.nettoyer(document.chemin)
        if document is self.pdf:
            self.app.document_pdf = self.documents[min(rang, len(self.documents) - 1)] if self.documents else None
            self.apres_ouverture()
        self.dessiner_vignettes()

    def enregistrer(self, document=None):
        self.valider_sur_place()
        document = document or self.pdf
        if document is None:
            return
        if getattr(document, "converti_depuis", None) or getattr(document, "temporaire", False):
            return self.enregistrer_sous(document)  # conversion, PDF combiné ou fractionné : choisir où
        if getattr(document, "nom", None) and document.nom != document.chemin.stem:
            return self.enregistrer_renomme(document)
        try:
            document.enregistrer()
            self.statut(f"✓ Enregistré : {document.chemin.name}")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Enregistrement impossible ({e}). Le fichier est peut-être ouvert "
                                                "dans un autre logiciel : utilisez « Enregistrer sous ».", parent=self)
        self.oublier_rendus(document)
        self.mise_en_page()

    def enregistrer_sous(self, document=None):
        self.valider_sur_place()
        document = document or self.pdf
        if document is None:
            return
        origine = getattr(document, "converti_depuis", None)
        nom = getattr(document, "nom", None) or (origine.stem if origine else document.chemin.stem + "_modifie")
        f = filedialog.asksaveasfilename(parent=self, title="Enregistrer le PDF sous", defaultextension=".pdf",
                                         initialfile=nom + ".pdf", initialdir=str(self.dossier_de(document)),
                                         filetypes=[("PDF", "*.pdf")])
        if f:
            self.enregistrer_vers(document, Path(f))

    def dossier_de(self, document):
        """Dossier proposé pour enregistrer : celui du fichier, ou de l'original (conversion, PDF combiné…)."""
        origine = getattr(document, "converti_depuis", None) or getattr(document, "dossier", None)
        return Path(origine).parent if getattr(document, "converti_depuis", None) else Path(
            origine or document.chemin.parent)

    def enregistrer_vers(self, document, cible):
        """Enregistre le document dans le fichier cible ; un nouveau PDF (conversion, combiné, fractionné) devient
        ce fichier."""
        ancien = Path(document.chemin)
        nouveau = getattr(document, "converti_depuis", None) or getattr(document, "temporaire", False)
        try:
            document.enregistrer(cible)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Enregistrement impossible : {e}", parent=self)
            return False
        document.nom = None  # le nom est désormais celui du fichier
        if nouveau:
            document.converti_depuis, document.temporaire = None, False
            if getattr(document, "dossier", None):
                document.dossier = None
            self.app.document_renomme(ancien, document.chemin)
            import conversion_pdf
            conversion_pdf.nettoyer(ancien)
        self.ajouter_recent(document.chemin)
        self.statut(f"✓ Enregistré : {Path(cible).name}")
        self.mise_en_page()
        return True

    def enregistrer_renomme(self, document):
        """Document renommé alors que son fichier était utilisé ailleurs : enregistré sous son nouveau nom
        (l'ancien fichier est retiré s'il est libre)."""
        ancien = Path(document.chemin)
        cible = ancien.with_name(document.nom + ".pdf")
        if cible.exists() and not messagebox.askyesno(
                "Lecteur PDF", f"« {cible.name} » existe déjà dans ce dossier. Le remplacer ?", parent=self):
            return self.enregistrer_sous(document)
        if not self.enregistrer_vers(document, cible):
            return
        try:
            ancien.unlink()
            self.app.document_renomme(ancien, cible)
            self.statut(f"✓ Enregistré et renommé : {cible.name}")
        except OSError:
            self.statut(f"✓ Enregistré sous {cible.name} (« {ancien.name} », encore utilisé, est resté en place)")

    def enregistrer_tout(self):
        """Enregistre tous les documents modifiés ; les nouveaux PDF (combinés, fractionnés, convertis) vont,
        sous leur nom, dans un dossier choisi une seule fois."""
        nouveaux = [d for d in self.documents if getattr(d, "converti_depuis", None) or getattr(d, "temporaire", False)]
        modifies = [d for d in self.documents if d.modifie and d not in nouveaux]
        if not nouveaux and not modifies:
            self.statut("Rien à enregistrer : aucun document modifié.")
            return
        if nouveaux:
            dossier = filedialog.askdirectory(parent=self, mustexist=False, initialdir=str(self.dossier_de(nouveaux[0])),
                                              title=f"Dossier où enregistrer les {len(nouveaux)} nouveau(x) PDF")
            if not dossier:
                return
            dossier = Path(dossier)
            dossier.mkdir(parents=True, exist_ok=True)
            for d in nouveaux:
                self.enregistrer_vers(d, fichier_libre(dossier, d.titre))
        for d in modifies:
            self.enregistrer(d)
        self.dessiner_vignettes()
        self.statut(f"✓ {len(nouveaux) + len(modifies)} document(s) enregistré(s)"
                    + (f" — nouveaux PDF dans « {dossier} »" if nouveaux else ""))

    def imprimer(self):
        """Impression de ce qui est affiché (modifications comprises, même non enregistrées)."""
        if self.pdf is None:
            return
        import systeme_pdf
        if sys.platform == "win32":
            try:
                message = systeme_pdf.imprimer(self.pdf.doc, self, self.pdf.chemin.name)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Impression impossible : {e}", parent=self)
                return
            if message:
                self.statut(f"🖨 {message}")
            return
        self.fenetre_impression()

    def fenetre_impression(self):
        """Mac / Linux : imprimante, pages et nombre de copies, puis envoi à lp."""
        import systeme_pdf
        th = self.th
        imprimantes = systeme_pdf.imprimantes_lp()
        f, i = self._fenetre("Imprimer")
        tk.Label(i, text=f"Imprimer « {self.pdf.chemin.name} »", bg=th.carte, fg=th.texte, font=th.f(12, "bold"),
                 anchor="w").pack(fill="x", pady=(0, px(8)))
        ligne = tk.Frame(i, bg=th.carte)
        ligne.pack(fill="x", pady=px(3))
        tk.Label(ligne, text="Imprimante :", width=12, anchor="w", bg=th.carte, fg=th.texte, font=th.f(10)).pack(
            side="left")
        noms = [n for n, _d in imprimantes]
        imprimante = tk.StringVar(value=next((n for n, d in imprimantes if d), noms[0] if noms else ""))
        if noms:
            ttk.Combobox(ligne, textvariable=imprimante, values=noms, state="readonly", width=34).pack(side="left")
        else:
            tk.Label(ligne, text="imprimante par défaut du système", bg=th.carte, fg=th.discret,
                     font=th.f(10)).pack(side="left")
        choix = tk.StringVar(value="toutes")
        champ_pages = tk.StringVar(value="")
        for valeur, libelle in (("toutes", f"Toutes les pages ({len(self.pdf)})"),
                                ("courante", f"Page affichée ({self.page_courante() + 1})"), ("liste", "Pages :")):
            l2 = tk.Frame(i, bg=th.carte)
            l2.pack(fill="x")
            tk.Radiobutton(l2, text=libelle, value=valeur, variable=choix, bg=th.carte, fg=th.texte,
                           selectcolor=th.carte_haute, activebackground=th.carte, font=th.f(10)).pack(side="left")
            if valeur == "liste":
                e = tk.Entry(l2, textvariable=champ_pages, width=14, bg=th.carte_haute, fg=th.texte, relief="flat")
                e.pack(side="left", padx=px(4))
                e.bind("<FocusIn>", lambda ev: choix.set("liste"))
                tk.Label(l2, text="ex. 1-3, 5", bg=th.carte, fg=th.discret, font=th.f(9)).pack(side="left")
        l3 = tk.Frame(i, bg=th.carte)
        l3.pack(fill="x", pady=(px(6), 0))
        tk.Label(l3, text="Copies :", width=12, anchor="w", bg=th.carte, fg=th.texte, font=th.f(10)).pack(side="left")
        copies = tk.Spinbox(l3, from_=1, to=99, width=4, bg=th.carte_haute, fg=th.texte, relief="flat")
        copies.pack(side="left")

        def valider():
            pages = {"toutes": None, "courante": str(self.page_courante() + 1),
                     "liste": champ_pages.get().replace(" ", "") or None}[choix.get()]
            try:
                nombre = max(1, int(copies.get()))
            except ValueError:
                nombre = 1
            f.destroy()
            try:
                message = systeme_pdf.imprimer_lp(self.pdf.doc, imprimante.get() or None, pages, nombre,
                                                  self.pdf.chemin.name)
                self.statut(f"🖨 {message}")
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Impression impossible : {e}", parent=self)
        self._boutons_fenetre(f, i, "Imprimer", valider)

    def anonymiser(self):
        """Affiche l'anonymisation des documents ouverts (même fenêtre, groupe « Anonymiser »)."""
        self.app.entrer_anonymisation()

    # ------------------------------------------------------------ réglages gardés (récents, positions, affichage)

    def _sauver_reglages(self):
        try:
            theme.enregistrer(self.app.reglages)
        except Exception:  # noqa: BLE001
            pass

    def ajouter_recent(self, chemin):
        if Path(chemin).parent.name.startswith("anonymiseur_conversion_"):
            return
        chemin = str(Path(chemin).resolve())
        recents = [c for c in self.app.reglages.get("pdf_recents", []) if c != chemin]
        self.app.reglages["pdf_recents"] = [chemin] + recents[:11]
        self._sauver_reglages()

    def memoriser(self, enregistrer=True):
        """Page affichée du PDF actif : il sera rouvert au même endroit."""
        if self.pdf is None or not self.positions or getattr(self.pdf, "converti_depuis", None):
            return
        positions = self.app.reglages.setdefault("pdf_positions", {})
        cle = str(self.pdf.chemin.resolve())
        positions.pop(cle, None)
        positions[cle] = {"page": self.page_courante()}
        while len(positions) > 300:
            positions.pop(next(iter(positions)))
        if enregistrer:
            self._sauver_reglages()

    def memoriser_vue(self):
        self.app.reglages["pdf_vue"] = {"ajustement": self.ajustement.get(), "double": self.double.get(),
                                        "nuit": self.nuit.get(), "epaisseur": self.epaisseur,
                                        "couleurs": {k: list(v) for k, v in self.couleurs.items()}}
        self._sauver_reglages()

    # ------------------------------------------------------------ lecteur PDF par défaut

    def verifier_lecteur_par_defaut(self):
        import systeme_pdf
        if getattr(sys, "frozen", False) and systeme_pdf.est_lecteur_par_defaut() is False:
            self.statut("Astuce : « Lecteur PDF par défaut » (colonne de gauche, Document) ouvre tous vos PDF ici.")

    def devenir_lecteur_par_defaut(self):
        import systeme_pdf
        try:
            message = systeme_pdf.devenir_lecteur_par_defaut(self.pdf.chemin if self.pdf is not None else None)
        except Exception as e:  # noqa: BLE001
            message = f"Impossible : {e}"
        messagebox.showinfo("Lecteur PDF par défaut", message, parent=self)

    # ------------------------------------------------------------ pages (organiser)

    def page_courante(self):
        haut = self.toile.canvasy(self.toile.winfo_height() / 3)
        for i, (y0, y1, _, _) in enumerate(self.positions):
            if y0 <= haut <= y1 + px(18):
                return i
        if self.positions and haut > self.positions[-1][1]:
            return len(self.positions) - 1
        return 0

    def oublier_rendus(self, document, page=None):
        cle = id(document)
        self.images = {k: v for k, v in self.images.items() if k[0] != cle or (page is not None and k[1] != page)}
        self.vignettes = {k: v for k, v in self.vignettes.items()
                          if k[0] != cle or (page is not None and k[1] != page)}
        self._infos = {k: v for k, v in self._infos.items() if k[0] != cle}

    def apres_modification(self, document=None, page=None, message=None):
        document = document or self.pdf
        self.oublier_rendus(document, page)
        if page is None:
            document.oublier()
        self.survol = None
        self.selection = []
        self.mise_en_page()
        self.rafraichir_panneau()
        if message:
            self.statut(message + (" (pensez à enregistrer)" if document.modifie else ""))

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

    def decaler_suite(self, n, y):
        try:
            self.pdf.decaler_suite(n, y)
        except ValueError as e:
            self.statut(f"✗ {e}")
            return
        self.apres_modification(message=f"Suite de la page {n + 1} décalée sur une nouvelle page {n + 2} (même format, "
                                        "en-tête et pied gardés) — l’outil « Ajouter du texte » permet d’écrire dans le blanc")

    def demander_pages(self, titre, info):
        from tkinter import simpledialog
        choix = simpledialog.askstring(titre, info, parent=self)
        if not choix:
            return None
        pages = []
        try:
            for morceau in choix.replace(" ", "").split(","):
                a, _, b = morceau.partition("-")
                pages += list(range(int(a) - 1, int(b or a)))
        except ValueError:
            self.statut("Pages non comprises : écrivez par exemple 1-3, 5")
            return None
        return [p for p in pages if 0 <= p < len(self.pdf)]

    def extraire(self):
        if self.pdf is None:
            return
        pages = self.demander_pages("Extraire des pages", "Pages à extraire (ex. 1-3, 5) :")
        if not pages:
            return
        f = filedialog.asksaveasfilename(parent=self, title="Enregistrer les pages extraites",
                                         defaultextension=".pdf", initialdir=str(self.pdf.chemin.parent),
                                         initialfile=self.pdf.titre + "_extrait.pdf", filetypes=[("PDF", "*.pdf")])
        if f:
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

                def fini():
                    self.oublier_rendus(pdf)
                    pdf.oublier()
                    self.mise_en_page()
                    self.statut(f"✓ {n} page(s) scannée(s) rendue(s) cherchables : texte sélectionnable et recherche "
                                "possibles (pensez à enregistrer)." if n else
                                "Aucune page scannée : le texte est déjà sélectionnable.")
                self.after(0, fini)
            except Exception as e:  # noqa: BLE001
                message = f"✗ OCR impossible : {e}"
                self.after(0, lambda: self.statut(message))
        threading.Thread(target=travail, daemon=True).start()

    # ------------------------------------------------------------ document : propriétés, copies, images

    def _fenetre(self, titre):
        th = self.th
        f = tk.Toplevel(self)
        f.title(titre)
        f.configure(bg=th.fond)
        f.transient(self.winfo_toplevel())
        carte = Carte(f, th, marge=10)
        carte.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        f.bind("<Escape>", lambda e: f.destroy())
        return f, carte.interieur

    def _boutons_fenetre(self, f, i, libelle, valider):
        th = self.th
        boutons = tk.Frame(i, bg=th.carte)
        boutons.pack(fill="x", pady=(px(12), 0))
        Bouton(boutons, th, libelle, valider, "plein").pack(side="right")
        Bouton(boutons, th, "Annuler", f.destroy, "fantome").pack(side="right", padx=(0, px(6)))
        f.bind("<Return>", lambda e: valider())
        f.update_idletasks()
        f.geometry(f"+{self.winfo_rootx() + px(200)}+{self.winfo_rooty() + px(120)}")
        try:
            f.grab_set()
        except tk.TclError:
            pass

    def fenetre_proprietes(self):
        if self.pdf is None:
            return
        th = self.th
        p = self.pdf.proprietes()
        f, i = self._fenetre("Propriétés du document")
        tk.Label(i, text=Path(p["fichier"]).name, bg=th.carte, fg=th.texte, font=th.f(12, "bold"), anchor="w").pack(
            fill="x", pady=(0, px(8)))
        grille = tk.Frame(i, bg=th.carte)
        grille.pack(fill="x")
        infos = [("Emplacement", str(Path(p["fichier"]).parent)), ("Taille", taille_lisible(p["taille"])),
                 ("Pages", f"{p['pages']} (format {p['format_page']})"), ("Version", p["version"] or "—"),
                 ("Créé avec", p["createur"] or "—"), ("Produit par", p["producteur"] or "—"),
                 ("Création", date_pdf(p["creation"])), ("Modification", date_pdf(p["modification"])),
                 ("Protection", "mot de passe" if p["protege"] else "aucune"),
                 ("Formulaire", "oui" if p["formulaire"] else "non"), ("Signets", str(p["signets"]))]
        for k, (nom, valeur) in enumerate(infos):
            tk.Label(grille, text=nom, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w").grid(
                row=k, column=0, sticky="w", padx=(0, px(10)))
            tk.Label(grille, text=valeur, bg=th.carte, fg=th.texte, font=th.f(9), anchor="w", wraplength=px(420),
                     justify="left").grid(row=k, column=1, sticky="w")
        champs = {}
        for k, (cle, nom) in enumerate((("titre", "Titre"), ("auteur", "Auteur"), ("sujet", "Sujet"),
                                        ("mots_cles", "Mots-clés")), start=len(infos)):
            tk.Label(grille, text=nom, bg=th.carte, fg=th.texte, font=th.f(10), anchor="w").grid(
                row=k, column=0, sticky="w", pady=(px(6) if k == len(infos) else 0, 0))
            v = tk.StringVar(value=p[cle])
            tk.Entry(grille, textvariable=v, width=44, bg=th.carte_haute, fg=th.texte, relief="flat",
                     insertbackground=th.texte).grid(row=k, column=1, sticky="we", pady=px(2))
            champs[cle] = (v, p[cle])

        def valider():
            changes = {cle: v.get() for cle, (v, avant) in champs.items() if v.get() != avant}
            f.destroy()
            if changes:
                self.pdf.changer_proprietes(**changes)
                self.apres_modification(page=-1, message="✓ Propriétés modifiées")
        self._boutons_fenetre(f, i, "Valider", valider)

    # ------------------------------------------------------------ remplacer, numéroter, aligner, comparer, gommer

    def _champ(self, parent, variable, largeur=34):
        th = self.th
        return tk.Entry(parent, textvariable=variable, width=largeur, bg=th.carte_haute, fg=th.texte, relief="flat",
                        insertbackground=th.texte, font=th.f(10), highlightthickness=1,
                        highlightbackground=th.bordure, highlightcolor=th.accent)

    def _case(self, parent, texte, variable):
        th = self.th
        return tk.Checkbutton(parent, text=texte, variable=variable, bg=th.carte, fg=th.texte,
                              selectcolor=th.carte_haute, activebackground=th.carte, font=th.f(9), bd=0,
                              highlightthickness=0, anchor="w")

    def rechercher_remplacer(self, cherche=None):
        """Remplace un texte dans tout le document, chaque ligne gardant sa police (une seule étape à annuler)."""
        if self.pdf is None:
            return
        th = self.th
        f, i = self._fenetre("Rechercher et remplacer")
        tk.Label(i, text="Rechercher et remplacer dans tout le document", bg=th.carte, fg=th.texte,
                 font=th.f(12, "bold"), anchor="w").pack(fill="x")
        tk.Label(i, text="Chaque ligne modifiée garde sa police, sa taille et sa couleur. Pages scannées : seulement "
                         "celles déjà lues par OCR.", bg=th.carte, fg=th.discret, font=th.f(9), anchor="w",
                 justify="left", wraplength=px(440)).pack(fill="x", pady=(0, px(8)))
        grille = tk.Frame(i, bg=th.carte)
        grille.pack(fill="x")
        v_cherche = tk.StringVar(value=cherche if cherche is not None else self.recherche.get())
        v_remplace = tk.StringVar()
        casse = tk.BooleanVar(value=False)
        for k, (libelle, v) in enumerate((("Rechercher :", v_cherche), ("Remplacer par :", v_remplace))):
            tk.Label(grille, text=libelle, bg=th.carte, fg=th.texte, font=th.f(10), anchor="w").grid(
                row=k, column=0, sticky="w", padx=(0, px(8)), pady=px(2))
            champ = self._champ(grille, v)
            champ.grid(row=k, column=1, sticky="we", pady=px(2), ipady=px(3))
            if k == 0:
                champ.focus_set()
        self._case(i, "Respecter les majuscules", casse).pack(fill="x", pady=(px(6), 0))
        compte = tk.Label(i, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w")
        compte.pack(fill="x", pady=(px(4), 0))

        def compter(*_a):
            try:
                n = len(self.pdf.occurrences(v_cherche.get(), casse.get()))
            except Exception:  # noqa: BLE001
                n = 0
            compte.configure(text=f"{n} ligne(s) contiennent ce texte" if v_cherche.get() else "")
        v_cherche.trace_add("write", compter)
        casse.trace_add("write", compter)
        compter()

        def valider():
            if not v_cherche.get():
                return
            f.destroy()
            self.configure(cursor="watch")
            self.update_idletasks()
            try:
                total, non_lues = self.pdf.remplacer_partout(v_cherche.get(), v_remplace.get(), casse.get())
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Rechercher et remplacer", f"Remplacement impossible : {e}", parent=self)
                return
            finally:
                self.configure(cursor="")
            reste = f" ; {non_lues} page(s) scannée(s) pas encore lue(s) par OCR" if non_lues else ""
            self.apres_modification(page=None, message=f"✓ {total} remplacement(s){reste} — {CMD}Z pour tout annuler")
        self._boutons_fenetre(f, i, "Tout remplacer", valider)
        self._remplacement = {"fenetre": f, "cherche": v_cherche, "remplace": v_remplace, "valider": valider,
                              "compte": compte}  # pour l'autotest

    def numeroter_pages(self):
        """Tampon sur chaque page : numéro de page, de pièce, date, au choix (bas ou haut, gauche à droite)."""
        if self.pdf is None:
            return
        th = self.th
        f, i = self._fenetre("Numéroter les pages")
        tk.Label(i, text="Numéroter les pages / tamponner une pièce", bg=th.carte, fg=th.texte,
                 font=th.f(12, "bold"), anchor="w").pack(fill="x")
        tk.Label(i, text="{page}, {total}, {piece} et {date} sont remplacés sur chaque page.", bg=th.carte,
                 fg=th.discret, font=th.f(9), anchor="w").pack(fill="x", pady=(0, px(8)))
        grille = tk.Frame(i, bg=th.carte)
        grille.pack(fill="x")
        modeles = ["Page {page}/{total}", "Pièce n°{piece} - page {page}/{total}", "{page}", "- {page} -",
                   "Pièce n°{piece}", "Copie du {date} - page {page}/{total}"]
        v_modele = tk.StringVar(value=modeles[1])
        v_piece = tk.StringVar(value="1")
        v_debut = tk.StringVar(value="1")
        v_position = tk.StringVar(value="bas droite")
        v_pages = tk.StringVar(value="")
        lignes = (("Texte :", ttk.Combobox(grille, textvariable=v_modele, values=modeles, width=36)),
                  ("N° de pièce :", self._champ(grille, v_piece, 8)),
                  ("Première page numérotée :", self._champ(grille, v_debut, 8)),
                  ("Position :", ttk.Combobox(grille, textvariable=v_position, values=list(E.POSITIONS_TAMPON),
                                              state="readonly", width=16)),
                  ("Pages (vide = toutes) :", self._champ(grille, v_pages, 16)))
        for k, (libelle, champ) in enumerate(lignes):
            tk.Label(grille, text=libelle, bg=th.carte, fg=th.texte, font=th.f(10), anchor="w").grid(
                row=k, column=0, sticky="w", padx=(0, px(8)), pady=px(2))
            champ.grid(row=k, column=1, sticky="w", pady=px(2), ipady=px(2))
        apercu = tk.Label(i, bg=th.carte, fg=th.accent, font=th.f(10, "bold"), anchor="w")
        apercu.pack(fill="x", pady=(px(8), 0))

        def texte_modele():
            return v_modele.get().replace("{piece}", v_piece.get().strip())

        def montrer(*_a):
            try:
                apercu.configure(text="Aperçu : " + texte_modele().format(page=1, total=len(self.pdf), piece="",
                                                                           date="15/12/2026"))
            except (KeyError, ValueError, IndexError):
                apercu.configure(text="Modèle à corriger (accolades)")
        for v in (v_modele, v_piece):
            v.trace_add("write", montrer)
        montrer()

        def valider():
            try:
                pages = sorted({p - 1 for p in E.pages_tapees(v_pages.get()) if 1 <= p <= len(self.pdf)}) \
                    if v_pages.get().strip() else None
                debut = int(v_debut.get() or 1)
                texte_modele().format(page=1, total=1, piece="", date="")
            except Exception as e:  # noqa: BLE001
                messagebox.showinfo("Numéroter les pages", f"Réglage à corriger : {e}", parent=f)
                return
            f.destroy()
            n = self.pdf.numeroter(texte_modele(), v_position.get(), debut, pages)
            self.apres_modification(page=None, message=f"✓ {n} page(s) tamponnée(s) — {CMD}Z pour annuler")
        self._boutons_fenetre(f, i, "Tamponner", valider)
        self._numerotation = {"fenetre": f, "modele": v_modele, "piece": v_piece, "position": v_position,
                              "valider": valider}  # pour l'autotest

    def fenetre_aligner(self, n=None):
        """Aligne (gauche, centre, droite, haut) ou répartit verticalement les blocs de texte choisis d'une page."""
        if self.pdf is None:
            return
        n = self.page_courante() if n is None else n
        th = self.th
        try:
            blocs = self.pdf.blocs(n)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Aligner des blocs", f"Blocs illisibles : {e}", parent=self)
            return
        if len(blocs) < 2:
            self.statut("Il faut au moins deux blocs de texte sur la page pour les aligner.")
            return
        f, i = self._fenetre("Aligner des blocs")
        tk.Label(i, text=f"Aligner des blocs  ·  page {n + 1}", bg=th.carte, fg=th.texte, font=th.f(12, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(i, text="Cochez les blocs, puis choisissez l’alignement. Puces, soulignements et fonds suivent "
                         "leur texte.", bg=th.carte, fg=th.discret, font=th.f(9), anchor="w", justify="left",
                 wraplength=px(440)).pack(fill="x", pady=(0, px(6)))
        cadre = tk.Frame(i, bg=th.carte)
        cadre.pack(fill="both", expand=True)
        toile = tk.Canvas(cadre, bg=th.carte, highlightthickness=0, height=px(220), width=px(440))
        defil = ttk.Scrollbar(cadre, command=toile.yview)
        toile.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        toile.pack(side="left", fill="both", expand=True)
        liste = tk.Frame(toile, bg=th.carte)
        toile.create_window(0, 0, window=liste, anchor="nw")
        choix = []
        for b in blocs:
            v = tk.BooleanVar(value=False)
            extrait = " ".join(b.texte.split())[:60]
            self._case(liste, f"{extrait}{'…' if len(b.texte) > 60 else ''}", v).pack(fill="x")
            choix.append((v, tuple(b.rect)))
        liste.bind("<Configure>", lambda e: toile.configure(scrollregion=toile.bbox("all")))
        tout = tk.BooleanVar(value=False)
        self._case(i, "Tout cocher", tout).pack(fill="x", pady=(px(4), 0))
        tout.trace_add("write", lambda *_a: [v.set(tout.get()) for v, _r in choix])
        boutons = tk.Frame(i, bg=th.carte)
        boutons.pack(fill="x", pady=(px(8), 0))

        def aligner(mode):
            rects = [r for v, r in choix if v.get()]
            if len(rects) < 2:
                messagebox.showinfo("Aligner des blocs", "Cochez au moins deux blocs.", parent=f)
                return
            f.destroy()
            try:
                bouges = self.pdf.aligner_blocs(n, rects, mode)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Aligner des blocs", f"Alignement impossible : {e}", parent=self)
                return
            self.apres_modification(page=n, message=f"✓ {bouges} bloc(s) déplacé(s) — {CMD}Z pour annuler")
        for texte, mode in (("⇤ À gauche", "gauche"), ("↔ Centrés", "centre"), ("⇥ À droite", "droite"),
                            ("⤒ En haut", "haut"), ("☰ Répartir", "repartir")):
            Bouton(boutons, th, texte, lambda m=mode: aligner(m), "neutre", petit=True).pack(side="left",
                                                                                          padx=(0, px(4)))
        Bouton(boutons, th, "Fermer", f.destroy, "fantome", petit=True).pack(side="right")
        f.update_idletasks()
        f.geometry(f"+{self.winfo_rootx() + px(200)}+{self.winfo_rooty() + px(120)}")
        self._alignement = {"fenetre": f, "choix": choix, "aligner": aligner}  # pour l'autotest

    def comparer_pdf(self, autre=None):
        """Compare le document affiché à un autre (ouvert ou choisi) : un PDF côte à côte, mots enlevés en rouge,
        ajoutés en vert, s'ouvre dans Liasse."""
        if self.pdf is None:
            return
        th = self.th
        autres = [d for d in self.documents if d is not self.pdf]
        if autre is None:
            f, i = self._fenetre("Comparer deux PDF")
            tk.Label(i, text=f"Comparer « {self.pdf.titre}.pdf » avec…", bg=th.carte, fg=th.texte,
                     font=th.f(12, "bold"), anchor="w").pack(fill="x", pady=(0, px(6)))
            liste = tk.Listbox(i, height=6, width=44, bg=th.carte_haute, fg=th.texte, relief="flat",
                               highlightthickness=1, highlightbackground=th.bordure, highlightcolor=th.accent,
                               selectbackground=th.accent_doux, selectforeground=th.texte, activestyle="none",
                               font=th.f(10), exportselection=False)
            liste.pack(fill="both", expand=True)
            for d in autres:
                liste.insert("end", f"{d.titre}.pdf   ·  {len(d)} p.")
            if autres:
                liste.selection_set(0)

            def fichier():
                c = filedialog.askopenfilename(parent=f, title="PDF à comparer", filetypes=[("PDF", "*.pdf")])
                if c:
                    f.destroy()
                    actuel = self.pdf
                    self.ouvrir(c)
                    d = next((d for d in self.documents if Path(d.chemin).resolve() == Path(c).resolve()), None)
                    if d is not None and d is not actuel:
                        self.activer(actuel, 0)
                        self.comparer_pdf(d)
            Bouton(i, th, "＋  Choisir un autre PDF…", fichier, "neutre", petit=True).pack(anchor="w",
                                                                                      pady=(px(6), 0))

            def valider():
                sel = liste.curselection()
                if not sel:
                    return
                f.destroy()
                self.comparer_pdf(autres[sel[0]])
            self._boutons_fenetre(f, i, "Comparer", valider)
            return
        import conversion_pdf
        sortie = conversion_pdf.dossier_temporaire() / E.nom_de_fichier(f"Comparaison {self.pdf.titre} - {autre.titre}.pdf")
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            enleves, ajoutes, pages = E.comparer(self.pdf, autre, sortie, self.pdf.titre, autre.titre)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Comparer deux PDF", f"Comparaison impossible : {e}", parent=self)
            return None
        finally:
            self.configure(cursor="")
        d = self.ouvrir_nouveau(sortie, sortie.stem, self.dossier_de(self.pdf))
        if not enleves and not ajoutes:
            self.statut("✓ Aucune différence de texte entre les deux documents.")
        else:
            self.statut(f"✓ {enleves} mot(s) enlevé(s) en rouge, {ajoutes} ajouté(s) en vert, sur "
                        f"{len(pages)} page(s) : " + ", ".join(str(p + 1) for p in pages[:12]))
        return d

    def gommer(self, n, rect):
        if rect[2] - rect[0] < 2 or rect[3] - rect[1] < 2:
            return
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            self.pdf.gommer(n, rect)
        except Exception as e:  # noqa: BLE001
            self.statut(f"Gomme : {e}")
            return
        finally:
            self.configure(cursor="")
        self.apres_modification(page=n, message=f"✓ Zone effacée, fond refait — {CMD}Z pour annuler")

    def _nom_sortie(self, titre, suffixe):
        return filedialog.asksaveasfilename(parent=self, title=titre, defaultextension=".pdf",
                                            initialdir=str(self.pdf.chemin.parent),
                                            initialfile=self.pdf.chemin.stem + suffixe, filetypes=[("PDF", "*.pdf")])

    def reduire(self):
        if self.pdf is None:
            return
        f = self._nom_sortie("Copie plus légère du PDF", "_reduit.pdf")
        if not f:
            return
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            avant, apres = self.pdf.copie_reduite(f)
            gain = max(0, 100 - apres * 100 // max(1, avant))
            self.statut(f"✓ {Path(f).name} : {taille_lisible(avant)} → {taille_lisible(apres)} (−{gain} %)")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Réduction impossible : {e}", parent=self)
        finally:
            self.configure(cursor="")

    def proteger(self):
        if self.pdf is None:
            return
        th = self.th
        f, i = self._fenetre("Protéger par mot de passe")
        tk.Label(i, text="Une copie protégée sera créée (chiffrement AES 256 bits) ; le PDF affiché ne change pas.",
                 bg=th.carte, fg=th.discret, font=th.f(9), wraplength=px(420), justify="left", anchor="w").pack(
            fill="x", pady=(0, px(8)))
        valeurs = []
        for libelle in ("Mot de passe :", "Confirmation :"):
            ligne = tk.Frame(i, bg=th.carte)
            ligne.pack(fill="x", pady=px(2))
            tk.Label(ligne, text=libelle, width=14, anchor="w", bg=th.carte, fg=th.texte, font=th.f(10)).pack(
                side="left")
            v = tk.StringVar()
            e = tk.Entry(ligne, textvariable=v, show="•", width=30, bg=th.carte_haute, fg=th.texte, relief="flat",
                         insertbackground=th.texte)
            e.pack(side="left")
            if not valeurs:
                e.focus_set()
            valeurs.append(v)
        impression, copie = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        for var, libelle in ((impression, "Autoriser l’impression"), (copie, "Autoriser la copie du texte")):
            tk.Checkbutton(i, text=libelle, variable=var, bg=th.carte, fg=th.texte, selectcolor=th.carte_haute,
                           activebackground=th.carte, font=th.f(10), anchor="w").pack(fill="x")

        def valider():
            mot, confirmation = valeurs[0].get(), valeurs[1].get()
            if not mot or mot != confirmation:
                messagebox.showwarning("Protéger", "Les deux mots de passe sont vides ou différents.", parent=f)
                return
            f.destroy()
            sortie = self._nom_sortie("Copie protégée du PDF", "_protege.pdf")
            if not sortie:
                return
            try:
                self.pdf.copie_protegee(sortie, mot, impression=impression.get(), copie=copie.get())
                self.statut(f"🔒 Copie protégée enregistrée : {Path(sortie).name}")
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Protection impossible : {e}", parent=self)
        self._boutons_fenetre(f, i, "Protéger", valider)

    def exporter_images(self, format_="png", page_seule=False):
        if self.pdf is None:
            return
        dossier = filedialog.askdirectory(parent=self, title="Dossier où enregistrer les images",
                                          initialdir=str(self.pdf.chemin.parent))
        if not dossier:
            return
        pages = [self.page_courante()] if page_seule else None
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            fichiers = self.pdf.exporter_images(dossier, pages, 150, format_)
            self.statut(f"✓ {len(fichiers)} image(s) enregistrée(s) dans {dossier}")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Export impossible : {e}", parent=self)
        finally:
            self.configure(cursor="")

    # ------------------------------------------------------------ annuler / rétablir

    def annuler(self):
        if self._sur_place is not None:  # Ctrl+Z hors du champ pendant la saisie : on abandonne la saisie
            return self.annuler_sur_place()
        if self.pdf is None or not self.pdf.peut_annuler():
            self.statut("Rien à annuler.")
            return
        self.pdf.annuler()
        self.apres_modification(message="↶ Dernière modification annulée")

    def retablir(self):
        if self.pdf is None or not self.pdf.peut_retablir():
            self.statut("Rien à rétablir.")
            return
        self.pdf.retablir()
        self.apres_modification(message="↷ Modification rétablie")

    def _etat_boutons(self):
        for bouton, actif in ((self.b_annuler, self.pdf is not None and self.pdf.peut_annuler()),
                              (self.b_retablir, self.pdf is not None and self.pdf.peut_retablir())):
            if bouton.actif != actif:
                bouton.activer(actif)

    # ------------------------------------------------------------ affichage

    def statut(self, texte):
        self.app.afficher_etat(texte)

    def mise_en_page(self):
        c = self.toile
        l = max(200, c.winfo_width())
        h = max(200, c.winfo_height())
        self._etat_boutons()
        if self.pdf is None:
            self.positions, self.largeurs = [], []
            c.configure(scrollregion=(0, 0, l, c.winfo_height()))
            self.titre.configure(text="Lecteur PDF")
            self.lib_pages.configure(text="/ 0")
            self.champ_page.delete(0, "end")
            self.dessiner()
            self.dessiner_vignettes()
            return
        rects = [p.rect for p in self.pdf.doc]
        pas = 2 if self.double.get() else 1
        rangees = [list(range(k, min(k + pas, len(rects)))) for k in range(0, len(rects), pas)]
        ecart = px(14)
        largeur_rangee = max((sum(rects[i].width for i in r) for r in rangees), default=595)
        hauteur_max = max((r.height for r in rects), default=842)
        mode = self.ajustement.get()
        if mode == "page":
            base = min((l - px(40) - ecart * (pas - 1)) / largeur_rangee, (h - px(36)) / hauteur_max)
        elif mode == "reel":
            base = self.winfo_fpixels("1i") / 72
        else:
            base = (l - px(40) - ecart * (pas - 1)) / largeur_rangee
        echelle = base * self.zoom
        self.positions, self.largeurs = [None] * len(rects), [0] * len(rects)
        y, plus_large = px(16), 0
        for r in rangees:
            total = sum(rects[i].width for i in r) * echelle + ecart * (len(r) - 1)
            plus_large = max(plus_large, total)
            x = max(px(20), (l - total) / 2)
            for i in r:
                self.positions[i] = (y, y + rects[i].height * echelle, x, echelle)
                self.largeurs[i] = rects[i].width * echelle
                x += self.largeurs[i] + ecart
            y += max(rects[i].height for i in r) * echelle + px(18)
        self.hauteur_totale = y
        c.configure(scrollregion=(0, 0, max(l, plus_large + px(40)), y))
        self.titre.configure(text=self.pdf.titre + ".pdf" + (" — modifié" if self.pdf.modifie else ""))
        self.lib_zoom.configure(text=f"{round(echelle / (self.winfo_fpixels('1i') / 72) * 100)} %")
        self.lib_pages.configure(text=f"/ {len(rects)}")
        self.dessiner()
        self.dessiner_vignettes()

    def pages_visibles(self):
        haut = self.toile.canvasy(0)
        bas = haut + self.toile.winfo_height()
        return [i for i, (y0, y1, _, _) in enumerate(self.positions) if y1 >= haut - 300 and y0 <= bas + 300]

    def rendu(self, n, echelle):
        nuit = self.nuit.get()
        cle = (id(self.pdf), n, round(echelle, 3), nuit)
        if cle not in self.images:
            import pymupdf
            from PIL import Image
            pix = self.pdf.doc[n].get_pixmap(matrix=pymupdf.Matrix(echelle, echelle), alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            if nuit:
                image = negatif_couleurs(image)
            self.images[cle] = theme.photo(image)
            if len(self.images) > 20:
                for k in list(self.images)[:6]:
                    self.images.pop(k, None)
        return self.images[cle]

    def dessiner(self):
        c = self.toile
        c.delete("all")
        if self.pdf is None:
            l, h = c.winfo_width(), c.winfo_height()
            c.create_text(l / 2, h / 2 - px(14), text="Ouvrez ou déposez ici des PDF (ou tout autre document)", fill=self.th.texte,
                          font=self.th.f(15, "bold"))
            c.create_text(l / 2, h / 2 + px(16), text="Lire, annoter, signer, organiser et couper les pages, rendre un "
                                                     "scan cherchable et modifier le texte en gardant la police "
                                                     "d’origine", fill=self.th.discret, font=self.th.f(10))
            return
        doc = self.pdf.doc
        ombre = theme.melange(self._fond_toile(), "#000000", 0.25)
        for i in self.pages_visibles():
            y0, y1, x0, e = self.positions[i]
            l = self.largeurs[i]
            c.create_rectangle(x0 + 3, y0 + 4, x0 + l + 3, y1 + 4, fill=ombre, outline="")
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
        if self._sur_place is not None:
            self.placer_sur_place()
        if self.outil in ("formulaire", "lire"):
            self.dessiner_noms_champs()
        self.dessiner_selection()
        self._dessiner_geste()
        self._numero_page()

    def _numero_page(self):
        if self._focus() is not self.champ_page and self.positions:
            self.champ_page.delete(0, "end")
            self.champ_page.insert(0, str(self.page_courante() + 1))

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
        self._dessiner_cadre((x0 + r.x0 * e - 3, y0 + r.y0 * e - 3, x0 + r.x1 * e + 3, y0 + r.y1 * e + 3), tag,
                             poignee=isinstance(ligne, E.Bloc))

    def _dessiner_cadre(self, cadre, tag, poignee=True):
        """Cadre pointillé d'un bloc ; le petit carré du coin bas-droit montre qu'on peut le tirer."""
        g, h, d, b = cadre
        self.toile.create_rectangle(g, h, d, b, outline=self.th.accent, width=2, dash=(4, 2), tags=tag)
        if poignee:
            t = px(4)
            self.toile.create_rectangle(d - t, b - t, d + t, b + t, fill=self.th.accent, outline="#ffffff",
                                        tags=tag)

    def _cadre_actif(self):
        """Cadre pointillé qu'on peut tirer : celui du texte en cours de saisie, sinon celui du bloc survolé."""
        if self._sur_place is not None and self._sur_place.get("cadre"):
            return self._sur_place["cadre"], None
        b = self.survol
        if isinstance(b, E.Bloc) and b.page < len(self.positions):
            y0, _, x0, e = self.positions[b.page]
            r = b.rect
            return (x0 + r.x0 * e - 3, y0 + r.y0 * e - 3, x0 + r.x1 * e + 3, y0 + r.y1 * e + 3), b
        return None, None

    def bord_du_cadre(self, cx, cy):
        """« coin » ou « bord » si le point (toile) est sur le bord droit ou le coin bas-droit du cadre pointillé."""
        cadre, _b = self._cadre_actif()
        if cadre is None:
            return None
        g, h, d, b = cadre
        marge = px(6)
        if abs(cx - d) <= marge and abs(cy - b) <= marge:
            return "coin"
        if abs(cx - d) <= marge and h - marge <= cy <= b + marge:
            return "bord"
        return None

    def _defiler(self, *args):
        self.toile.yview(*args)
        self.dessiner()

    def _defiler_unites(self, n):
        self.toile.yview_scroll(n, "units")
        self.dessiner()

    def molette(self, e):
        self.toile.yview_scroll(self._pas(e) * 3, "units")
        self.dessiner()

    def ancre(self):
        """(page, hauteur en points) en haut de la vue : on y revient après un changement de zoom."""
        haut = self.toile.canvasy(0)
        for i, (y0, y1, _x0, e) in enumerate(self.positions):
            if haut <= y1:
                return i, max(0.0, (haut - y0) / e)
        return 0, 0.0

    def aller_ancre(self, n, y):
        if n < len(self.positions):
            y0, _, _, e = self.positions[n]
            self.toile.yview_moveto(max(0, y0 + y * e) / max(1, self.hauteur_totale))
        self.dessiner()

    def zoomer(self, facteur):
        if self.positions:
            e = self.positions[0][3]
            facteur = min(max(facteur, 0.12 / e), 8.0 / e)  # entre 12 % et 800 % environ
        self.zoom *= facteur
        n, y = self.ancre()
        self.images.clear()
        self.mise_en_page()
        self.aller_ancre(n, y)

    def ajuster(self, mode):
        self.ajustement.set(mode)
        self.zoom = 1.0
        n, y = self.ancre()
        self.images.clear()
        self.mise_en_page()
        self.aller_ancre(n, y if mode != "page" else 0)
        self.memoriser_vue()

    def changer_vue(self):
        n, y = self.ancre()
        self.toile.configure(bg=self._fond_toile())
        self.images.clear()
        self.mise_en_page()
        self.aller_ancre(n, y)
        self.memoriser_vue()

    def montrer(self, n, y=0):
        if n < len(self.positions):
            y0, _, _, e = self.positions[n]
            self.toile.yview_moveto(max(0, y0 + y * e - px(60)) / max(1, self.hauteur_totale))
            self.dessiner()

    def aller_page(self, n):
        if self.pdf is None or not self.positions:
            return
        n = max(0, min(len(self.positions) - 1, n))
        y0 = self.positions[n][0]
        self.toile.yview_moveto(max(0, y0 - px(10)) / max(1, self.hauteur_totale))
        self.dessiner()
        self.dessiner_vignettes()

    def page_voisine(self, sens):
        if not self.positions:
            return
        n = self.page_courante()
        if self.double.get():
            n -= n % 2
            sens *= 2
        self.aller_page(n + sens)

    def page_tapee(self, evenement=None):
        try:
            n = int(self.champ_page.get().strip()) - 1
        except ValueError:
            n = self.page_courante()
        self.toile.focus_set()
        self.aller_page(n)

    def revenir(self):
        if self.historique:
            n, y = self.historique.pop()
            self.aller_ancre(n, y)
            self.statut("Retour à la page " + str(n + 1))

    def page_en(self, cx, cy, marge=0):
        """N° de la page sous ce point de la toile, ou None."""
        for i, (y0, y1, x0, _e) in enumerate(self.positions):
            if y0 - marge <= cy <= y1 + marge and x0 - marge <= cx <= x0 + self.largeurs[i] + marge:
                return i
        return None

    def point_page(self, ex, ey):
        """(page, x, y en points) sous la souris, ou None."""
        x, y = self.toile.canvasx(ex), self.toile.canvasy(ey)
        i = self.page_en(x, y)
        if i is None:
            return None
        y0, _y1, x0, e = self.positions[i]
        return i, (x - x0) / e, (y - y0) / e

    def vers_page(self, n, cx, cy):
        """Point de la toile ramené en points de la page n (dans ses bords)."""
        y0, y1, x0, e = self.positions[n]
        x = min(max(cx, x0), x0 + self.largeurs[n])
        y = min(max(cy, y0), y1)
        return (x - x0) / e, (y - y0) / e

    def point_proche(self, cx, cy):
        """(page, x, y) de la page la plus proche (pour une sélection qui sort d'une page)."""
        meilleure, distance = None, None
        for i, (y0, y1, x0, _e) in enumerate(self.positions):
            dx = max(x0 - cx, 0, cx - x0 - self.largeurs[i])
            dy = max(y0 - cy, 0, cy - y1)
            d = dx + dy * 2
            if distance is None or d < distance:
                meilleure, distance = i, d
        if meilleure is None:
            return None
        return (meilleure,) + self.vers_page(meilleure, cx, cy)

    def presentation(self):
        """Plein écran, une page à la fois (flèches, espace, clic ; Échap pour sortir)."""
        if self.pdf is None:
            return
        import pymupdf
        from PIL import Image
        f = tk.Toplevel(self)
        f.configure(bg="#000000")
        try:
            f.attributes("-fullscreen", True)
        except tk.TclError:
            f.geometry(f"{f.winfo_screenwidth()}x{f.winfo_screenheight()}+0+0")
        c = tk.Canvas(f, bg="#000000", highlightthickness=0, cursor="none")
        c.pack(fill="both", expand=True)
        etat = {"n": self.page_courante(), "image": None}
        doc = self.pdf.doc

        def afficher(evenement=None):
            l, h = c.winfo_width(), c.winfo_height()
            if l < 20:
                return f.after(50, afficher)
            c.delete("all")
            page = doc[etat["n"]]
            k = min(l / page.rect.width, h / page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(k, k), alpha=False)
            etat["image"] = theme.photo(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
            c.create_image(l / 2, h / 2, image=etat["image"], anchor="center")
            c.create_text(l - px(14), h - px(10), anchor="se", text=f"{etat['n'] + 1} / {len(doc)}",
                          fill="#666666", font=self.th.f(10))

        def aller(sens=None, page=None):
            etat["n"] = max(0, min(len(doc) - 1, etat["n"] + sens if page is None else page))
            afficher()
            return "break"

        def fin(evenement=None):
            n = etat["n"]
            f.destroy()
            self.aller_page(n)
            return "break"
        for touche in ("<Right>", "<Down>", "<Next>", "<space>", "<Return>"):
            f.bind(touche, lambda e: aller(1))
        for touche in ("<Left>", "<Up>", "<Prior>", "<BackSpace>"):
            f.bind(touche, lambda e: aller(-1))
        f.bind("<Home>", lambda e: aller(page=0))
        f.bind("<End>", lambda e: aller(page=len(doc) - 1))
        f.bind("<Escape>", fin)
        f.bind("<F5>", fin)
        c.bind("<Button-1>", lambda e: aller(1))
        c.bind("<Button-2>" if MAC else "<Button-3>", lambda e: aller(-1))
        c.bind("<Configure>", afficher)
        f.focus_force()
        self._presentation = f  # pour l'autotest
        return f

    # ------------------------------------------------------------ arborescence (PDF repliables + vignettes)

    def basculer_tout(self):
        if self.tout_replier.get():
            self.replies = {id(d) for d in self.documents}
        else:
            self.replies.clear()
        self.dessiner_vignettes()

    def choisir_panneau(self, panneau):
        self.panneau = panneau
        self.choix_panneau.choisir(panneau)
        for cadre in (self.cadre_pages, self.cadre_signets, self.cadre_commentaires):
            cadre.pack_forget()
        if panneau == "signets":
            self.cadre_signets.pack(fill="both", expand=True)
            self.remplir_signets()
        elif panneau == "commentaires":
            self.cadre_commentaires.pack(fill="both", expand=True)
            self.remplir_commentaires()
        else:
            self.cadre_pages.pack(fill="y", expand=True)
            self.dessiner_vignettes()

    def rafraichir_panneau(self):
        if self.panneau == "signets":
            self.remplir_signets()
        elif self.panneau == "commentaires":
            self.remplir_commentaires()

    def dessiner_vignettes(self):
        if self.panneau != "pages":
            return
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
            nom = d.titre + ".pdf"
            nom = nom if len(nom) <= 22 else nom[:20] + "…"
            c.create_text(px(8), y + h_tete / 2, anchor="w", font=th.f(9, "bold"), fill=th.texte,
                          text=f"{'▸' if replie else '▾'} {nom}{' •' if d.modifie else ''}")
            c.create_text(largeur_arbre - px(6), y + h_tete / 2, anchor="e", text="✕", fill=th.discret,
                          font=th.f(9))
            if self._renommage and self._renommage["document"] is d:  # nom en cours de modification
                c.create_window(px(18), y + 2, window=self._renommage["champ"], anchor="nw",
                                width=largeur_arbre - px(42), height=h_tete - 4)
            self.zones_arbre.append((y, y + h_tete, "tete", d, None))
            y += h_tete + px(6)
            if replie:
                continue
            for page in d.doc:
                e = largeur / page.rect.width
                h = page.rect.height * e
                if y + h >= haut - 200 and y <= bas + 200:  # seules les vignettes visibles sont dessinées
                    cle = (id(d), page.number, round(largeur))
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
            if x0 <= px(22) or id(d) in self.replies:  # la flèche (ou un PDF replié) : replier / déplier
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
            m.add_command(label=d.titre + ".pdf", state="disabled")
            m.add_separator()
            m.add_command(label="✎  Renommer…", command=lambda: self.renommer(d))
            m.add_command(label="Enregistrer", command=lambda: self.enregistrer(d))
            m.add_command(label="Enregistrer sous…", command=lambda: self.enregistrer_sous(d))
            m.add_command(label="Replier / déplier", command=lambda: (
                (self.replies.discard if id(d) in self.replies else self.replies.add)(id(d)),
                self.dessiner_vignettes()))
            m.add_command(label="Fractionner ce PDF…", command=lambda: self.fractionner_pdf(d))
            m.add_command(label="Combiner avec d’autres PDF…", command=lambda: self.combiner(d))
            m.add_separator()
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
            m.add_command(label="🔖 Ajouter un signet pour cette page…", command=lambda: self.ajouter_signet(n))
            m.add_separator()
            m.add_command(label="Astuce : glissez une vignette pour la déplacer (ou la copier dans un autre PDF)",
                          state="disabled")
        m.tk_popup(e.x_root, e.y_root)

    def arbre_double_clic(self, e):
        """Double-clic sur le nom d'un document : le renommer."""
        zone = self.zone_arbre(e.y)
        if zone and zone[2] == "tete" and px(22) < e.x < self.toile_vignettes.winfo_width() - px(24):
            self.renommer(zone[3])
        return "break"

    # ------------------------------------------------------------ renommer, combiner, fractionner

    def renommer(self, document=None):
        """Renommer un document : son nom devient un champ dans la liste (Entrée valide, Échap annule)."""
        document = document or self.pdf
        if document is None:
            return
        self.finir_renommage(False)
        if self.panneau != "pages":
            self.choisir_panneau("pages")
        th = self.th
        champ = tk.Entry(self.toile_vignettes, bg=th.carte_haute, fg=th.texte, relief="flat", font=th.f(9, "bold"),
                         insertbackground=th.texte, highlightthickness=1, highlightbackground=th.accent,
                         highlightcolor=th.accent)
        champ.insert(0, document.titre)
        champ.select_range(0, "end")
        champ.icursor("end")
        self._renommage = {"document": document, "champ": champ}
        for seq in ("<Return>", "<KP_Enter>"):
            champ.bind(seq, lambda e: (self.finir_renommage(True), "break")[1])
        champ.bind("<Escape>", lambda e: (self.finir_renommage(False), "break")[1])

        def perte(_e=None):  # clic ailleurs : le nom tapé est gardé
            self.after(150, lambda: self._renommage is not None and self._renommage["champ"] is champ
                       and self._focus() is not champ and self.finir_renommage(True))
        champ.bind("<FocusOut>", perte)
        self.dessiner_vignettes()
        zone = next((z for z in self.zones_arbre if z[2] == "tete" and z[3] is document), None)
        c = self.toile_vignettes
        if zone is not None and not (c.canvasy(0) <= zone[0] <= c.canvasy(0) + c.winfo_height() - px(30)):
            region = c.cget("scrollregion").split()
            c.yview_moveto(max(0, zone[0] - px(4)) / max(1.0, float(region[3]) if len(region) == 4 else 1.0))
            self.dessiner_vignettes()
        champ.focus_set()
        nouveau = getattr(document, "converti_depuis", None) or getattr(document, "temporaire", False)
        self.statut("Nouveau nom : Entrée pour valider, Échap pour annuler. " +
                    ("Ce nom sera proposé à l’enregistrement et gardé à l’export." if nouveau else
                     "Le fichier est renommé sur le disque ; l’export anonymisé garde ce nom."))

    def finir_renommage(self, garder=True):
        r, self._renommage = self._renommage, None
        if r is None:
            return
        nom = r["champ"].get()
        try:
            r["champ"].destroy()
        except tk.TclError:
            pass
        if garder:
            self.appliquer_nom(r["document"], nom)
        self.dessiner_vignettes()

    def appliquer_nom(self, document, nom):
        """Nouveau nom d'un document. Un PDF enregistré est renommé sur le disque (s'il est utilisé ailleurs, le
        nom est appliqué au prochain enregistrement) ; un nouveau PDF (conversion, combiné…) garde ce nom pour
        l'enregistrement. Dans tous les cas l'export anonymisé reprend ce nom."""
        nom = E.nom_de_fichier(nom)
        if not nom or nom == document.titre:
            return False
        if getattr(document, "converti_depuis", None) or getattr(document, "temporaire", False):
            document.nom = nom
            self.statut(f"✓ Renommé « {nom}.pdf » — ce nom sera proposé à l’enregistrement et gardé à l’export.")
        else:
            ancien = Path(document.chemin)
            try:
                document.renommer_fichier(ancien.with_name(nom + ".pdf"))
            except FileExistsError as e:
                messagebox.showerror("Liasse", f"Impossible de renommer : {e}.", parent=self)
                return False
            except OSError:
                document.nom = nom
                self.statut(f"« {ancien.name} » est utilisé par un autre logiciel : il prendra le nom « {nom}.pdf » "
                            "au prochain enregistrement (l’export anonymisé garde déjà ce nom).")
            else:
                document.nom = None
                self.app.document_renomme(ancien, document.chemin)
                recents = self.app.reglages.get("pdf_recents", [])
                self.app.reglages["pdf_recents"] = [str(document.chemin.resolve()) if c == str(ancien.resolve())
                                                    else c for c in recents]
                self._sauver_reglages()
                self.statut(f"✓ Fichier renommé : {nom}.pdf")
        esp = getattr(self.app, "espace", None)
        if esp is not None and not esp.vide:
            esp.remplir_docs()
        self.mise_en_page()
        return True

    def ouvrir_nouveau(self, chemin, nom, dossier, activer=True):
        """PDF créé par Liasse (combiné, fractionné) : ouvert, pas encore enregistré, sous le nom donné."""
        d = E.DocumentPDF(chemin)
        d.temporaire, d.nom, d.dossier, d.modifie = True, nom, Path(dossier), True
        self.documents.append(d)
        if self.tout_replier.get():
            self.replies.add(id(d))
        if activer:
            self.activer(d, 0)
        return d

    def combiner(self, premier=None):
        """Réunit plusieurs PDF (ouverts, ou ajoutés ici) en un nouveau PDF, dans l'ordre choisi."""
        th = self.th
        ordre = list(self.documents)
        if premier in ordre:
            ordre.remove(premier)
            ordre.insert(0, premier)
        f, i = self._fenetre("Combiner des PDF")
        tk.Label(i, text="Combiner des PDF", bg=th.carte, fg=th.texte, font=th.f(12, "bold"), anchor="w").pack(fill="x")
        tk.Label(i, text="Les documents sont mis bout à bout dans cet ordre (modifications non enregistrées "
                         "comprises). Le PDF obtenu s’ouvre dans Liasse : relisez-le, puis enregistrez-le.",
                 bg=th.carte, fg=th.discret, font=th.f(9), anchor="w", justify="left", wraplength=px(480)).pack(
            fill="x", pady=(0, px(8)))
        ligne = tk.Frame(i, bg=th.carte)
        ligne.pack(fill="both", expand=True)
        liste = tk.Listbox(ligne, height=8, width=44, bg=th.carte_haute, fg=th.texte, relief="flat",
                           highlightthickness=1, highlightbackground=th.bordure, highlightcolor=th.accent,
                           selectbackground=th.accent_doux, selectforeground=th.texte, activestyle="none",
                           font=th.f(10), exportselection=False)
        liste.pack(side="left", fill="both", expand=True)
        cote = tk.Frame(ligne, bg=th.carte)
        cote.pack(side="left", fill="y", padx=(px(8), 0))
        total = tk.Label(i, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w")

        def remplir(choix=None):
            liste.delete(0, "end")
            for k, d in enumerate(ordre):
                liste.insert("end", f"{k + 1}.  {d.titre}.pdf   ·  {len(d)} p.")
            if choix is not None and ordre:
                liste.selection_set(choix)
                liste.see(choix)
            total.configure(text=f"{len(ordre)} document(s), {sum(len(d) for d in ordre)} page(s) au total")

        def choisi():
            sel = liste.curselection()
            return sel[0] if sel else None

        def bouger(sens):
            k = choisi()
            if k is None or not 0 <= k + sens < len(ordre):
                return
            ordre[k], ordre[k + sens] = ordre[k + sens], ordre[k]
            remplir(k + sens)

        def retirer():
            k = choisi()
            if k is not None:
                ordre.pop(k)
                remplir(min(k, len(ordre) - 1) if ordre else None)

        def ajouter():
            for c in filedialog.askopenfilenames(parent=f, title="PDF à ajouter", filetypes=[("PDF", "*.pdf")]):
                self.ouvrir(c)
                d = next((d for d in self.documents if Path(d.chemin).resolve() == Path(c).resolve()), None)
                if d is not None and d not in ordre:
                    ordre.append(d)
            remplir(len(ordre) - 1 if ordre else None)
        for texte, commande in (("▲  Monter", lambda: bouger(-1)), ("▼  Descendre", lambda: bouger(1)),
                                ("✕  Retirer", retirer), ("＋  Ajouter des PDF…", ajouter)):
            Bouton(cote, th, texte, commande, "neutre", petit=True, largeur=150).pack(fill="x", pady=(0, px(4)))
        liste.bind("<Alt-Up>", lambda e: bouger(-1))
        liste.bind("<Alt-Down>", lambda e: bouger(1))
        total.pack(fill="x", pady=(px(6), px(6)))
        nom = tk.StringVar(value="Documents combinés")
        rang = tk.Frame(i, bg=th.carte)
        rang.pack(fill="x")
        tk.Label(rang, text="Nom du nouveau PDF :", bg=th.carte, fg=th.texte, font=th.f(10)).pack(side="left")
        champ = tk.Entry(rang, textvariable=nom, width=34, bg=th.carte_haute, fg=th.texte, relief="flat",
                         insertbackground=th.texte, font=th.f(10), highlightthickness=1,
                         highlightbackground=th.bordure, highlightcolor=th.accent)
        champ.pack(side="left", fill="x", expand=True, padx=(px(6), 0), ipady=px(3))
        signets = tk.BooleanVar(value=True)
        tk.Checkbutton(i, text="Un signet par document (sommaire du PDF combiné)", variable=signets, bg=th.carte,
                       fg=th.texte, selectcolor=th.carte_haute, activebackground=th.carte, font=th.f(9), bd=0,
                       highlightthickness=0, anchor="w").pack(fill="x", pady=(px(6), 0))
        bordereau = tk.BooleanVar(value=False)
        tk.Checkbutton(i, text="Bordereau de pièces en tête (liens vers chaque pièce) et « Pièce n°… - page …/… » "
                               "en haut de chaque page", variable=bordereau, bg=th.carte, fg=th.texte,
                       selectcolor=th.carte_haute, activebackground=th.carte, font=th.f(9), bd=0,
                       highlightthickness=0, anchor="w", wraplength=px(480), justify="left").pack(fill="x")

        def valider():
            if len(ordre) < 2:
                messagebox.showinfo("Combiner des PDF", "Il faut au moins deux documents : ouvrez-en d’autres ou "
                                                        "utilisez « Ajouter des PDF… ».", parent=f)
                return
            choix = E.nom_de_fichier(nom.get()) or "Documents combinés"
            f.destroy()
            self.creer_combine(list(ordre), choix, signets.get(), "Bordereau de pièces" if bordereau.get() else None)
        remplir(0 if ordre else None)
        self._boutons_fenetre(f, i, "Combiner", valider)
        self._combinaison = {"fenetre": f, "ordre": ordre, "nom": nom, "valider": valider,  # pour l'autotest
                             "bordereau": bordereau}

    def creer_combine(self, documents, nom, signets=True, bordereau=None):
        import conversion_pdf
        sortie = conversion_pdf.dossier_temporaire() / f"{nom}.pdf"
        try:
            pages = E.combiner(documents, sortie, signets, bordereau)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Liasse", f"Combinaison impossible : {e}", parent=self)
            return None
        d = self.ouvrir_nouveau(sortie, nom, self.dossier_de(documents[0]))
        self.statut(f"✓ {len(documents)} PDF combinés dans « {nom}.pdf » ({pages} pages) — pas encore enregistré : "
                    "« Enregistrer » ou « Tout enregistrer ».")
        return d

    def fractionner_pdf(self, document=None):
        """Découpe un PDF en plusieurs fichiers (toutes les N pages, à des pages choisies, page par page ou par
        signet) ; les parties s'ouvrent dans Liasse ou sont enregistrées tout de suite."""
        document = document or self.pdf
        if document is None:
            return
        th = self.th
        n = len(document)
        sommaire = document.sommaire()
        f, i = self._fenetre("Fractionner un PDF")
        tk.Label(i, text=f"Fractionner « {document.titre}.pdf »  ·  {n} pages", bg=th.carte, fg=th.texte,
                 font=th.f(12, "bold"), anchor="w").pack(fill="x", pady=(0, px(8)))
        mode = tk.StringVar(value="tranches")
        pas = tk.StringVar(value=str(max(1, (n + 1) // 2)))
        avant = tk.StringVar()
        base = tk.StringVar(value=document.titre)
        destination = tk.StringVar(value="ouvrir")
        options = dict(bg=th.carte, fg=th.texte, selectcolor=th.carte_haute, activebackground=th.carte,
                       activeforeground=th.texte, font=th.f(10), bd=0, highlightthickness=0, anchor="w")
        saisie = dict(bg=th.carte_haute, fg=th.texte, relief="flat", insertbackground=th.texte, font=th.f(10),
                      highlightthickness=1, highlightbackground=th.bordure, highlightcolor=th.accent)

        def rangee():
            r = tk.Frame(i, bg=th.carte)
            r.pack(fill="x", pady=(0, px(4)))
            return r
        r = rangee()
        tk.Radiobutton(r, text="Toutes les", variable=mode, value="tranches", **options).pack(side="left")
        champ_pas = tk.Entry(r, textvariable=pas, width=4, justify="center", **saisie)
        champ_pas.pack(side="left", padx=px(4), ipady=px(2))
        tk.Label(r, text="pages", bg=th.carte, fg=th.texte, font=th.f(10)).pack(side="left")
        r = rangee()
        tk.Radiobutton(r, text="Une nouvelle partie commence aux pages", variable=mode, value="avant",
                       **options).pack(side="left")
        champ_avant = tk.Entry(r, textvariable=avant, width=12, **saisie)
        champ_avant.pack(side="left", padx=px(4), ipady=px(2))
        tk.Label(r, text="ex. 4, 9", bg=th.carte, fg=th.discret, font=th.f(9)).pack(side="left")
        champ_pas.bind("<Key>", lambda e: mode.set("tranches"))
        champ_avant.bind("<Key>", lambda e: mode.set("avant"))
        tk.Radiobutton(rangee(), text="Une page par fichier", variable=mode, value="pages", **options).pack(side="left")
        par_signet = tk.Radiobutton(rangee(), text="Un fichier par signet (premier niveau, nommé comme lui)",
                                    variable=mode, value="signets", **options)
        par_signet.pack(side="left")
        if sum(1 for e in sommaire if e[0] == 1) < 2:
            par_signet.configure(state="disabled", text=par_signet.cget("text") + " — pas assez de signets")
        r = rangee()
        r.pack_configure(pady=(px(8), px(2)))
        tk.Label(r, text="Nom des parties :", bg=th.carte, fg=th.texte, font=th.f(10)).pack(side="left")
        tk.Entry(r, textvariable=base, width=30, **saisie).pack(side="left", fill="x", expand=True, padx=(px(6), 0),
                                                                ipady=px(3))
        apercu = tk.Label(i, bg=th.carte_haute, fg=th.texte, font=th.f(9), anchor="w", justify="left",
                          wraplength=px(480), padx=px(8), pady=px(6))
        apercu.pack(fill="x", pady=(px(6), px(8)))
        for texte, valeur in (("Les ouvrir dans Liasse (pour les relire et les renommer, puis « Tout enregistrer »)",
                               "ouvrir"), ("Les enregistrer tout de suite dans un dossier…", "dossier")):
            tk.Radiobutton(i, text=texte, variable=destination, value=valeur, **options).pack(fill="x")

        def calcul():
            m = mode.get()
            try:
                if m == "tranches":
                    parties = E.decoupage(n, m, int(pas.get()))
                elif m == "avant":
                    parties = E.decoupage(n, m, E.pages_tapees(avant.get()))
                else:
                    parties = E.decoupage(n, m, None, sommaire)
            except ValueError:
                return None, None
            return parties, E.noms_parties(E.nom_de_fichier(base.get()) or document.titre, parties, m, sommaire)

        def maj(*_):
            parties, noms = calcul()
            if not parties:
                apercu.configure(text="Pages non comprises : écrivez par exemple 4, 9 ou 4-6.", fg=th.rouge)
                return
            morceaux = [f"   {nm}.pdf   ·   p. {a + 1}" + (f" à {b + 1}" if b > a else "")
                        for nm, (a, b) in zip(noms, parties)]
            apercu.configure(fg=th.texte, text=f"→ {len(parties)} fichiers :\n" + "\n".join(morceaux[:6])
                             + (f"\n   … et {len(morceaux) - 6} autre(s)" if len(morceaux) > 6 else ""))
        for v in (mode, pas, avant, base):
            v.trace_add("write", maj)
        maj()

        def valider():
            parties, noms = calcul()
            if not parties or len(parties) < 2:
                messagebox.showinfo("Fractionner", "Ce découpage ne donne qu’un seul fichier : indiquez où couper.",
                                    parent=f)
                return
            choix = destination.get()
            f.destroy()
            self.creer_parties(document, parties, noms, choix)
        self._boutons_fenetre(f, i, "Fractionner", valider)
        self._fractionnement = {"fenetre": f, "mode": mode, "pas": pas, "avant": avant, "base": base,
                                "destination": destination, "valider": valider}  # pour l'autotest

    def creer_parties(self, document, parties, noms, destination="ouvrir"):
        if destination == "dossier":
            dossier = filedialog.askdirectory(parent=self, mustexist=False, initialdir=str(self.dossier_de(document)),
                                              title="Dossier où enregistrer les parties")
            if not dossier:
                return []
            dossier = Path(dossier)
            dossier.mkdir(parents=True, exist_ok=True)
            fichiers = []
            for nom, (a, b) in zip(noms, parties):
                cible = fichier_libre(dossier, nom)
                document.extraire(list(range(a, b + 1)), cible)
                fichiers.append(cible)
            self.statut(f"✓ « {document.titre}.pdf » fractionné : {len(fichiers)} fichiers dans « {dossier} »")
            return fichiers
        import conversion_pdf
        nouveaux = []
        for nom, (a, b) in zip(noms, parties):
            tmp = conversion_pdf.dossier_temporaire() / f"{nom}.pdf"  # un dossier par partie (fermée = effacée)
            document.extraire(list(range(a, b + 1)), tmp)
            nouveaux.append(self.ouvrir_nouveau(tmp, nom, self.dossier_de(document), activer=False))
        self.activer(nouveaux[0], 0)
        self.statut(f"✓ « {document.titre}.pdf » fractionné en {len(nouveaux)} PDF, ouverts dans la liste — "
                    "double-cliquez un nom pour le changer, puis « Tout enregistrer ».")
        return nouveaux

    # ------------------------------------------------------------ commentaires (liste du document affiché)

    def construire_commentaires(self, parent):
        th = self.th
        self.cadre_commentaires = cadre = tk.Frame(parent, bg=th.carte)
        haut = tk.Frame(cadre, bg=th.carte)
        haut.pack(fill="x", pady=(0, px(4)))
        self.lib_commentaires = tk.Label(haut, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w")
        self.lib_commentaires.pack(side="left")
        b = Bouton(haut, th, "Copier", self.copier_commentaires, "fantome", petit=True, icone="⧉")
        b.pack(side="right")
        Infobulle(b, "Copier la liste des commentaires (pour un courriel, un compte rendu…)", th)
        bas = tk.Frame(cadre, bg=th.carte)
        bas.pack(side="bottom", fill="x", pady=(px(4), 0))
        b = Bouton(bas, th, "Note", lambda: self.choisir_outil("note"), "neutre", petit=True, icone="＋")
        b.pack(side="left")
        Infobulle(b, "Puis cliquez sur la page, là où poser la note", th)
        b = Bouton(bas, th, "Surligner", lambda: self.choisir_outil("surligner"), "fantome", petit=True)
        b.pack(side="left", padx=(px(4), 0))
        zone = tk.Frame(cadre, bg=th.carte)
        zone.pack(fill="both", expand=True)
        t = self.liste_commentaires = tk.Text(zone, width=26, bg=th.carte, fg=th.texte, relief="flat", bd=0,
                                              highlightthickness=0, wrap="word", cursor="arrow", font=th.f(9),
                                              padx=px(2))
        defil = ttk.Scrollbar(zone, command=t.yview)
        t.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        marge = px(20)
        t.tag_configure("tete", font=th.f(9, "bold"), spacing1=px(7))
        t.tag_configure("corps", lmargin1=marge, lmargin2=marge)
        t.tag_configure("cite", foreground=th.discret, lmargin1=marge, lmargin2=marge)
        t.tag_configure("meta", foreground=th.discret, font=th.f(8), lmargin1=marge, lmargin2=marge,
                        spacing3=px(7))
        t.tag_configure("vide", foreground=th.discret, justify="center", spacing1=px(18))
        t.tag_configure("choisi", background=th.accent_doux)
        t.configure(state="disabled")
        self._commentaire_choisi = None

    def remplir_commentaires(self):
        th = self.th
        t = self.liste_commentaires
        t.configure(state="normal")
        t.delete("1.0", "end")
        for tag in t.tag_names():
            if tag.startswith("c") and tag[1:].isdigit():
                t.tag_delete(tag)
        self._commentaires = self.pdf.commentaires() if self.pdf is not None else []
        survol = theme.melange(th.carte, th.texte, 0.06)
        for k, c in enumerate(self._commentaires):
            tag = f"c{k}"
            icone, libelle = TYPES_COMMENTAIRES.get(c["type"], ("•", c["type"]))
            t.insert("end", f"{icone}  {libelle}  ·  page {c['page'] + 1}\n", ("tete", tag))
            if c["texte"]:
                t.insert("end", f"« {c['texte'][:160]}{'…' if len(c['texte']) > 160 else ''} »\n", ("cite", tag))
            if c["contenu"]:
                t.insert("end", c["contenu"] + "\n", ("corps", tag))
            meta = "  ·  ".join(x for x in (c["auteur"], c["date"]) if x)
            t.insert("end", (meta or " ") + "\n", ("meta", tag))
            t.tag_bind(tag, "<Button-1>", lambda e, k=k: self.aller_commentaire(k))
            t.tag_bind(tag, "<Double-Button-1>", lambda e, k=k: (self.modifier_commentaire(k), "break")[1])
            t.tag_bind(tag, "<Button-2>" if MAC else "<Button-3>", lambda e, k=k: self.menu_commentaire(k, e))
            t.tag_bind(tag, "<Enter>", lambda e, tag=tag: t.tag_configure(tag, background=survol))
            t.tag_bind(tag, "<Leave>", lambda e, tag=tag: t.tag_configure(tag, background=""))
        if not self._commentaires:
            t.insert("end", ("Aucun commentaire dans ce document.\n\nNotes, surlignages, textes, dessins… "
                             "apparaissent ici : un clic montre où, un double-clic modifie le texte.")
                     if self.pdf is not None else "Aucun PDF ouvert.", ("vide",))
        t.tag_raise("choisi")
        t.configure(state="disabled")
        nb = len(self._commentaires)
        self.lib_commentaires.configure(text=f"{nb} commentaire{'s' if nb > 1 else ''}" if nb else "")
        self._commentaire_choisi = None

    def aller_commentaire(self, k):
        if not 0 <= k < len(self._commentaires):
            return
        c = self._commentaires[k]
        t = self.liste_commentaires
        t.tag_remove("choisi", "1.0", "end")
        plages = t.tag_ranges(f"c{k}")
        if plages:
            t.tag_add("choisi", plages[0], plages[-1])
        self._commentaire_choisi = k
        self.montrer(c["page"], c["rect"].y0)
        self.reperer(c["page"], c["rect"])
        self.statut(f"{TYPES_COMMENTAIRES.get(c['type'], ('', c['type']))[1]}, page {c['page'] + 1} — double-clic "
                    "dans la liste pour modifier son texte, clic droit pour le supprimer.")

    def reperer(self, n, rect):
        """Encadre un instant un endroit de la page (commentaire choisi dans la liste)."""
        if n >= len(self.positions):
            return
        y0, _, x0, e = self.positions[n]
        self.toile.delete("repere")
        self.toile.create_rectangle(x0 + rect.x0 * e - 4, y0 + rect.y0 * e - 4, x0 + rect.x1 * e + 4,
                                    y0 + rect.y1 * e + 4, outline=self.th.accent, width=3, tags="repere")
        self.after(1600, lambda: self.toile.delete("repere"))

    def modifier_commentaire(self, k):
        if not 0 <= k < len(self._commentaires):
            return
        c = self._commentaires[k]
        texte = self.demander_texte("Commentaire", f"{TYPES_COMMENTAIRES.get(c['type'], ('', c['type']))[1]}, "
                                                   f"page {c['page'] + 1} — texte du commentaire :", c["contenu"])
        if texte is not None and texte != c["contenu"]:
            self.pdf.modifier_annotation(c["page"], c["xref"], texte)
            self.apres_modification(page=c["page"], message="✓ Commentaire modifié")

    def supprimer_commentaire(self, k):
        if not 0 <= k < len(self._commentaires):
            return
        c = self._commentaires[k]
        self.pdf.supprimer_annotation(c["page"], c["xref"])
        self.apres_modification(page=c["page"], message=f"Commentaire supprimé — {CMD}Z pour annuler")

    def menu_commentaire(self, k, e):
        if not 0 <= k < len(self._commentaires):
            return
        c = self._commentaires[k]
        m = self._menu()
        m.add_command(label="Montrer dans la page", command=lambda: self.aller_commentaire(k))
        m.add_command(label="Modifier le texte…", command=lambda: self.modifier_commentaire(k))
        texte = c["contenu"] or c["texte"]
        if texte:
            m.add_command(label="Copier le texte", command=lambda: (self.clipboard_clear(), self.clipboard_append(texte)))
        m.add_separator()
        m.add_command(label="Supprimer", command=lambda: self.supprimer_commentaire(k))
        m.tk_popup(e.x_root, e.y_root)

    def copier_commentaires(self):
        if not self._commentaires:
            self.statut("Aucun commentaire à copier.")
            return
        lignes = [f"Commentaires — {self.pdf.titre}.pdf", ""]
        for c in self._commentaires:
            entete = f"Page {c['page'] + 1} — {TYPES_COMMENTAIRES.get(c['type'], ('', c['type']))[1]}"
            meta = ", ".join(x for x in (c["auteur"], c["date"]) if x)
            lignes.append(entete + (f" ({meta})" if meta else ""))
            if c["texte"]:
                lignes.append(f"  « {c['texte']} »")
            if c["contenu"]:
                lignes += ["  " + l for l in c["contenu"].splitlines()]
        self.clipboard_clear()
        self.clipboard_append("\n".join(lignes))
        self.statut(f"✓ {len(self._commentaires)} commentaire(s) copié(s) — à coller dans un courriel ou un document.")

    # ------------------------------------------------------------ signets (sommaire)

    def remplir_signets(self):
        lb = self.liste_signets
        lb.delete(0, "end")
        self._signets = self.pdf.sommaire() if self.pdf is not None else []
        for niveau, titre, page in self._signets:
            lb.insert("end", "    " * (max(1, niveau) - 1) + f"{titre}   ·  p. {page}")
        if not self._signets:
            lb.insert("end", "Aucun signet." if self.pdf is not None else "Aucun PDF ouvert.")
            lb.insert("end", "« Ajouter » marque la page affichée.")
            lb.itemconfigure(0, foreground=self.th.discret)
            lb.itemconfigure(1, foreground=self.th.discret)

    def _signet_choisi(self):
        choix = self.liste_signets.curselection()
        if not choix or choix[0] >= len(self._signets):
            return None
        return choix[0]

    def aller_signet(self, evenement=None):
        i = self._signet_choisi()
        if i is None:
            return
        page = self._signets[i][2] - 1
        if 0 <= page < len(self.positions):
            self.historique.append(self.ancre())
            self.aller_page(page)

    def ajouter_signet(self, n=None):
        if self.pdf is None:
            return
        n = self.page_courante() if n is None else n
        proposition = next((l.texte.strip() for l in self.pdf.lignes(n) if l.texte.strip()), f"Page {n + 1}")
        titre = self.demander_texte("Nouveau signet", f"Titre du signet (page {n + 1}) :", proposition[:80])
        if titre and titre.strip():
            self.pdf.ajouter_signet(titre.strip().replace("\n", " "), n)
            if self.panneau != "signets":
                self.choisir_panneau("signets")
            self.apres_modification(page=-1, message=f"🔖 Signet « {titre.strip()[:40]} » ajouté")

    def renommer_signet(self):
        i = self._signet_choisi()
        if i is None:
            self.statut("Choisissez d’abord un signet dans la liste.")
            return
        titre = self.demander_texte("Renommer le signet", "Nouveau titre :", self._signets[i][1])
        if titre and titre.strip():
            self.pdf.renommer_signet(i, titre.strip().replace("\n", " "))
            self.apres_modification(page=-1, message="Signet renommé")

    def supprimer_signet(self):
        i = self._signet_choisi()
        if i is None:
            self.statut("Choisissez d’abord un signet dans la liste.")
            return
        self.pdf.supprimer_signet(i)
        self.apres_modification(page=-1, message="Signet supprimé")

    def menu_signet(self, e):
        i = self.liste_signets.nearest(e.y)
        if i >= len(self._signets):
            return
        self.liste_signets.selection_clear(0, "end")
        self.liste_signets.selection_set(i)
        m = self._menu()
        m.add_command(label="Aller à la page", command=self.aller_signet)
        m.add_command(label="Renommer…", command=self.renommer_signet)
        m.add_command(label="Supprimer", command=self.supprimer_signet)
        m.tk_popup(e.x_root, e.y_root)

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

    # ------------------------------------------------------------ texte : sélection, copie

    def mot_proche(self, n, x, y):
        """Indice du mot de la page le plus proche du point (la ligne compte avant la distance en largeur)."""
        meilleur, distance = None, None
        for k, m in enumerate(self.pdf.mots(n)):
            dy = 0 if m[1] - 1 <= y <= m[3] + 1 else min(abs(y - m[1]), abs(y - m[3])) * 4 + 1000
            dx = 0 if m[0] <= x <= m[2] else min(abs(x - m[0]), abs(x - m[2]))
            d = dx + dy
            if distance is None or d < distance:
                meilleur, distance = k, d
        return meilleur

    def mot_sous(self, n, x, y):
        for k, m in enumerate(self.pdf.mots(n)):
            if m[0] - 1 <= x <= m[2] + 1 and m[1] - 1 <= y <= m[3] + 1:
                return k
        return None

    def morceaux_entre(self, debut, fin):
        """Sélection entre deux points (page, x, y) : [(page, premier mot, dernier mot)], dans l'ordre de lecture."""
        a = (debut[0], self.mot_proche(*debut))
        b = (fin[0], self.mot_proche(*fin))
        if (a[0], -1 if a[1] is None else a[1]) > (b[0], -1 if b[1] is None else b[1]):
            a, b = b, a
        morceaux = []
        for n in range(a[0], b[0] + 1):
            mots = self.pdf.mots(n)
            if not mots:
                continue
            i = a[1] if n == a[0] and a[1] is not None else 0
            j = b[1] if n == b[0] and b[1] is not None else len(mots) - 1
            if i <= j:
                morceaux.append((n, i, j))
        return morceaux

    def texte_selection(self):
        return self.pdf.texte_mots(self.selection) if self.pdf is not None and self.selection else ""

    def nombre_mots(self):
        return sum(j - i + 1 for _n, i, j in self.selection)

    def copier(self):
        texte = self.texte_selection()
        if not texte:
            self.statut("Sélectionnez d’abord du texte (glissez dessus avec l’outil Lire).")
            return
        self.clipboard_clear()
        self.clipboard_append(texte)
        self.statut(f"✓ Copié : {len(texte)} caractère(s)")

    def tout_selectionner(self):
        if self.pdf is None:
            return
        n = self.page_courante()
        mots = self.pdf.mots(n)
        if not mots:
            self.statut("Pas de texte sur cette page (scan ? « OCR : rendre cherchable » d’abord).")
            return
        self.selection = [(n, 0, len(mots) - 1)]
        self.dessiner_selection()
        self.statut(f"Page {n + 1} sélectionnée ({len(mots)} mots) — {CMD}C pour copier.")

    def effacer_selection(self):
        if self.selection:
            self.selection = []
            self.dessiner_selection()

    def dessiner_selection(self):
        """Sélection en couleur translucide (image avec transparence : lisible sur toutes les plateformes)."""
        c = self.toile
        c.delete("selection")
        self._calques = []
        if not self.selection or self.pdf is None:
            return
        from PIL import Image
        couleur = theme.rvb(self.th.accent) + (80,)
        if (self.geste or {}).get("genre") == "marquer" and self.outil == "surligner":  # aperçu du surligneur
            couleur = tuple(round(v * 255) for v in self.couleurs["surligner"]) + (120,)
        visibles = set(self.pages_visibles())
        for n, i, j in self.selection:
            if n not in visibles or n >= len(self.positions):
                continue
            y0, _, x0, e = self.positions[n]
            for r in self.pdf.rects_lignes(self.pdf.mots(n)[i:j + 1]):
                l, h = max(1, round(r.width * e + 2)), max(1, round(r.height * e + 2))
                calque = theme.photo(Image.new("RGBA", (l, h), couleur))
                self._calques.append(calque)
                c.create_image(x0 + r.x0 * e - 1, y0 + r.y0 * e - 1, image=calque, anchor="nw", tags="selection")

    def marquer_selection(self, genre):
        if not self.selection:
            return
        pages = sorted({n for n, _i, _j in self.selection})
        self.pdf.marquer_selection(self.selection, genre, self.couleurs[genre])
        nom = {"surligner": "surligné", "souligner": "souligné", "barrer": "barré"}[genre]
        for n in pages[1:]:  # chaque page marquée est redessinée tout de suite (sinon le marquage n'apparaît qu'au
            self.oublier_rendus(self.pdf, n)  # prochain défilement ou zoom)
        self.apres_modification(page=pages[0], message=f"✓ Texte {nom}")

    # ------------------------------------------------------------ liens

    def _info_page(self, genre, n):
        cle = (id(self.pdf), n, genre)
        if cle not in self._infos:
            self._infos[cle] = self.pdf.liens(n) if genre == "liens" else self.pdf.annotations(n)
        return self._infos[cle]

    def lien_sous(self, n, x, y):
        for lien in self._info_page("liens", n):
            r = lien["rect"]
            if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1:
                return lien
        return None

    def suivre_lien(self, lien):
        if lien["page"] is not None:
            if 0 <= lien["page"] < len(self.positions):
                self.historique.append(self.ancre())
                self.montrer(lien["page"], lien["y"])
                self.statut(f"Page {lien['page'] + 1} — Retour arrière pour revenir.")
            return
        uri = lien["uri"] or ""
        if not uri.lower().startswith(("http://", "https://", "mailto:")):
            self.statut(f"Lien non ouvert (adresse inhabituelle) : {uri[:80]}")
            return
        if messagebox.askyesno("Ouvrir le lien", f"Ouvrir ce lien dans le navigateur ?\n\n{uri}", parent=self):
            webbrowser.open(uri)

    # ------------------------------------------------------------ outils (souris sur la page)

    def choisir_outil(self, outil):
        self.valider_sur_place()
        self.outil = outil
        self.edition.set(outil == "texte")
        self._peindre_palette()
        self.survol = None
        curseurs = {"texte": "xterm", "note": "hand2", "surligner": "xterm", "souligner": "xterm", "barrer": "xterm",
                    "ecrire": "xterm", "dessin": "pencil", "cadre": "crosshair", "cercle": "crosshair",
                    "fleche": "crosshair", "tampon": "hand2", "signer": "hand2", "fractionner": "sb_v_double_arrow",
                    "formulaire": "crosshair", "gomme": "crosshair"}
        self.toile.configure(cursor=curseurs.get(outil, ""))
        self.statut(AIDE_OUTILS[outil])
        self.dessiner()

    def basculer_edition(self):
        """Compatibilité : la case « Modifier le texte » = l'outil du même nom."""
        self.choisir_outil("texte" if self.edition.get() else "lire")

    def couleur_outil(self, outil=None):
        return self.couleurs[GROUPE_COULEUR.get(outil or self.outil, "forme")]

    def ligne_sous(self, x, y):
        i = self.page_en(x, y)
        if i is None:
            return None
        y0, _y1, x0, e = self.positions[i]
        px_, py_ = (x - x0) / e, (y - y0) / e
        if self.pdf.est_scannee(i) and i not in self.pdf.ocr:
            return ("ocr", i)
        for l in self.pdf.lignes(i):
            if l.rect.x0 - 2 <= px_ <= l.rect.x1 + 2 and l.rect.y0 - 2 <= py_ <= l.rect.y1 + 2:
                return l
        return None

    def bloc_sous(self, x, y, ligne_seule=False):
        """Bloc de texte (paragraphe, élément de liste) sous la souris ; ligne_seule : juste la ligne visée."""
        i = self.page_en(x, y)
        if i is None:
            return None
        y0, _y1, x0, e = self.positions[i]
        px_, py_ = (x - x0) / e, (y - y0) / e
        if self.pdf.est_scannee(i) and i not in self.pdf.ocr:
            return ("ocr", i)
        for b in self.pdf.blocs(i):
            if not (b.rect.x0 - 3 <= px_ <= b.rect.x1 + 3 and b.rect.y0 - 3 <= py_ <= b.rect.y1 + 3):
                continue
            if not ligne_seule:
                return b
            for k in range(len(b.lignes)):
                r = b.rect_ligne(k)
                if r.y0 - 3 <= py_ <= r.y1 + 3:
                    return E.Bloc(i, [b.lignes[k]])
        return None

    def annotation_sous(self, ex, ey, objets=False):
        """Commentaire sous la souris (le plus récent, dessus, d'abord). objets : seulement ce qui se déplace
        (notes, tampons, images, dessins, formes) — un surlignage laisse sélectionner le texte et suivre les liens."""
        point = self.point_page(ex, ey)
        if point is None:
            return None
        n, x, y = point
        for rect, genre, contenu, xref in reversed(self._info_page("annotations", n)):
            if objets and genre in MARQUAGES:
                continue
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
                _y0, _, x0, _ech = self.positions[point[0]]
                l = self.largeurs[point[0]]
                yy = self.toile.canvasy(e.y)
                self.toile.create_line(x0 - px(10), yy, x0 + l + px(10), yy, fill=self.th.accent, width=2,
                                       dash=(6, 3), tags="coupe")
            return
        if self.outil == "lire" and self.geste is None:
            point = self.point_page(e.x, e.y)
            curseur = ""
            if point is not None:
                n, x, y = point
                if self.lien_sous(n, x, y) or self.champ_sous(e.x, e.y):
                    curseur = "hand2"
                elif self.annotation_sous(e.x, e.y, objets=True):
                    curseur = "fleur"
                elif self.mot_sous(n, x, y) is not None:
                    curseur = "xterm"
            if self.toile.cget("cursor") != curseur:
                self.toile.configure(cursor=curseur)
            return
        if self.outil != "texte":
            return
        if self.geste:
            return
        if self._sur_place is not None and self._sur_place.get("genre") == "bloc":
            ou = self._sous_cadre_bloc(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
            curseur = self.CURSEURS_POIGNEES.get(ou, "")
            if self.toile.cget("cursor") != curseur:
                try:
                    self.toile.configure(cursor=curseur)
                except tk.TclError:
                    self.toile.configure(cursor="")
            return
        bord = self.bord_du_cadre(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
        curseur = {"coin": CURSEUR_COIN, "bord": "sb_h_double_arrow"}.get(bord, "")
        if self.toile.cget("cursor") != curseur:
            try:
                self.toile.configure(cursor=curseur)
            except tk.TclError:
                self.toile.configure(cursor="sb_h_double_arrow" if bord else "")
        if bord:  # on reste sur le bloc encadré tant que la souris tient son bord
            return
        cible = self.bloc_sous(self.toile.canvasx(e.x), self.toile.canvasy(e.y), bool(e.state & 0x0001))
        nouvelle = cible if isinstance(cible, E.Bloc) else None
        if nouvelle is not None and isinstance(self.survol, E.Bloc) and self.survol.rect == nouvelle.rect:
            nouvelle = self.survol
        if nouvelle is not self.survol:
            self.survol = nouvelle
            self.toile.delete("survol")
            if nouvelle is not None:
                self.encadrer(nouvelle, "survol")

    def clic(self, e):
        self.geste = None
        if self.outil == "texte" and self.pdf is not None:
            cx, cy = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
            sp = self._sur_place
            if sp is not None and sp.get("genre") == "bloc":
                if self._clic_bloc(cx, cy, e):
                    return
            elif self.bord_du_cadre(cx, cy):  # bord du cadre pointillé : on l'étire (le texte suit)
                bord = self.bord_du_cadre(cx, cy)
                _cadre, bloc = self._cadre_actif()
                if bloc is not None:
                    self.editer_sur_place(bloc)
                sp = self._sur_place
                if sp is not None and sp.get("genre") == "bloc":
                    sp["edition"].memoriser()
                    self.geste = {"genre": "etirer_bloc", "bord": "bd" if bord == "coin" else "d"}  # bord saisi : pas d'écart
                    return
                if self._sur_place is not None:
                    self._refondre_sur_place()
                    self.geste = {"genre": "largeur", "x": cx, "y": cy}
                    return
        if self._sur_place is not None:  # clic à côté du texte en cours de modification : il est validé
            self.valider_sur_place()
        self.toile.focus_set()
        if self.pdf is None:
            return self.choisir()
        cx, cy = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        point = self.point_page(e.x, e.y)
        outil = self.outil
        if outil == "texte":
            cible = self.bloc_sous(cx, cy, bool(e.state & 0x0001))
            if isinstance(cible, tuple):
                return self.lire_scan(cible[1])
            if cible is not None:  # clic : modifier sur place ; glisser : déplacer (décidé au relâchement)
                self.geste = {"genre": "bloc", "bloc": cible, "x": cx, "y": cy, "bouge": False}
            return
        if point is None:
            if outil == "lire":
                self.effacer_selection()
            return
        n, x, y = point
        if outil in ("lire", "signer", "tampon"):
            if outil == "lire":
                champ = self.champ_sous(e.x, e.y)
                if champ:
                    return self.remplir_champ(champ)
            annotation = self.annotation_sous(e.x, e.y, objets=True)
            if annotation:  # appui sur un commentaire : glisser le déplace, un simple clic ouvre son menu
                self.geste = {"genre": "deplacer", "annotation": annotation, "x": cx, "y": cy, "bouge": False}
                return
        if outil == "lire":
            if e.state & 0x1 and self.selection:  # Maj+clic : la sélection s'étend jusque-là
                premier = self.selection[0]
                debut = (premier[0],) + tuple(self.pdf.mots(premier[0])[premier[1]][:2])
                self.selection = self.morceaux_entre(debut, point)
                return self.dessiner_selection()
            self.effacer_selection()
            # sur un lien : un clic le suit, glisser sélectionne son texte
            self.geste = {"genre": "selection", "debut": point, "x": cx, "y": cy, "bouge": False,
                          "lien": self.lien_sous(n, x, y)}
        elif outil in ("surligner", "souligner", "barrer"):
            self.effacer_selection()
            self.geste = {"genre": "marquer", "debut": point, "x": cx, "y": cy, "bouge": False}
        elif outil == "dessin":
            self.geste = {"genre": "dessin", "n": n, "points": [(x, y)]}
        elif outil in ("cadre", "cercle", "fleche", "formulaire", "gomme"):
            self.geste = {"genre": outil, "n": n, "debut": (x, y), "x": cx, "y": cy}
        elif outil == "note":
            self.nouvelle_note(n, x, y)
        elif outil == "ecrire":
            self.nouveau_texte(n, x, y)
        elif outil == "tampon":
            self.menu_tampons(n, x, y, e)
        elif outil == "signer":
            self.menu_signatures(n, x, y, e)
        elif outil == "fractionner":
            self.menu_fractionner(point, e)

    def double_clic(self, e):
        """Outil Lire : double-clic = sélectionner le mot (aussi dans une zone de texte en cours de modification)."""
        self.geste = None
        sp = self._sur_place
        if sp is not None and sp.get("genre") == "bloc":
            cx, cy = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
            if self._sous_cadre_bloc(cx, cy) == "dedans":
                ed = sp["edition"]
                i = ed.indice_sous(*self.vers_page(sp["bloc"].page, cx, cy))
                ed.ancre, ed.curseur = ed.mot_autour(i)
                self._placer_bloc()
            return
        point = self.point_page(e.x, e.y) if self.pdf is not None and self.outil == "lire" else None
        if point is None:
            return
        n, x, y = point
        k = self.mot_sous(n, x, y)
        if k is not None:
            self.selection = [(n, k, k)]
            self.dessiner_selection()
            self.statut(f"« {self.texte_selection()} » sélectionné — {CMD}C pour copier.")

    def triple_clic(self, e):
        """Outil Lire : triple-clic = sélectionner la ligne."""
        self.geste = None
        point = self.point_page(e.x, e.y) if self.pdf is not None and self.outil == "lire" else None
        if point is None:
            return
        n, x, y = point
        k = self.mot_sous(n, x, y)
        if k is None:
            return
        mots = self.pdf.mots(n)
        ligne = mots[k][5]
        indices = [i for i, m in enumerate(mots) if m[5] == ligne]
        self.selection = [(n, min(indices), max(indices))]
        self.dessiner_selection()

    def _defilement_auto(self, e):
        if e.y < px(14):
            self._defiler_unites(-1)
        elif e.y > self.toile.winfo_height() - px(14):
            self._defiler_unites(1)

    def glisser_page(self, e):
        g = self.geste
        if not g:
            return
        cx, cy = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        c = self.toile
        genre = g["genre"]
        if genre in ("etirer_bloc", "bouger_bloc", "selection_bloc"):
            return self._glisser_bloc(g, cx, cy)
        if genre == "largeur":
            sp = self._sur_place
            if sp is not None and sp.get("cadre"):
                gauche = sp["cadre"][0] + 3
                sp["largeur"] = max(px(30), cx - 3 - gauche) / max(0.01, sp.get("echelle", 1))
                self.placer_sur_place()
            return
        if genre in ("selection", "marquer", "deplacer", "bloc") and not g["bouge"]:
            if abs(cx - g["x"]) + abs(cy - g["y"]) < 4:
                return
            g["bouge"] = True
        if genre in ("selection", "marquer"):
            fin = self.point_proche(cx, cy)
            if fin is not None:
                self.selection = self.morceaux_entre(g["debut"], fin)
                self.dessiner_selection()
                g["fin"] = fin
            c.delete("trace")
            if genre == "marquer" and not self.selection:  # scan sans texte : zone encadrée
                c.create_rectangle(g["x"], g["y"], cx, cy, outline=self.th.second, width=2, dash=(4, 2), tags="trace")
            self._defilement_auto(e)
        elif genre == "bloc":
            b = g["bloc"]
            y0, _, x0, ech = self.positions[b.page]
            dx, dy = cx - g["x"], cy - g["y"]
            c.delete("trace")
            c.create_rectangle(x0 + b.rect.x0 * ech + dx - 3, y0 + b.rect.y0 * ech + dy - 3,
                               x0 + b.rect.x1 * ech + dx + 3, y0 + b.rect.y1 * ech + dy + 3,
                               outline=self.th.accent, width=2, dash=(4, 2), tags="trace")
            self._defilement_auto(e)
        elif genre == "deplacer":
            n, rect, *_ = g["annotation"]
            y0, _, x0, ech = self.positions[n]
            dx, dy = cx - g["x"], cy - g["y"]
            c.delete("trace")
            c.create_rectangle(x0 + rect.x0 * ech + dx, y0 + rect.y0 * ech + dy, x0 + rect.x1 * ech + dx,
                               y0 + rect.y1 * ech + dy, outline=self.th.accent, width=2, dash=(4, 2), tags="trace")
        elif genre == "dessin":
            g["points"].append(self.vers_page(g["n"], cx, cy))
            self._dessiner_geste()
        elif genre in ("cadre", "cercle", "fleche", "formulaire", "gomme"):
            c.delete("trace")
            options = {"outline": couleur_hexa(self.couleur_outil()) if genre not in ("formulaire", "gomme")
                       else self.th.second, "width": 2, "tags": "trace"}
            if genre in ("formulaire", "gomme"):
                options["dash"] = (4, 2)
            if genre == "cercle":
                c.create_oval(g["x"], g["y"], cx, cy, **options)
            elif genre == "fleche":
                c.create_line(g["x"], g["y"], cx, cy, fill=options["outline"], width=2, arrow="last",
                              arrowshape=(14, 16, 5), tags="trace")
            else:
                c.create_rectangle(g["x"], g["y"], cx, cy, **options)

    def _dessiner_geste(self):
        """Trait à main levée en cours (redessiné aussi quand la page défile)."""
        g = self.geste
        if not g or g["genre"] != "dessin" or len(g["points"]) < 2 or g["n"] >= len(self.positions):
            return
        self.toile.delete("trace")
        y0, _, x0, e = self.positions[g["n"]]
        coords = [v for x, y in g["points"] for v in (x0 + x * e, y0 + y * e)]
        self.toile.create_line(*coords, fill=couleur_hexa(self.couleur_outil("dessin")),
                               width=max(1, self.epaisseur * e), capstyle="round", joinstyle="round", smooth=True,
                               tags="trace")

    def relacher_page(self, e):
        g, self.geste = self.geste, None
        self.toile.delete("trace")
        if not g:
            return
        cx, cy = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        genre = g["genre"]
        if genre in ("etirer_bloc", "bouger_bloc", "selection_bloc"):
            self.toile.focus_set()
            return
        if genre == "largeur":
            if self._sur_place is not None:
                self._sur_place["champ"].focus_set()
                self.statut(f"Cadre redimensionné : le texte revient à la ligne — clic à côté ou {CMD}Entrée pour "
                            "valider, Échap pour annuler.")
            return
        if genre == "bloc":
            b = g["bloc"]
            if not g["bouge"]:
                return self.editer_sur_place(b, (g["x"], g["y"]))
            ech = self.positions[b.page][3]
            self.statut("Déplacement du bloc…")
            self.update_idletasks()
            try:
                self.pdf.deplacer_bloc(b, (cx - g["x"]) / ech, (cy - g["y"]) / ech)
            except Exception as erreur:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Déplacement impossible : {erreur}", parent=self)
                return
            self.apres_modification(page=b.page, message=f"✓ Bloc déplacé — {CMD}Z pour annuler")
            return
        if genre == "deplacer":
            n, _rect, _type, _contenu, xref = g["annotation"]
            if not g["bouge"]:
                return self.menu_annotation(g["annotation"], e)
            ech = self.positions[n][3]
            self.pdf.deplacer_annotation(n, xref, (cx - g["x"]) / ech, (cy - g["y"]) / ech)
            self.apres_modification(page=n, message="Déplacé")
        elif genre == "selection":
            if not g["bouge"] and g.get("lien"):
                self.suivre_lien(g["lien"])
            elif self.selection:
                self.statut(f"{self.nombre_mots()} mot(s) sélectionné(s) — {CMD}C pour copier, clic droit pour "
                            "surligner, souligner, barrer ou chercher.")
        elif genre == "marquer":
            if self.selection:
                self.marquer_selection(self.outil)
            elif g["bouge"]:
                n = g["debut"][0]
                x0, y0 = g["debut"][1], g["debut"][2]
                x1, y1 = self.vers_page(n, cx, cy)
                if self.outil == "surligner":
                    self.pdf.surligner(n, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)),
                                       self.couleurs["surligner"])
                    self.apres_modification(page=n, message="Zone encadrée (pas de texte lisible ici)")
                else:
                    self.statut("Pas de texte lisible ici (page scannée ? « OCR : rendre cherchable » d’abord).")
        elif genre == "dessin":
            if len(g["points"]) >= 2:
                self.pdf.ajouter_dessin(g["n"], [g["points"]], self.couleur_outil("dessin"), self.epaisseur)
                self.apres_modification(page=g["n"], message="✏ Trait ajouté (outil Lire : glissez-le pour le "
                                                             "déplacer, clic pour le supprimer)")
        elif genre in ("cadre", "cercle", "fleche"):
            n = g["n"]
            fin = self.vers_page(n, cx, cy)
            if genre == "fleche" and abs(fin[0] - g["debut"][0]) + abs(fin[1] - g["debut"][1]) < 5:
                return
            self.pdf.ajouter_forme(n, genre, g["debut"], fin, self.couleur_outil(genre), self.epaisseur)
            self.apres_modification(page=n, message={"cadre": "Cadre", "cercle": "Cercle",
                                                     "fleche": "Flèche"}[genre] + " ajouté(e)")
        elif genre == "gomme":
            n = g["n"]
            x1, y1 = self.vers_page(n, cx, cy)
            x0, y0 = g["debut"]
            self.gommer(n, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
        elif genre == "formulaire":
            n = g["n"]
            x1, y1 = self.vers_page(n, cx, cy)
            x0, y0 = g["debut"]
            self.menu_nouveau_champ(n, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), e)

    def menu_page(self, e):
        if self.pdf is None:
            return
        point = self.point_page(e.x, e.y)
        if point is None:
            return
        n, x, y = point
        m = self._menu()
        if self.selection:
            extrait = self.texte_selection().replace("\n", " ")
            m.add_command(label=f"Copier « {extrait[:30]}{'…' if len(extrait) > 30 else ''} »",
                          accelerator=f"{CMD}C", command=self.copier)
            for genre, libelle in (("surligner", "🖍 Surligner"), ("souligner", "Souligner"), ("barrer", "Barrer")):
                m.add_command(label=libelle, command=lambda g=genre: self.marquer_selection(g))
            m.add_command(label="⇄ Remplacer ce texte partout…",
                          command=lambda: self.rechercher_remplacer(extrait.strip()[:80]))
            m.add_command(label="🔍 Chercher ce texte", command=lambda: (self.recherche.set(extrait[:60]),
                                                                        self.chercher()))
            m.add_separator()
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
        m.add_command(label="✍ Signer ici…", command=lambda: self.menu_signatures(n, x, y, e))
        m.add_command(label="▣ Tampon ici…", command=lambda: self.menu_tampons(n, x, y, e))
        m.add_command(label="🔖 Ajouter un signet pour cette page…", command=lambda: self.ajouter_signet(n))
        m.add_separator()
        m.add_command(label="✂ Couper la page en deux à cette hauteur", command=lambda: self.fractionner(n, y))
        m.add_command(label="⤵ Décaler la suite sur une nouvelle page (même format)", command=lambda: self.decaler_suite(n, y))
        m.add_command(label="⇤ Aligner ou répartir des blocs de cette page…", command=lambda: self.fenetre_aligner(n))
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
        m.add_command(label="⤵ Décaler la suite sur une nouvelle page (même format)", command=lambda: self.decaler_suite(n, y))
        for cm in (2, 5, 10):
            m.add_command(label=f"Ouvrir un espace de {cm} cm ici (pour écrire)",
                          command=lambda c=cm: self.fractionner(n, y, c / 2.54 * 72))
        m.add_command(label="Annuler", command=lambda: None)
        m.tk_popup(e.x_root, e.y_root)

    def _entrees_annotation(self, m, annotation):
        n, _rect, genre, contenu, xref = annotation
        nom = NOMS_ANNOTATIONS.get(genre, genre)
        m.add_command(label=f"{nom} : « {contenu[:40]} »" if contenu else nom, state="disabled")
        if genre in ("Text", "FreeText"):
            m.add_command(label="Modifier…", command=lambda: self.modifier_annotation(n, xref, contenu))
        if genre in REDIMENSIONNABLES:
            m.add_command(label="Agrandir", command=lambda: self.redimensionner(n, xref, 1.25))
            m.add_command(label="Réduire", command=lambda: self.redimensionner(n, xref, 0.8))
        m.add_command(label="Supprimer", command=lambda: (self.pdf.supprimer_annotation(n, xref),
                                                          self.apres_modification(page=n, message="Supprimé")))
        m.add_command(label="Astuce : glissez-le pour le déplacer", state="disabled")

    def redimensionner(self, n, xref, facteur):
        self.pdf.redimensionner_annotation(n, xref, facteur)
        self.apres_modification(page=n, message="Taille changée")

    def menu_annotation(self, annotation, e):
        m = self._menu()
        self._entrees_annotation(m, annotation)
        m.tk_popup(e.x_root, e.y_root)

    # ------------------------------------------------------------ tampons, signatures, images

    def menu_tampons(self, n, x, y, e):
        m = self._menu()
        date = datetime.date.today().strftime("%d/%m/%Y")
        for modele in TAMPONS:
            texte = modele.format(date=date)
            m.add_command(label=texte, command=lambda t=texte: self.poser_tampon(n, x, y, t))
        m.add_separator()
        m.add_command(label=f"Date du jour ({date})", command=lambda: self.poser_tampon(n, x, y, date))
        m.add_command(label="Tampon personnalisé…", command=lambda: self.poser_tampon(
            n, x, y, (self.demander_texte("Tampon", "Texte du tampon :") or "").strip().upper()))
        m.tk_popup(e.x_root, e.y_root)

    def poser_tampon(self, n, x, y, texte):
        if not texte:
            return
        self.pdf.ajouter_tampon(n, x, y, texte, self.couleurs["tampon"])
        self.apres_modification(page=n, message=f"▣ Tampon « {texte} » posé (glissez-le pour le déplacer)")

    def signatures(self):
        return [Path(p) for p in self.app.reglages.get("signatures", []) if Path(p).is_file()]

    def menu_signatures(self, n, x, y, e):
        from PIL import Image
        m = self._menu()
        self._images_menu = []
        signatures = self.signatures()
        for k, chemin in enumerate(signatures):
            try:
                apercu = Image.open(chemin).convert("RGBA")
                apercu.thumbnail((px(140), px(44)))
                fond = Image.new("RGBA", apercu.size, (255, 255, 255, 255))
                fond.alpha_composite(apercu)
                image = theme.photo(fond)
                self._images_menu.append(image)
                m.add_command(label=f"  Signature {k + 1}", image=image, compound="left",
                              command=lambda c=chemin: self.poser_image(n, x, y, c, "Signature"))
            except Exception:  # noqa: BLE001
                continue
        if signatures:
            m.add_separator()
        m.add_command(label="✍ Dessiner une nouvelle signature…", command=lambda: self.nouvelle_signature(n, x, y))
        m.add_command(label="🖼 Image depuis un fichier (logo, paraphe scanné, photo)…",
                      command=lambda: self.image_fichier(n, x, y))
        if signatures:
            supprimer = self._menu()
            for k, chemin in enumerate(signatures):
                supprimer.add_command(label=f"Signature {k + 1}", command=lambda c=chemin: self.oublier_signature(c))
            m.add_cascade(label="Supprimer une signature enregistrée", menu=supprimer)
        m.tk_popup(e.x_root, e.y_root)

    def oublier_signature(self, chemin):
        self.app.reglages["signatures"] = [p for p in self.app.reglages.get("signatures", []) if Path(p) != chemin]
        self._sauver_reglages()
        try:
            chemin.unlink()
        except OSError:
            pass
        self.statut("Signature supprimée.")

    def poser_image(self, n, x, y, image, sujet="Image"):
        """Pose une image (fichier ou octets) centrée sur le point, à une taille raisonnable."""
        from PIL import Image
        octets = image if isinstance(image, (bytes, bytearray)) else Path(image).read_bytes()
        im = Image.open(io.BytesIO(octets))
        if im.format not in ("PNG", "JPEG"):
            tampon = io.BytesIO()
            im.convert("RGBA").save(tampon, "PNG")
            octets = tampon.getvalue()
        page = self.pdf.doc[n].rect
        largeur = min(170, page.width * 0.35) if sujet == "Signature" else min(220, page.width * 0.4)
        hauteur = largeur * im.height / max(1, im.width)
        if hauteur > page.height * 0.4:
            largeur, hauteur = largeur * page.height * 0.4 / hauteur, page.height * 0.4
        x0 = min(max(page.x0, x - largeur / 2), page.x1 - largeur)
        y0 = min(max(page.y0, y - hauteur / 2), page.y1 - hauteur)
        self.pdf.ajouter_image(n, (x0, y0, x0 + largeur, y0 + hauteur), bytes(octets), sujet)
        self.apres_modification(page=n, message=("✍ Signature posée" if sujet == "Signature" else "🖼 Image posée")
                                + " — glissez-la pour la déplacer, clic pour l’agrandir ou la réduire")

    def image_fichier(self, n, x, y):
        f = filedialog.askopenfilename(parent=self, title="Image à poser sur la page",
                                       filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tif *.tiff"),
                                                  ("Tous les fichiers", "*.*")])
        if f:
            try:
                self.poser_image(n, x, y, f, "Image")
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Image non utilisable : {e}", parent=self)

    def nouvelle_signature(self, n=None, x=None, y=None):
        """Fenêtre pour signer à la souris, au pavé tactile ou au stylet ; la signature est gardée (PNG
        transparent dans le dossier des réglages) pour les documents suivants."""
        th = self.th
        f, i = self._fenetre("Nouvelle signature")
        tk.Label(i, text="Signez dans le cadre (souris, pavé tactile ou stylet) :", bg=th.carte, fg=th.texte,
                 font=th.f(10), anchor="w").pack(fill="x", pady=(0, px(6)))
        l, h = px(520), px(200)
        c = tk.Canvas(i, width=l, height=h, bg="#ffffff", highlightthickness=1, highlightbackground=th.bordure,
                      cursor="pencil")
        c.pack()
        c.create_line(px(24), h * 0.72, l - px(24), h * 0.72, fill="#d5d9e0", dash=(4, 3))
        c.create_text(px(16), h * 0.72 - px(4), text="✕", fill="#b8bec9", anchor="sw", font=th.f(12))
        traits = []
        encre = {"couleur": "#14286e"}

        def appui(ev):
            traits.append([(ev.x, ev.y)])

        def trace(ev):
            if traits:
                x0, y0 = traits[-1][-1]
                traits[-1].append((ev.x, ev.y))
                c.create_line(x0, y0, ev.x, ev.y, fill=encre["couleur"], width=px(3), capstyle="round",
                              smooth=True, tags="encre")

        def effacer():
            traits.clear()
            c.delete("encre")

        def changer_encre(valeur):
            encre["couleur"] = valeur
            choix.choisir(valeur)
            c.itemconfigure("encre", fill=valeur)
        c.bind("<ButtonPress-1>", appui)
        c.bind("<B1-Motion>", trace)
        options = tk.Frame(i, bg=th.carte)
        options.pack(fill="x", pady=(px(6), 0))
        choix = Selecteur(options, th, [("#14286e", "Encre bleue"), ("#111111", "Encre noire")], "#14286e",
                          changer_encre)
        choix.pack(side="left")
        Bouton(options, th, "Effacer", effacer, "fantome", petit=True).pack(side="right")

        def valider():
            if not traits:
                return
            from PIL import Image, ImageDraw
            k = 3
            image = Image.new("RGBA", (l * k, h * k), (0, 0, 0, 0))
            dessin = ImageDraw.Draw(image)
            couleur = theme.rvb(encre["couleur"]) + (255,)
            largeur = max(3, int(px(3) * k))
            for t in traits:
                points = [(a * k, b * k) for a, b in t]
                if len(points) > 1:
                    dessin.line(points, fill=couleur, width=largeur, joint="curve")
                for a, b in points:  # bouts et coudes arrondis
                    dessin.ellipse((a - largeur / 2, b - largeur / 2, a + largeur / 2, b + largeur / 2), fill=couleur)
            boite = image.getbbox()
            if boite is None:
                return
            marge = 6 * k
            image = image.crop((max(0, boite[0] - marge), max(0, boite[1] - marge), min(l * k, boite[2] + marge),
                                min(h * k, boite[3] + marge)))
            image.thumbnail((1200, 500))
            dossier = theme.dossier_reglages() / "signatures"
            dossier.mkdir(parents=True, exist_ok=True)
            fichier = dossier / f"signature_{datetime.datetime.now():%Y%m%d_%H%M%S}.png"
            image.save(fichier)
            self.app.reglages["signatures"] = self.app.reglages.get("signatures", []) + [str(fichier)]
            self._sauver_reglages()
            f.destroy()
            if n is not None:
                self.poser_image(n, x, y, fichier, "Signature")
            else:
                self.statut("✍ Signature enregistrée : outil « Signature » puis clic sur la page pour la poser.")
        self._boutons_fenetre(f, i, "Enregistrer et poser" if n is not None else "Enregistrer", valider)
        f.unbind("<Return>")
        self._fenetre_signature = (f, c, traits, valider)  # pour l'autotest
        return f

    # ------------------------------------------------------------ formulaire façon Excel (et formulaires PDF)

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

    def remplir_champ(self, champ, valeur=None):
        """Clic sur une case : cocher, choisir, taper (formulaires PDF ordinaires compris)."""
        nom = champ["nom"]
        genre = champ["genre"]
        if genre == "formule":
            erreur = getattr(self.pdf, "erreurs_formules", {}).get(nom)
            self.statut(f"{nom} = {champ['valeur']}   ({champ['formule']})" + (f" — ✗ {erreur}" if erreur else ""))
            return
        if champ.get("lecture_seule"):
            self.statut(f"« {nom} » est en lecture seule.")
            return
        if genre == "case":
            resultats = self.pdf.changer_valeur(nom, not champ["valeur"], xref=champ.get("xref"))
        elif genre == "radio":
            resultats = self.pdf.changer_valeur(nom, True, xref=champ.get("xref"))
        elif genre == "liste" and valeur is None:
            m = self._menu()
            self._var_liste = tk.StringVar(value=champ["valeur"])
            for choix in champ.get("choix") or []:
                m.add_radiobutton(label=choix, value=choix, variable=self._var_liste,
                                  command=lambda c=choix: self.remplir_champ(champ, c))
            if not champ.get("choix"):
                m.add_command(label="(liste vide)", state="disabled")
            m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
            return
        else:
            if valeur is None:
                valeur = self.demander_texte(f"Case {nom}", f"Valeur de « {nom} » :", champ["valeur"])
                if valeur is None:
                    return
            resultats = self.pdf.changer_valeur(nom, valeur, xref=champ.get("xref") if genre == "liste" else None)
        self.oublier_rendus(self.pdf)
        self.mise_en_page()
        calculs = ", ".join(f"{k} = {v}" for k, v in resultats.items())
        self.statut(f"{nom} modifié" + (f" — {calculs}" if calculs else "") + " (pensez à enregistrer)")

    def _entrees_champ(self, m, champ):
        nom = champ["nom"]
        genre = {"case": "case à cocher", "cellule": "cellule", "formule": "formule", "radio": "bouton radio",
                 "liste": "liste de choix"}[champ["genre"]]
        m.add_command(label=f"{nom} ({genre})" + (f" : {champ['formule']}" if champ["formule"] else ""),
                      state="disabled")
        if champ["genre"] != "formule":
            libelle = {"cellule": "Changer la valeur", "case": "Cocher / décocher", "radio": "Choisir",
                       "liste": "Choisir dans la liste"}[champ["genre"]]
            m.add_command(label=libelle, command=lambda: self.remplir_champ(champ))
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
            self.pdf.texte_libre(n, x, y, texte, couleur=self.couleurs["ecrire"])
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
        tk.Label(i, text=info, bg=th.carte, fg=th.texte, font=th.f(10), anchor="w", justify="left").pack(
            fill="x", pady=(0, px(6)))
        zone = tk.Text(i, width=50, height=5, bg=th.carte_haute, fg=th.texte, relief="flat", font=th.f(11),
                       insertbackground=th.texte, highlightthickness=1, highlightbackground=th.bordure,
                       highlightcolor=th.accent, wrap="word")
        zone.pack(fill="both", expand=True)
        zone.insert("1.0", initial)
        zone.tag_add("sel", "1.0", "end-1c")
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
        self._saisie = (f, zone, valider)  # pour l'autotest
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
        etiquettes, rangees = [], []
        for titre in ("Avant", "Après"):  # affichées seulement quand il y a une image (pas de cadres vides)
            ligne_cadre = tk.Frame(cadre, bg=th.carte)
            tk.Label(ligne_cadre, text=titre, width=6, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w").pack(
                side="left")
            e = tk.Label(ligne_cadre, bg="#ffffff", bd=1, relief="solid")
            e.pack(side="left")
            etiquettes.append(e)
            rangees.append(ligne_cadre)
        pdf = self.pdf
        try:
            scan = pdf._image_scan(ligne.page)  # lu ici (fil de la fenêtre) : le calcul ne touche plus au document
        except Exception as e:  # noqa: BLE001
            info.configure(text=f"Aperçu indisponible : {e}")
            return
        etat = {"demande": None, "travail": False, "minuterie": None}

        def poser(rang, image):
            largeur = px(560)
            e = etiquettes[rang]
            k = min(2.0, largeur / max(1, image.width))
            petite = image.resize((max(1, int(image.width * k)), max(1, int(image.height * k))))
            images[e] = theme.photo(petite)
            e.configure(image=images[e])
            if not rangees[rang].winfo_ismapped():
                rangees[rang].pack(fill="x", pady=(px(4), 0))

        def montrer(avant, apres, explication, texte):
            if not cadre.winfo_exists() or texte != valeur.get():
                return
            poser(0, avant)
            poser(1, apres)
            info.configure(text="Aperçu — " + explication)

        try:  # la ligne telle qu'elle est, tout de suite
            _x, cadre_img, image_scan, _q = scan
            kx, ky = image_scan.width / cadre_img.width, image_scan.height / cadre_img.height
            r = ligne.rect
            marge = 5 * ky
            poser(0, image_scan.crop((max(0, int((r.x0 - cadre_img.x0) * kx - marge)),
                                      max(0, int((r.y0 - cadre_img.y0) * ky - marge)),
                                      min(image_scan.width, int((r.x1 - cadre_img.x0) * kx + marge)),
                                      min(image_scan.height, int((r.y1 - cadre_img.y0) * ky + marge)))))
        except Exception:  # noqa: BLE001
            pass

        def calculer():
            texte = etat["demande"]
            etat["travail"] = True
            resultat = {}

            def travail():  # fil de fond : aucun appel à Tk ici (sur Mac, Tk plante s'il est appelé d'un autre fil)
                try:
                    resultat["ok"] = pdf.apercu(ligne, texte, scan=scan)
                except Exception as e:  # noqa: BLE001
                    resultat["erreur"] = f"Aperçu indisponible : {e}"
                resultat["fini"] = True

            def attendre():  # fil de la fenêtre : relève le résultat quand il est prêt
                if not resultat.get("fini"):
                    self.after(80, attendre)
                    return
                etat["travail"] = False
                if not cadre.winfo_exists():
                    return
                if "ok" in resultat:
                    montrer(*resultat["ok"], texte)
                else:
                    info.configure(text=resultat.get("erreur", "Aperçu indisponible"))
                if etat["demande"] != texte:
                    calculer()
            threading.Thread(target=travail, daemon=True).start()
            self.after(80, attendre)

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

    def editer_sur_place(self, bloc, point=None):
        """Clic sur un bloc (outil « Modifier le texte ») : il devient une zone de texte comme dans PowerPoint —
        même police, même place ; ce qu'on tape s'affiche tel qu'il sera écrit ; le cadre se déplace par son bord
        et s'étire par ses poignées. Page scannée : champ posé sur le texte (lettres recopiées du scan)."""
        self.valider_sur_place()
        page = self.pdf.doc[bloc.page]
        if not bloc.scan and not page.rotation:
            try:
                import bloc_texte
                edition = bloc_texte.BlocTexte(self.pdf, bloc)
            except Exception:  # noqa: BLE001 — bloc illisible : le champ simple prend le relais
                edition = None
            if edition is not None:
                return self._editer_bloc(bloc, edition, point)
        self._editer_champ(bloc, point)

    def _editer_champ(self, bloc, point=None):
        """Page scannée : un champ posé sur le texte, à sa taille ; on écrit directement dans la page. Clic à côté
        ou Ctrl+Entrée : appliqué ; Échap : rien ne change."""
        papier, encre = ("#000000", "#eeeeee") if self.nuit.get() else ("#ffffff", "#111111")
        champ = tk.Text(self.toile, bg=papier, fg=encre, relief="flat", bd=0, wrap="none", undo=True,
                        insertbackground=self.th.accent, insertwidth=2, highlightthickness=0, padx=2, pady=0,
                        selectbackground=theme.melange(papier, self.th.accent, 0.3), selectforeground=encre)
        champ.insert("1.0", bloc.texte)
        champ.edit_reset()
        self._sur_place = {"bloc": bloc, "champ": champ, "document": self.pdf, "polices": {}, "largeur": None,
                           "papier": papier, "cadre": None}
        for seq in ("<Control-Return>", "<Control-KP_Enter>") + (("<Command-Return>",) if MAC else ()):
            champ.bind(seq, lambda e: (self.valider_sur_place(), "break")[1])
        champ.bind("<Escape>", lambda e: (self.annuler_sur_place(), "break")[1])
        champ.bind("<KeyRelease>", lambda e: self.placer_sur_place(redessiner=False), add=True)

        def perte(_e=None):  # clic dans une autre partie de la fenêtre : le texte tapé est appliqué
            def verifier():
                sp = self._sur_place
                focus = self._focus()
                if sp is not None and sp["champ"] is champ and focus is not None and focus is not champ:
                    self.valider_sur_place()
            self.after(200, verifier)
        champ.bind("<FocusOut>", perte)
        self.toile.delete("survol")
        self.survol = None
        if bloc.page < len(self.positions):  # le bloc entier à l'écran
            y0, _, _, e = self.positions[bloc.page]
            haut, bas = self.toile.canvasy(0), self.toile.canvasy(self.toile.winfo_height())
            if y0 + bloc.rect.y0 * e < haut + px(10) or y0 + bloc.rect.y1 * e > bas - px(30):
                self.montrer(bloc.page, bloc.rect.y0)
                point = None
        self.placer_sur_place()
        champ.focus_set()
        champ.mark_set("insert", "end-1c")
        if point is not None:
            try:
                champ.update_idletasks()
                x, y = point
                champ.mark_set("insert", f"@{int(x - champ.winfo_x())},{int(y - champ.winfo_y())}")
            except tk.TclError:
                pass
        self.statut(f"Écrivez directement dans la page — tirez le bord du cadre pointillé pour l’élargir ou le "
                    f"rétrécir ; clic à côté ou {CMD}Entrée pour valider, Échap pour annuler.")

    def _police_sur_place(self, bloc, taille_px):
        import tkinter.font as tkfont
        sp = self._sur_place
        cle = round(taille_px)
        if cle not in sp["polices"]:
            nom = (bloc.lignes[0][0].police or "").lower() if bloc.lignes and bloc.lignes[0] else ""
            if any(k in nom for k in ("courier", "mono", "consol")):
                famille = "Courier New" if sys.platform == "win32" else "Courier"
            elif any(k in nom for k in ("times", "serif", "roman", "georgia", "garamond", "cambria", "book")) \
                    and "sans" not in nom:
                famille = "Times New Roman" if sys.platform == "win32" else "Times"
            else:
                famille = "Arial" if sys.platform == "win32" else "Helvetica"
            sp["polices"][cle] = tkfont.Font(family=famille, size=-max(6, cle),
                                             weight="bold" if "bold" in nom or "gras" in nom else "normal")
        return sp["polices"][cle]

    def placer_sur_place(self, redessiner=True):
        """Pose (ou repose, après défilement, zoom, saisie) le champ de modification sur son bloc."""
        sp = self._sur_place
        if sp is None:
            return
        if sp.get("genre") == "bloc":
            return self._placer_bloc()
        b, champ = sp["bloc"], sp["champ"]
        if sp["document"] is not self.pdf or b.page >= len(self.positions):
            return self.annuler_sur_place()
        y0, _, x0, e = self.positions[b.page]
        r = b.rect
        n = max(1, len(b.lignes))
        premiere = b.rect_ligne(0)
        taille = max(4.0, (getattr(b.lignes[0][0], "taille", 0) or (premiere.y1 - premiere.y0) * 0.8)) * e
        police = self._police_sur_place(b, taille)
        interligne = ((b.rect_ligne(n - 1).y0 - premiere.y0) / (n - 1) * e) if n > 1 else police.metrics("linespace")
        ecart = max(0, round(interligne - police.metrics("linespace")))
        if sp["largeur"]:  # cadre élargi ou rétréci à la main : le texte revient à la ligne dans le cadre
            largeur = sp["largeur"] * e
            lignes = self._lignes_sur_place(police, largeur)
            champ.configure(wrap="word")
        else:
            lignes = champ.get("1.0", "end-1c").split("\n")
            largeur = max((r.x1 - r.x0) * e, max(police.measure(l) for l in lignes) + px(14)) + 8
        hauteur = len(lignes) * (police.metrics("linespace") + ecart) + 6
        sp["echelle"], sp["police"] = e, police
        champ.configure(font=police, spacing3=ecart)
        self.toile.delete("sur_place")
        gauche, haut = x0 + r.x0 * e - 4, y0 + premiere.y0 * e - 3
        if sp["largeur"]:  # le texte d'origine, plus large que le cadre, ne doit pas dépasser à côté
            self.toile.create_rectangle(x0 + r.x0 * e - 2, y0 + r.y0 * e - 2, x0 + r.x1 * e + 2, y0 + r.y1 * e + 2,
                                        fill=sp.get("papier", "#ffffff"), outline="", tags="sur_place")
        self.toile.create_window(gauche, haut, window=champ, anchor="nw", width=largeur, height=hauteur,
                                 tags="sur_place")
        # pas de case : le même cadre pointillé qu'au survol, dont on tire le bord droit ou le coin
        sp["cadre"] = (gauche - 3, haut - 3, gauche + largeur + 3, haut + hauteur + 3)
        self._dessiner_cadre(sp["cadre"], "sur_place")

    def _refondre_sur_place(self):
        """Avant de tirer le cadre : les fins de ligne qui ne faisaient que suivre la largeur du bloc (ligne
        presque pleine) deviennent des espaces, pour que le paragraphe se réorganise d'un seul tenant ; les vrais
        retours (lignes courtes, listes) restent."""
        sp = self._sur_place
        b, champ = sp["bloc"], sp["champ"]
        if sp.get("refondu") or champ.get("1.0", "end-1c") != b.texte or len(b.lignes) < 2:
            return
        sp["refondu"] = True
        lignes = b.texte.split("\n")
        if len(lignes) != len(b.lignes):
            return
        largeur = max(1.0, b.rect.x1 - b.rect.x0)
        texte = lignes[0]
        for k in range(1, len(lignes)):
            pleine = b.rect_ligne(k - 1).x1 >= b.rect.x1 - 0.2 * largeur and lignes[k - 1].strip() \
                and lignes[k][:1].strip() and not lignes[k - 1].rstrip().endswith((":", ";"))
            texte += (" " if pleine else "\n") + lignes[k]
        if texte != b.texte:
            champ.delete("1.0", "end")
            champ.insert("1.0", texte)

    def _lignes_sur_place(self, police=None, largeur=None, sp=None):
        """Lignes telles qu'affichées dans le cadre redimensionné (retour à la ligne entre les mots)."""
        sp = sp or self._sur_place
        champ = sp["champ"]
        police = police or sp["police"]
        if largeur is None:
            largeur = sp["largeur"] * sp.get("echelle", 1)
        utile = round(largeur) - 2 * (int(champ["highlightthickness"]) + int(champ["padx"]) + int(champ["bd"]))  # comme Tk
        lignes = []
        for paragraphe in champ.get("1.0", "end-1c").split("\n"):
            courante = ""
            for mot in paragraphe.split(" "):
                essai = mot if not courante else courante + " " + mot
                if courante and police.measure(essai) > utile:
                    lignes.append(courante)
                    courante = mot
                else:
                    courante = essai
            lignes.append(courante)
        return lignes

    def valider_sur_place(self):
        sp, self._sur_place = self._sur_place, None
        if sp is None:
            return
        if sp.get("genre") == "bloc":
            return self._valider_bloc(sp)
        b = sp["bloc"]
        nouveau = sp["champ"].get("1.0", "end-1c")
        if sp["largeur"]:  # cadre redimensionné : les lignes affichées deviennent les lignes du bloc
            nouveau = "\n".join(self._lignes_sur_place(sp["police"], sp=sp))
        try:
            sp["champ"].destroy()
        except tk.TclError:
            pass
        self.toile.delete("sur_place")
        try:
            self.toile.focus_set()
        except tk.TclError:
            pass
        if nouveau == b.texte or sp["document"] is not self.pdf:
            self.statut("Texte inchangé.")
            return
        if b.scan:
            self.statut("Modification du scan : lecture des lettres de la page…")
            self.update_idletasks()
        try:
            if len(b.lignes) == 1 and len(b.lignes[0]) == 1 and "\n" not in nouveau:
                explication = self.pdf.remplacer(b.lignes[0][0], nouveau)
            else:
                explication = self.pdf.remplacer_bloc(b, nouveau)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Modification impossible : {e}", parent=self)
            self.dessiner()
            return
        self.apres_modification(page=b.page, message=f"✓ Texte modifié — {explication} ({CMD}Z pour annuler)")

    def annuler_sur_place(self):
        sp, self._sur_place = self._sur_place, None
        if sp is None:
            return
        if sp.get("genre") == "bloc":
            self._quitter_bloc(sp)
            self.statut("Modification abandonnée.")
            return
        try:
            sp["champ"].destroy()
        except tk.TclError:
            pass
        self.toile.delete("sur_place")
        self.statut("Modification abandonnée.")

    # ------------------------------------------------------------ zone de texte (page numérique)

    POIGNEES = ("hg", "h", "hd", "d", "bd", "b", "bg", "g")

    def _editer_bloc(self, bloc, edition, point=None):
        self._sur_place = sp = {"genre": "bloc", "bloc": bloc, "edition": edition, "document": self.pdf,
                                "fonds": {}, "cadre": None, "visible": True, "minuterie": None}
        tags = self.toile.bindtags()
        if "EditionBloc" not in tags:
            self.toile.bindtags(("EditionBloc",) + tags)
        self.toile.delete("survol")
        self.survol = None
        if bloc.page < len(self.positions):  # le bloc entier à l'écran
            y0, _, _, e = self.positions[bloc.page]
            haut, bas = self.toile.canvasy(0), self.toile.canvasy(self.toile.winfo_height())
            if y0 + bloc.rect.y0 * e < haut + px(10) or y0 + bloc.rect.y1 * e > bas - px(30):
                self.montrer(bloc.page, bloc.rect.y0)
                point = None
        if point is not None:
            edition.aller(edition.indice_sous(*self.vers_page(bloc.page, *point)))
        try:
            sp["barre"] = self._barre_mise_en_forme(sp)
        except Exception:  # noqa: BLE001 — sans barre, la modification du texte reste possible
            sp["barre"] = None
        self.toile.focus_set()
        self._placer_bloc()
        self._clignoter(sp)
        self.statut(f"Écrivez directement : le texte garde la police du PDF. Glissez le bord du cadre pour le "
                    f"déplacer, ses poignées pour l’agrandir ; clic à côté ou {CMD}Entrée pour valider, Échap pour "
                    f"annuler.")

    def _fond_bloc(self, sp, e):
        """Page sans le texte d'origine du bloc (images, traits, autres textes gardés), à l'échelle e."""
        import pymupdf
        from PIL import Image
        cle = round(e, 3)
        if cle not in sp["fonds"]:
            b = sp["bloc"]
            copie = pymupdf.open()
            copie.insert_pdf(self.pdf.doc, from_page=b.page, to_page=b.page)
            p = copie[0]
            for ligne in b.lignes:
                for m in ligne:
                    p.add_redact_annot(pymupdf.Rect(m.rect) + (0.2, 0.5, -0.2, -0.5))
            p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                               text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            pix = p.get_pixmap(matrix=pymupdf.Matrix(e, e), alpha=False)
            sp["fonds"] = {cle: Image.frombytes("RGB", (pix.width, pix.height), pix.samples)}
            copie.close()
        return sp["fonds"][cle]

    def _placer_bloc(self):
        """Dessine la zone de texte telle qu'elle sera écrite : fond de la page, texte dans la police du PDF,
        sélection, curseur, cadre et poignées."""
        import pymupdf
        from PIL import Image
        sp = self._sur_place
        ed, b = sp["edition"], sp["bloc"]
        if sp["document"] is not self.pdf or b.page >= len(self.positions):
            return self.annuler_sur_place()
        y0, _, x0, e = self.positions[b.page]
        page_rect = self.pdf.doc[b.page].rect
        g, h, d, bas = ed.cadre()
        zone = (pymupdf.Rect(b.rect) | pymupdf.Rect(g, h, d, bas)) + (-4, -4, 4, 4)
        zone &= page_rect
        c = self.toile
        c.delete("sur_place")
        if not zone.is_empty:
            fond = self._fond_bloc(sp, e)
            texte = ed.apercu(e, zone)
            gx, hy = int(zone.x0 * e), int(zone.y0 * e)
            morceau = fond.crop((gx, hy, gx + texte.width, hy + texte.height)).convert("RGBA")
            if morceau.size != texte.size:
                texte = texte.resize(morceau.size)
            morceau.alpha_composite(texte)
            image = morceau.convert("RGB")
            if self.nuit.get():
                image = negatif_couleurs(image)
            rects = ed.rectangles_selection()
            if rects:
                accent = Image.new("RGB", image.size, theme.melange("#ffffff", self.th.accent, 0.5))
                masque = Image.new("L", image.size, 0)
                from PIL import ImageDraw
                dessin = ImageDraw.Draw(masque)
                for r in rects:
                    dessin.rectangle((r[0] * e - gx, r[1] * e - hy, r[2] * e - gx, r[3] * e - hy), fill=110)
                image = Image.composite(accent, image, masque)
            sp["photo"] = theme.photo(image)
            c.create_image(x0 + gx, y0 + hy, image=sp["photo"], anchor="nw", tags="sur_place")
        sp["cadre"] = (x0 + g * e - 4, y0 + h * e - 4, x0 + d * e + 4, y0 + bas * e + 4)
        G, H, D, B = sp["cadre"]
        c.create_rectangle(G, H, D, B, outline=self.th.accent, width=1, dash=(4, 2), tags="sur_place")
        t = px(4)
        for (px_, py_) in self._points_poignees(sp["cadre"]).values():
            c.create_rectangle(px_ - t, py_ - t, px_ + t, py_ + t, fill="#ffffff", outline=self.th.accent, width=1.5,
                               tags="sur_place")
        self._placer_barre(sp)
        cx, ch, cb = ed.position(ed.curseur)
        c.create_line(x0 + cx * e, y0 + ch * e, x0 + cx * e, y0 + cb * e, width=max(1, round(e * 0.9)),
                      fill="#eeeeee" if self.nuit.get() else "#111111", tags=("sur_place", "curseur_bloc"),
                      state="normal" if sp["visible"] else "hidden")

    TAILLES = ["7", "8", "9", "10", "10.5", "11", "12", "13", "14", "16", "18", "20", "24", "28", "32", "36", "48"]

    def _barre_mise_en_forme(self, sp):
        """Barre posée au-dessus de la zone de texte : police, taille, gras, italique, alignement, retrait. Sans
        sélection, le choix s'applique à tout le bloc ; avec une sélection, aux lettres choisies."""
        th = self.th
        ed = sp["edition"]
        cadre = tk.Frame(self.toile, bg=th.carte, highlightthickness=1, highlightbackground=th.bordure, padx=px(4),
                         pady=px(3))
        familles = E.familles_disponibles()
        police = tk.StringVar()
        taille = tk.StringVar()
        choix_police = ttk.Combobox(cadre, textvariable=police, values=[l for l, _k in familles], width=16,
                                    state="readonly", font=th.f(9))
        choix_police.pack(side="left")
        choix_taille = ttk.Combobox(cadre, textvariable=taille, values=self.TAILLES, width=5, font=th.f(9))
        choix_taille.pack(side="left", padx=(px(4), px(6)))

        def appliquer(**changes):
            if self._sur_place is not sp:
                return
            try:
                ed.mettre_en_forme(**changes)
            except Exception as e:  # noqa: BLE001
                self.statut(f"Mise en forme impossible : {e}")
            self._placer_bloc()
            self.toile.focus_set()

        def police_choisie(_e=None):
            cle = next((k for l, k in familles if l == police.get()), None)
            if cle:
                appliquer(famille=cle)

        def taille_choisie(_e=None):
            try:
                valeur = float(taille.get().replace(",", "."))
            except ValueError:
                return
            if 3 <= valeur <= 200:
                appliquer(taille=valeur)
        choix_police.bind("<<ComboboxSelected>>", police_choisie)
        choix_taille.bind("<<ComboboxSelected>>", taille_choisie)
        choix_taille.bind("<Return>", lambda e: (taille_choisie(), "break")[1])
        boutons = {}

        def bouton(texte, commande, aide, police_bouton=None):
            b = tk.Label(cadre, text=texte, bg=th.carte, fg=th.texte, font=police_bouton or th.f(10), cursor="hand2",
                         padx=px(5), pady=px(1))
            b.pack(side="left")
            b.bind("<Button-1>", lambda e: commande())
            Infobulle(b, aide, th)
            boutons[aide] = b
            return b

        def basculer(cle):
            _f, gras, italique = ed.style_courant().description()
            appliquer(**{cle: not (gras if cle == "gras" else italique)})
        bouton("G", lambda: basculer("gras"), "Gras", th.f(10, "bold"))
        bouton("I", lambda: basculer("italique"), "Italique", th.f(10, "italic"))
        tk.Frame(cadre, bg=th.bordure, width=1).pack(side="left", fill="y", padx=px(4))

        def aligner(mode):
            if self._sur_place is sp:
                ed.aligner(mode)
                self._placer_bloc()
                self.toile.focus_set()
        alignements = {}
        for texte, mode, aide in (("⇤", "gauche", "Aligné à gauche"), ("↔", "centre", "Centré"),
                                  ("⇥", "droite", "Aligné à droite"), ("☰", "justifie", "Justifié")):
            alignements[mode] = bouton(texte, lambda m=mode: aligner(m), aide)
        tk.Frame(cadre, bg=th.bordure, width=1).pack(side="left", fill="y", padx=px(4))

        def retrait(ecart):
            if self._sur_place is sp:
                ed.changer_retrait(ecart)
                self._placer_bloc()
                self.toile.focus_set()
        bouton("⇠", lambda: retrait(-12), "Réduire le retrait de la première ligne")
        bouton("⇢", lambda: retrait(12), "Retrait de la première ligne (alinéa)")
        return {"cadre": cadre, "police": police, "taille": taille, "alignements": alignements,
                "choix_police": choix_police, "appliquer": appliquer, "aligner": aligner, "retrait": retrait}

    def _placer_barre(self, sp):
        barre = sp.get("barre")
        if barre is None or not sp.get("cadre"):
            return
        ed = sp["edition"]
        style = ed.style_courant()
        famille, _g, _i = style.description()
        if self.focus_get() not in (barre["choix_police"],):
            barre["police"].set(famille)
        taille = round(style.taille, 1)
        barre["taille"].set(str(int(taille)) if taille == int(taille) else str(taille))
        for mode, b in barre["alignements"].items():
            b.configure(bg=self.th.accent_doux if mode == ed.alignement else self.th.carte)
        G, H, _D, B = sp["cadre"]
        c = self.toile
        hauteur = barre["cadre"].winfo_reqheight()
        # au-dessus du cadre ; sous lui s'il touche le haut de la fenêtre
        x, y, ancre = (G, H - px(6), "sw") if H - px(6) - hauteur >= c.canvasy(0) else (G, B + px(6), "nw")
        if c.find_withtag("barre_bloc"):
            c.coords("barre_bloc", x, y)
            c.itemconfigure("barre_bloc", anchor=ancre)
        else:
            c.create_window(x, y, window=barre["cadre"], anchor=ancre, tags="barre_bloc")

    def _points_poignees(self, cadre):
        G, H, D, B = cadre
        mx, my = (G + D) / 2, (H + B) / 2
        return {"hg": (G, H), "h": (mx, H), "hd": (D, H), "d": (D, my), "bd": (D, B), "b": (mx, B), "bg": (G, B),
                "g": (G, my)}

    def _sous_cadre_bloc(self, cx, cy):
        """Poignée (« hg », « d »…), « bord » (déplacer), « dedans » (écrire) ou None (à côté)."""
        sp = self._sur_place
        if sp is None or sp.get("genre") != "bloc" or not sp.get("cadre"):
            return None
        marge = px(6)
        for nom, (x, y) in self._points_poignees(sp["cadre"]).items():
            if abs(cx - x) <= marge and abs(cy - y) <= marge:
                return nom
        G, H, D, B = sp["cadre"]
        if G - marge <= cx <= D + marge and H - marge <= cy <= B + marge:
            if cx < G + marge / 2 or cx > D - marge / 2 or cy < H + marge / 2 or cy > B - marge / 2:
                return "bord"
            return "dedans"
        return None

    CURSEURS_POIGNEES = {"hg": "top_left_corner", "hd": "top_right_corner", "bg": "bottom_left_corner",
                         "bd": "bottom_right_corner", "h": "sb_v_double_arrow", "b": "sb_v_double_arrow",
                         "g": "sb_h_double_arrow", "d": "sb_h_double_arrow", "bord": "fleur", "dedans": "xterm"}
    if sys.platform == "win32":
        CURSEURS_POIGNEES.update({"hg": "size_nw_se", "bd": "size_nw_se", "hd": "size_ne_sw", "bg": "size_ne_sw"})

    def _clic_bloc(self, cx, cy, e):
        """Clic pendant la modification d'une zone de texte. Renvoie False si le clic est à côté (validation)."""
        sp = self._sur_place
        ed = sp["edition"]
        ou = self._sous_cadre_bloc(cx, cy)
        if ou is None:
            return False
        if ou in self.POIGNEES:
            ed.memoriser()
            # écart entre le point saisi et le bord réel : le cadre ne saute pas de sa marge au premier mouvement
            x0, y0 = ed.x0, ed.y0
            x1 = ed.x0 + ed.largeur
            y1 = ed.cadre()[3]
            bx = x0 if "g" in ou else x1
            by = y0 if "h" in ou else y1
            vx, vy = self.vers_page(sp["bloc"].page, cx, cy)
            self.geste = {"genre": "etirer_bloc", "bord": ou, "ecart": (bx - vx, by - vy)}
        elif ou == "bord":
            ed.memoriser()
            self.geste = {"genre": "bouger_bloc", "x": cx, "y": cy, "depart": (ed.x0, ed.y0)}
        else:
            ed.aller(ed.indice_sous(*self.vers_page(sp["bloc"].page, cx, cy)), etendre=bool(e.state & 0x0001))
            self.geste = {"genre": "selection_bloc"}
            sp["visible"] = True
            self._placer_bloc()
        self.toile.focus_set()
        return True

    def _glisser_bloc(self, g, cx, cy):
        sp = self._sur_place
        if sp is None or sp.get("genre") != "bloc":
            return
        ed, n = sp["edition"], sp["bloc"].page
        e = self.positions[n][3]
        if g["genre"] == "etirer_bloc":
            vx, vy = self.vers_page(n, cx, cy)
            dx, dy = g.get("ecart", (0.0, 0.0))
            ed.etirer(g["bord"], vx + dx, vy + dy)
        elif g["genre"] == "bouger_bloc":
            ed.x0 = g["depart"][0] + (cx - g["x"]) / e
            ed.y0 = g["depart"][1] + (cy - g["y"]) / e
        else:
            ed.aller(ed.indice_sous(*self.vers_page(n, cx, cy)), etendre=True)
        self._placer_bloc()

    def _clignoter(self, sp):
        if self._sur_place is not sp:
            return
        sp["visible"] = not sp["visible"]
        try:
            self.toile.itemconfigure("curseur_bloc", state="normal" if sp["visible"] else "hidden")
            sp["minuterie"] = self.after(530, lambda: self._clignoter(sp))
        except tk.TclError:
            pass

    def _touche_bloc(self, e):
        """Clavier pendant la modification d'une zone de texte (comme dans un traitement de texte)."""
        sp = self._sur_place
        if sp is None or sp.get("genre") != "bloc":
            return None
        ed = sp["edition"]
        ks = e.keysym
        maj = bool(e.state & 0x0001)
        ctrl = bool(e.state & 0x0004) or (MAC and bool(e.state & 0x0008))
        altgr = sys.platform == "win32" and bool(e.state & 0x0004) and bool(e.state & 0x20000)
        mod = ctrl and not altgr
        sel = ed.selection()
        if ks == "Escape":
            self.annuler_sur_place()
            return "break"
        if ks in ("Return", "KP_Enter"):
            if mod:
                self.valider_sur_place()
                return "break"
            ed.inserer("\n")
        elif ks == "BackSpace":
            ed.effacer(False, mot=mod)
        elif ks == "Delete":
            ed.effacer(True, mot=mod)
        elif ks in ("Left", "Right"):
            sens = -1 if ks == "Left" else 1
            if sel and not maj:
                ed.aller(sel[0] if sens < 0 else sel[1])
            else:
                ed.aller(ed.limite_mot(ed.curseur, sens) if mod else ed.curseur + sens, maj)
        elif ks in ("Up", "Down"):
            ed.aller_ligne(-1 if ks == "Up" else 1, maj)
        elif ks in ("Home", "End"):
            if mod:
                ed.aller(0 if ks == "Home" else len(ed.lettres), maj)
            else:
                ed.debut_fin_ligne(ks == "End", maj)
        elif mod and ks.lower() in ("a", "c", "x", "v", "z", "y"):
            k = ks.lower()
            if k == "a":
                ed.ancre, ed.curseur = 0, len(ed.lettres)
            elif k in ("c", "x") and sel:
                self.clipboard_clear()
                self.clipboard_append("".join(c for c, _s in ed.lettres[sel[0]:sel[1]]))
                if k == "x":
                    ed.memoriser()
                    ed.effacer_selection()
            elif k == "v":
                try:
                    colle = self.clipboard_get()
                except tk.TclError:
                    colle = ""
                if colle:
                    ed.inserer(colle)
            elif k == "z":
                ed.retablir() if maj else ed.annuler()
            elif k == "y":
                ed.retablir()
        elif e.char and len(e.char) == 1 and ord(e.char) >= 32 and ord(e.char) != 127 and not mod:
            ed.inserer(e.char)
        elif mod or ks.startswith("F") and ks[1:].isdigit():
            # autre raccourci (enregistrer, imprimer…) : le texte tapé est d'abord appliqué
            self.valider_sur_place()
            return None
        else:
            return "break"
        sp["visible"] = True
        self._placer_bloc()
        return "break"

    def _quitter_bloc(self, sp):
        barre = sp.get("barre")
        if barre is not None:
            try:
                barre["cadre"].destroy()
            except tk.TclError:
                pass
        self.toile.delete("barre_bloc")
        if sp.get("minuterie"):
            try:
                self.after_cancel(sp["minuterie"])
            except tk.TclError:
                pass
        tags = self.toile.bindtags()
        if "EditionBloc" in tags:
            self.toile.bindtags(tuple(t for t in tags if t != "EditionBloc"))
        self.toile.delete("sur_place")

    def _valider_bloc(self, sp):
        self._quitter_bloc(sp)
        ed, b = sp["edition"], sp["bloc"]
        if not ed.change or sp["document"] is not self.pdf:
            self.statut("Texte inchangé.")
            return
        try:
            explication = self.pdf.ecrire_bloc(ed)
        except Exception as erreur:  # noqa: BLE001
            messagebox.showerror("Lecteur PDF", f"Modification impossible : {erreur}", parent=self)
            self.dessiner()
            return
        self.apres_modification(page=b.page, message=f"✓ Texte modifié — {explication} ({CMD}Z pour annuler)")

    def modifier_bloc(self, bloc):
        """Clic sur un bloc : une ligne d'un seul morceau garde la fenêtre avec aperçu ; sinon tout le bloc."""
        if len(bloc.lignes) == 1 and len(bloc.lignes[0]) == 1:
            return self.fenetre_modification(bloc.lignes[0][0])
        self.fenetre_bloc(bloc)

    def fenetre_bloc(self, bloc):
        th = self.th
        f = tk.Toplevel(self)
        f.title("Modifier le bloc de texte")
        f.configure(bg=th.fond)
        f.transient(self.winfo_toplevel())
        carte = Carte(f, th, marge=10)
        carte.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        i = carte.interieur
        tk.Label(i, text="Modifier le bloc de texte", bg=th.carte, fg=th.texte, font=th.f(12, "bold"),
                 anchor="w").pack(fill="x")
        if bloc.scan:
            info = ("Page scannée : une ligne du champ = une ligne du bloc (même nombre de lignes) ; seuls les mots "
                    "changés sont réécrits avec les lettres de la page. Pour faire de la place, glissez le bloc "
                    "suivant plus bas.")
        else:
            info = ("Une ligne du champ = une ligne du bloc, dans sa police d’origine. Des lignes en plus sont "
                    "ajoutées dessous, avec le même interligne.")
        tk.Label(i, text=info, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w", justify="left",
                 wraplength=px(560)).pack(fill="x", pady=(0, px(8)))
        largeur = max(40, min(78, max(len(t) for t in bloc.texte.split("\n")) + 2))
        champ = tk.Text(i, width=largeur, height=min(14, len(bloc.lignes) + 1), bg=th.carte_haute, fg=th.texte,
                        relief="flat", insertbackground=th.texte, font=th.f(10), highlightthickness=1, wrap="none",
                        highlightbackground=th.bordure, highlightcolor=th.accent, undo=True, padx=px(6), pady=px(6))
        champ.insert("1.0", bloc.texte)
        champ.pack(fill="both", expand=True)
        champ.focus_set()
        boutons = tk.Frame(i, bg=th.carte)
        boutons.pack(fill="x", pady=(px(10), 0))

        def valider(evenement=None):
            nouveau = champ.get("1.0", "end-1c")
            f.destroy()
            if nouveau == bloc.texte:
                return
            if bloc.scan:
                self.statut("Modification du scan : lecture des lettres de la page…")
                self.update_idletasks()
            try:
                explication = self.pdf.remplacer_bloc(bloc, nouveau)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Modification impossible : {e}", parent=self)
                return
            self.apres_modification(page=bloc.page, message=f"✓ Bloc modifié — {explication}")
            return "break"
        Bouton(boutons, th, "Remplacer", valider, "plein").pack(side="right")
        Bouton(boutons, th, "Annuler", f.destroy, "fantome").pack(side="right", padx=(0, px(6)))
        tk.Label(boutons, text=f"{CMD}Entrée pour valider", bg=th.carte, fg=th.discret, font=th.f(9)).pack(
            side="left")
        for seq in ("<Control-Return>",) + (("<Command-Return>",) if MAC else ()):
            champ.bind(seq, valider)
        f.bind("<Escape>", lambda e: f.destroy())
        f.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - f.winfo_reqwidth()) // 2)
        f.geometry(f"+{x}+{self.winfo_rooty() + px(120)}")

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
