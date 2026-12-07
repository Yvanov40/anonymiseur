"""Onglet « Lecteur PDF » : plusieurs PDF ouverts (arborescence repliable), lire, sélectionner et copier le texte,
chercher, naviguer (signets, liens, présentation), commenter, surligner / souligner / barrer, dessiner, tampons,
signatures et images, organiser les pages (glisser, pivoter, supprimer, insérer), fractionner une page, rendre un
scan cherchable (OCR), modifier le texte en gardant la police d'origine (voir edition_pdf.py), annuler / rétablir,
imprimer. Conçu pour servir de lecteur PDF par défaut."""
import datetime
import io
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import edition_pdf as E
import theme
from echelle import px
from theme import Bouton, Carte, Selecteur

MAC = sys.platform == "darwin"
CMD = "⌘" if MAC else "Ctrl+"
OUTILS = [("lire", "Lire, sélectionner et copier le texte"), ("texte", "Modifier le texte"),
          ("surligner", "Surligner"), ("souligner", "Souligner"), ("barrer", "Barrer"), ("note", "Note"),
          ("ecrire", "Ajouter du texte"), ("dessin", "Dessiner à main levée"), ("cadre", "Cadre"),
          ("cercle", "Cercle"), ("fleche", "Flèche"), ("tampon", "Tampon"), ("signer", "Signature ou image"),
          ("fractionner", "Fractionner la page"), ("formulaire", "Formulaire")]
ICONES = {"lire": "↖", "texte": "✎", "surligner": "🖍", "souligner": "U", "barrer": "S", "note": "💬",
          "ecrire": "T", "dessin": "✏", "cadre": "▭", "cercle": "◯", "fleche": "➚", "tampon": "▣",
          "signer": "✍", "fractionner": "✂", "formulaire": "☑"}
STYLE_ICONE = {"souligner": ("underline",), "barrer": ("overstrike",), "ecrire": ("bold",)}
AIDE_OUTILS = {
    "lire": "Lecture. Glissez sur le texte pour le sélectionner (Ctrl+C pour copier, clic droit pour surligner…), "
            "glissez un commentaire, un tampon ou une signature pour le déplacer.",
    "texte": "Survolez un texte puis cliquez pour le modifier. Pages scannées : le texte est d’abord lu par OCR.",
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

    def montrer(self):
        self.minuterie = None
        try:
            f = tk.Toplevel(self.widget)
            f.wm_overrideredirect(True)
            tk.Label(f, text=self.texte, bg=self.th.carte_haute, fg=self.th.texte, font=self.th.f(9), bd=1,
                     relief="solid", padx=px(6), pady=px(3)).pack()
            f.geometry(f"+{self.widget.winfo_rootx() + self.widget.winfo_width() + px(4)}"
                       f"+{self.widget.winfo_rooty()}")
            self.fenetre = f
        except tk.TclError:
            self.fenetre = None

    def sortir(self, evenement=None):
        if self.minuterie:
            self.widget.after_cancel(self.minuterie)
            self.minuterie = None
        if self.fenetre is not None:
            try:
                self.fenetre.destroy()
            except tk.TclError:
                pass
            self.fenetre = None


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
        self.construire()
        if app.document_pdf is not None and app.document_pdf not in app.documents_pdf:
            app.documents_pdf.append(app.document_pdf)
        if self.pdf is not None:
            self.apres_ouverture()
        else:
            self.after(50, self.mise_en_page)
        self.after(1200, self.verifier_lecteur_par_defaut)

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
        b_menu = Bouton(outils, th, "Menu", lambda: self.menu_principal(b_menu), "fantome", petit=True, icone="☰")
        b_menu.pack(side="left", padx=(0, px(6)))
        Bouton(outils, th, "Ouvrir", self.choisir, "plein", petit=True, icone="📂").pack(side="left")
        b_recents = Bouton(outils, th, "▾", lambda: self.menu_recents(b_recents), "fantome", petit=True)
        b_recents.pack(side="left", padx=(0, px(6)))
        Infobulle(b_recents, "Fichiers récents", th)
        for texte, commande, variante, icone in (
                ("Enregistrer", self.enregistrer, "neutre", "💾"), ("Enregistrer sous", self.enregistrer_sous, "fantome", None),
                ("Imprimer", self.imprimer, "fantome", "🖨"), ("Fermer", lambda: self.fermer_document(), "fantome", None)):
            Bouton(outils, th, texte, commande, variante, petit=True, icone=icone).pack(side="left", padx=(0, px(6)))
        Bouton(outils, th, "Anonymiser ces PDF", self.anonymiser, "plein", petit=True, icone="🕶").pack(side="right")
        self.bouton_defaut = Bouton(outils, th, "Lecteur PDF par défaut", self.devenir_lecteur_par_defaut, "doux",
                                    petit=True, icone="★")
        Infobulle(self.bouton_defaut, "Ouvrir tous les PDF de l’ordinateur avec l’Anonymiseur", th)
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
        bas = tk.Frame(self, bg=th.fond)
        bas.pack(fill="x", side="bottom", padx=px(14), pady=(px(2), px(8)))
        self.etat = tk.Label(bas, text="Ouvrez ou déposez un ou plusieurs PDF.", bg=th.fond, fg=th.discret,
                             font=th.f(9), anchor="w")
        self.etat.pack(side="left", fill="x", expand=True)

        corps = tk.Frame(self, bg=th.fond)
        corps.pack(fill="both", expand=True, padx=px(8))
        # arborescence : PDF (repliables) et leurs pages, ou signets du PDF affiché
        gauche = Carte(corps, th, marge=2)
        gauche.pack(side="left", fill="y")
        entete = tk.Frame(gauche.interieur, bg=th.carte)
        entete.pack(fill="x", pady=(0, px(4)))
        tk.Label(entete, text="Documents", bg=th.carte, fg=th.texte, font=th.f(10, "bold"), anchor="w").pack(
            side="left")
        tk.Checkbutton(entete, text="Tout replier", variable=self.tout_replier, command=self.basculer_tout,
                       bg=th.carte, fg=th.discret, selectcolor=th.carte_haute, activebackground=th.carte,
                       activeforeground=th.texte, font=th.f(9), bd=0, highlightthickness=0).pack(side="right")
        self.choix_panneau = Selecteur(gauche.interieur, th, [("pages", "Pages"), ("signets", "Signets")], "pages",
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

        # pages
        centre = Carte(corps, th, marge=2)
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
                w.dnd_bind("<<Drop>>", lambda e: self.ouvrir_depot(self.tk.splitlist(e.data)))
        except Exception:  # noqa: BLE001
            pass

    def construire_palette(self, parent):
        """Palette verticale des outils (icônes, bulle d'aide au survol) et choix de la couleur."""
        th = self.th
        self.palette = tk.Frame(parent, bg=th.carte)
        self.palette.pack(side="left", fill="y", padx=(0, px(6)))
        self.boutons_outils = {}
        separations = {"surligner", "note", "dessin", "tampon", "fractionner"}
        for cle, libelle in OUTILS:
            if cle in separations:
                tk.Frame(self.palette, bg=th.bordure, height=1).pack(fill="x", pady=px(3), padx=px(4))
            b = tk.Label(self.palette, text=ICONES[cle], width=2, font=th.f(12, *STYLE_ICONE.get(cle, ())),
                         bg=th.carte, fg=th.texte, cursor="hand2", pady=px(1))
            b.pack(pady=px(1))
            b.bind("<Button-1>", lambda e, c=cle: self.choisir_outil(c))
            b.bind("<Enter>", lambda e, c=cle: self._survol_outil(c, True), add="+")
            b.bind("<Leave>", lambda e, c=cle: self._survol_outil(c, False), add="+")
            Infobulle(b, libelle, th)
            self.boutons_outils[cle] = b
        tk.Frame(self.palette, bg=th.bordure, height=1).pack(fill="x", pady=px(3), padx=px(4))
        self.pastille = tk.Canvas(self.palette, width=px(26), height=px(26), bg=th.carte, highlightthickness=0,
                                  cursor="hand2")
        self.pastille.pack(pady=px(2))
        self.pastille.bind("<Button-1>", self.menu_couleur)
        Infobulle(self.pastille, "Couleur et épaisseur de l’outil", th)
        self._peindre_palette()

    def _survol_outil(self, cle, dessus):
        b = self.boutons_outils[cle]
        if cle != self.outil:
            b.configure(bg=self.th.neutre if dessus else self.th.carte)

    def _peindre_palette(self):
        th = self.th
        for cle, b in self.boutons_outils.items():
            actif = cle == self.outil
            b.configure(bg=th.accent if actif else th.carte, fg=th.sur_accent if actif else th.texte)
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
        return "#202124" if self.nuit.get() else theme.melange(self.th.fond, self.th.texte, 0.06)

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

    def menu_principal(self, bouton):
        m = self._menu()
        fichier = self._menu()
        fichier.add_command(label="Ouvrir…", accelerator=f"{CMD}O", command=self.choisir)
        recents = self._menu()
        self._remplir_recents(recents)
        fichier.add_cascade(label="Récents", menu=recents)
        fichier.add_command(label="Enregistrer", accelerator=f"{CMD}S", command=self.enregistrer)
        fichier.add_command(label="Enregistrer sous…", command=self.enregistrer_sous)
        fichier.add_command(label="Imprimer…", accelerator=f"{CMD}P", command=self.imprimer)
        fichier.add_separator()
        fichier.add_command(label="Fermer le PDF", accelerator=f"{CMD}W", command=self.fermer_document)
        m.add_cascade(label="Fichier", menu=fichier)
        edition = self._menu()
        edition.add_command(label="Annuler", accelerator=f"{CMD}Z", command=self.annuler)
        edition.add_command(label="Rétablir", accelerator=f"{CMD}Y", command=self.retablir)
        edition.add_separator()
        edition.add_command(label="Copier le texte sélectionné", accelerator=f"{CMD}C", command=self.copier)
        edition.add_command(label="Sélectionner tout le texte de la page", accelerator=f"{CMD}A",
                            command=self.tout_selectionner)
        edition.add_command(label="Chercher…", accelerator=f"{CMD}F", command=self.focus_recherche)
        m.add_cascade(label="Édition", menu=edition)
        document = self._menu()
        document.add_command(label="Propriétés…", command=self.fenetre_proprietes)
        document.add_command(label="Réduire la taille (copie plus légère)…", command=self.reduire)
        document.add_command(label="Protéger par mot de passe (copie)…", command=self.proteger)
        images = self._menu()
        images.add_command(label="Toutes les pages en PNG…", command=lambda: self.exporter_images("png"))
        images.add_command(label="Toutes les pages en JPEG…", command=lambda: self.exporter_images("jpg"))
        images.add_command(label="Page affichée en PNG…", command=lambda: self.exporter_images("png", True))
        document.add_cascade(label="Exporter en images", menu=images)
        document.add_separator()
        document.add_command(label="Extraire des pages…", command=self.extraire)
        document.add_command(label="Insérer un PDF après la page affichée…", command=self.ajouter_pdf)
        document.add_command(label="Rendre cherchable (OCR des pages scannées)", command=self.rendre_cherchable)
        document.add_command(label="Ajouter un signet pour la page affichée…", command=self.ajouter_signet)
        m.add_cascade(label="Document", menu=document)
        affichage = self._menu()
        self._remplir_affichage(affichage)
        m.add_cascade(label="Affichage", menu=affichage)
        aller = self._menu()
        aller.add_command(label="Première page", accelerator="Début", command=lambda: self.aller_page(0))
        aller.add_command(label="Page précédente", accelerator="Page préc.", command=lambda: self.page_voisine(-1))
        aller.add_command(label="Page suivante", accelerator="Page suiv.", command=lambda: self.page_voisine(1))
        aller.add_command(label="Dernière page", accelerator="Fin", command=lambda: self.aller_page(10 ** 9))
        aller.add_command(label="Revenir en arrière", accelerator="Retour arrière", command=self.revenir)
        m.add_cascade(label="Aller à", menu=aller)
        m.add_separator()
        m.add_command(label="★ Faire de l’Anonymiseur mon lecteur PDF par défaut…",
                      command=self.devenir_lecteur_par_defaut)
        m.add_command(label="Raccourcis clavier…", command=self.aide_raccourcis)
        self._sous(m, bouton)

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

    def menu_recents(self, bouton):
        m = self._menu()
        self._remplir_recents(m)
        self._sous(m, bouton)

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
        if document is not self.pdf:
            self.memoriser()
            self.app.document_pdf = document
            self.apres_ouverture()
        self.montrer(page)
        self.dessiner_vignettes()

    def apres_ouverture(self):
        self.images.clear()
        self._infos.clear()
        self.resultats, self.rang = [], -1
        self.survol = None
        self.selection = []
        self.historique = []
        self.toile.yview_moveto(0)
        self.mise_en_page()
        if self.panneau == "signets":
            self.remplir_signets()
        if self.pdf is not None:
            self.statut(f"{self.pdf.chemin.name} : {len(self.pdf)} page(s). {AIDE_OUTILS[self.outil]}")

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
        if getattr(document, "converti_depuis", None):
            import conversion_pdf
            conversion_pdf.nettoyer(document.chemin)
        if document is self.pdf:
            self.app.document_pdf = self.documents[min(rang, len(self.documents) - 1)] if self.documents else None
            self.apres_ouverture()
        self.dessiner_vignettes()

    def enregistrer(self, document=None):
        document = document or self.pdf
        if document is None:
            return
        if getattr(document, "converti_depuis", None):  # PDF issu d'une conversion : choisir où l'enregistrer
            return self.enregistrer_sous(document)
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
        origine = getattr(document, "converti_depuis", None)
        f = filedialog.asksaveasfilename(parent=self, title="Enregistrer le PDF sous", defaultextension=".pdf",
                                         initialfile=(origine.stem + ".pdf") if origine else
                                         document.chemin.stem + "_modifie.pdf",
                                         initialdir=str((origine or document.chemin).parent),
                                         filetypes=[("PDF", "*.pdf")])
        if f:
            temporaire = document.chemin if origine else None
            try:
                document.enregistrer(f)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Lecteur PDF", f"Enregistrement impossible : {e}", parent=self)
                return
            if origine:
                document.converti_depuis = None
                import conversion_pdf
                conversion_pdf.nettoyer(temporaire)
            self.ajouter_recent(document.chemin)
            self.statut(f"✓ Enregistré : {Path(f).name}")
            self.mise_en_page()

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
            self.bouton_defaut.pack(side="right", padx=(0, px(8)))

    def devenir_lecteur_par_defaut(self):
        import systeme_pdf
        try:
            message = systeme_pdf.devenir_lecteur_par_defaut(self.pdf.chemin if self.pdf is not None else None)
        except Exception as e:  # noqa: BLE001
            message = f"Impossible : {e}"
        messagebox.showinfo("Lecteur PDF par défaut", message, parent=self)
        if systeme_pdf.est_lecteur_par_defaut():
            self.bouton_defaut.pack_forget()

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
        if self.panneau == "signets":
            self.remplir_signets()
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
                                         initialfile=self.pdf.chemin.stem + "_extrait.pdf", filetypes=[("PDF", "*.pdf")])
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
        try:
            self.etat.configure(text=texte)
        except tk.TclError:
            pass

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
        self.titre.configure(text=self.pdf.chemin.name + (" — modifié" if self.pdf.modifie else ""))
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
            c.create_text(l / 2, h / 2 - px(14), text="Ouvrez des PDF, ou déposez-les ici", fill=self.th.texte,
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
        self.toile.create_rectangle(x0 + r.x0 * e - 3, y0 + r.y0 * e - 3, x0 + r.x1 * e + 3, y0 + r.y1 * e + 3,
                                    outline=self.th.accent, width=2, dash=(4, 2), tags=tag)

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
        if panneau == "signets":
            self.cadre_pages.pack_forget()
            self.cadre_signets.pack(fill="both", expand=True)
            self.remplir_signets()
        else:
            self.cadre_signets.pack_forget()
            self.cadre_pages.pack(fill="y", expand=True)
            self.dessiner_vignettes()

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
            m.add_command(label="🔖 Ajouter un signet pour cette page…", command=lambda: self.ajouter_signet(n))
            m.add_separator()
            m.add_command(label="Astuce : glissez une vignette pour la déplacer (ou la copier dans un autre PDF)",
                          state="disabled")
        m.tk_popup(e.x_root, e.y_root)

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
        self.pdf.marquer_selection(self.selection, genre, self.couleurs[genre])
        nom = {"surligner": "surligné", "souligner": "souligné", "barrer": "barré"}[genre]
        self.apres_modification(page=-1, message=f"✓ Texte {nom}")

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
        self.outil = outil
        self.edition.set(outil == "texte")
        self._peindre_palette()
        self.survol = None
        curseurs = {"texte": "xterm", "note": "hand2", "surligner": "xterm", "souligner": "xterm", "barrer": "xterm",
                    "ecrire": "xterm", "dessin": "pencil", "cadre": "crosshair", "cercle": "crosshair",
                    "fleche": "crosshair", "tampon": "hand2", "signer": "hand2", "fractionner": "sb_v_double_arrow",
                    "formulaire": "crosshair"}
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
        cible = self.ligne_sous(self.toile.canvasx(e.x), self.toile.canvasy(e.y))
        nouvelle = cible if isinstance(cible, E.Ligne) else None
        if nouvelle is not self.survol:
            self.survol = nouvelle
            self.toile.delete("survol")
            if nouvelle is not None:
                self.encadrer(nouvelle, "survol")

    def clic(self, e):
        self.geste = None
        self.toile.focus_set()
        if self.pdf is None:
            return self.choisir()
        cx, cy = self.toile.canvasx(e.x), self.toile.canvasy(e.y)
        point = self.point_page(e.x, e.y)
        outil = self.outil
        if outil == "texte":
            cible = self.ligne_sous(cx, cy)
            if isinstance(cible, tuple):
                return self.lire_scan(cible[1])
            if cible is not None:
                self.fenetre_modification(cible)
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
        elif outil in ("cadre", "cercle", "fleche", "formulaire"):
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
        """Outil Lire : double-clic = sélectionner le mot."""
        self.geste = None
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
        if genre in ("selection", "marquer", "deplacer") and not g["bouge"]:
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
        elif genre in ("cadre", "cercle", "fleche", "formulaire"):
            c.delete("trace")
            options = {"outline": couleur_hexa(self.couleur_outil()) if genre != "formulaire" else self.th.second,
                       "width": 2, "tags": "trace"}
            if genre == "formulaire":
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
