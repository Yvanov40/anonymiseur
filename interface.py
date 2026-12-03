#!/usr/bin/env python3
"""
Interface de l'anonymiseur : glissez-déposez des fichiers ou des dossiers.
Tout est traité sur cet ordinateur. Lancer avec  Anonymiseur.bat  (ou  py interface.py).

Apparence moderne et personnalisable (theme.py) ; mises à jour intégrées (maj.py).
"""
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import echelle  # noqa: E402
import theme  # noqa: E402
from echelle import px  # noqa: E402
from theme import Bouton, Carte, Interrupteur, Selecteur  # noqa: E402

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    GLISSER_OK = True
except ImportError:
    GLISSER_OK = False

MAC = sys.platform == "darwin"
CTRL = "⌘" if MAC else "Ctrl+"  # libellé des raccourcis

TYPES_FICHIERS = [("Documents pris en charge", "*.pdf *.docx *.doc *.xlsx *.xlsm *.xls *.pptx *.pptm *.ppt *.txt *.md *.csv *.png *.jpg *.jpeg *.tif *.tiff"),
                  ("Tous les fichiers", "*.*")]


class Journal:
    """Redirige les messages du moteur vers l'interface."""
    def __init__(self, file):
        self.file = file

    def write(self, texte):
        if texte.strip():
            self.file.put(("journal", texte.rstrip("\n")))

    def flush(self):
        pass


def barre_titre(racine, sombre):
    """Windows 10/11 : barre de titre sombre en mode sombre."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        racine.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(racine.winfo_id())
        valeur = ctypes.c_int(1 if sombre else 0)
        for attribut in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (selon la version de Windows)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribut, ctypes.byref(valeur), ctypes.sizeof(valeur))
    except Exception:  # noqa: BLE001
        pass


class Application:
    def __init__(self):
        self.racine = TkinterDnD.Tk() if GLISSER_OK else tk.Tk()
        from version import NUMERO
        self.numero = NUMERO
        self.racine.title(f"Anonymiseur {NUMERO}")
        echelle.adapter(self.racine)
        self.reglages = theme.charger()
        self.th = theme.Theme(self.reglages, self.racine)
        self.racine.minsize(px(500), px(600))
        self.premier_plan = tk.BooleanVar(value=False)
        self.racine.geometry(self.geometrie_initiale())
        self.racine.protocol("WM_DELETE_WINDOW", self.quitter)
        self.geometrie_anon = None
        self.outil_fenetres = None
        self.resultats = []  # fichiers produits par le dernier traitement (pour Ctrl+C)

        self.file = queue.Queue()        # messages du moteur vers l'interface
        self.travaux = queue.Queue()     # lots de fichiers à traiter
        self.anon = None
        self.moteur_ko = False
        self.dernier_dossier = None
        self.historique = []             # messages du Suivi (réaffichés si l'apparence change)
        self.texte_etat = "Chargement du modèle…"
        self.en_cours = False
        self.maj_info = None             # nouvelle version trouvée
        self.maj_progression = None      # texte affiché pendant le téléchargement
        self.maj_masquee = False
        self.panneau = None              # fenêtre « Personnaliser »
        self.lecteur = None              # fenêtre de relecture des PDF
        self.onglet_actif = "anonymiser"
        self.options_ouvertes = False
        sys.stdout = sys.stderr = Journal(self.file)

        self.salaires = tk.BooleanVar(value=False)
        self.entreprises = tk.BooleanVar(value=False)
        self.mode = tk.StringVar(value="anonymiser")
        self.mode.trace_add("write", lambda *a: self.maj_mode())
        self.cle_memo = None  # dernière clé choisie à la main
        self.texte = tk.BooleanVar(value=False)
        self.lieux = tk.BooleanVar(value=False)
        self.images = tk.BooleanVar(value=False)
        self.noir = tk.BooleanVar(value=False)
        self.garder_nom = tk.BooleanVar(value=False)
        self.garder_logos = tk.BooleanVar(value=False)

        # Raccourcis clavier (une seule fois : ils survivent aux changements d'apparence)
        for sequence in ("<Control-v>", "<Control-V>", "<Shift-Insert>") + (("<Command-v>", "<Command-V>") if MAC else ()):
            self.racine.bind_all(sequence, self.raccourci_coller)
        for sequence in ("<Control-c>", "<Control-C>") + (("<Command-c>", "<Command-C>") if MAC else ()):
            self.racine.bind_all(sequence, self.raccourci_copier)

        self.racine.report_callback_exception = lambda typ, exc, tb: self.signaler_erreur("Erreur", exc)
        self.construire()
        if not GLISSER_OK:
            self.ecrire("Glisser-déposer indisponible. Vous pouvez quand même cliquer dans la zone "
                        "pour choisir des fichiers.", "alerte")
        threading.Thread(target=self.moteur, daemon=True).start()
        self.racine.after(100, self.lire_messages)
        if self.reglages.get("maj_auto") and not os.environ.get("ANONYMISEUR_SANS_MAJ"):
            self.racine.after(3000, lambda: self.verifier_maj(manuel=False))

    # ------------------------------------------------------------ apparence

    def styles(self):
        th = self.th
        st = ttk.Style()
        st.theme_use("clam")
        st.configure(".", background=th.fond, foreground=th.texte, font=th.f(10))
        st.configure("TFrame", background=th.fond)
        st.configure("Vertical.TScrollbar", background=th.neutre_survol, troughcolor=th.carte,
                     bordercolor=th.carte, lightcolor=th.neutre_survol, darkcolor=th.neutre_survol,
                     arrowcolor=th.discret, gripcount=0, arrowsize=px(11))
        st.map("Vertical.TScrollbar", background=[("active", th.accent_doux_survol)])
        st.configure("Accent.Horizontal.TProgressbar", background=th.accent, troughcolor=th.accent_doux,
                     bordercolor=th.fond, lightcolor=th.accent, darkcolor=th.accent, thickness=px(5))

    def appliquer_apparence(self):
        """Réglages modifiés : toute la fenêtre est redessinée avec le nouveau thème."""
        theme.enregistrer(self.reglages)
        theme._cache.clear()
        self.th = theme.Theme(self.reglages, self.racine)
        for w in self.racine.winfo_children():
            if w is not self.panneau:
                w.destroy()
        self.fenetres_a_refaire = True  # l'onglet « Fermer les fenêtres » sera reconstruit à son affichage
        self.construire(rejouer=True)
        if self.onglet_actif == "fenetres":
            self.onglet_actif = "anonymiser"
            self.afficher_onglet("fenetres")
        if self.panneau is not None and self.panneau.winfo_exists():
            self.ouvrir_personnaliser(recreer=True)

    def changer_reglage(self, cle, valeur):
        self.reglages[cle] = valeur
        if cle == "palette":
            self.reglages["accent_perso"] = None
        self.appliquer_apparence()

    # ------------------------------------------------------------ construction

    def construire(self, rejouer=False):
        th = self.th
        self.racine.configure(bg=th.fond)
        barre_titre(self.racine, th.sombre)
        self.styles()

        # Onglets (Windows) : Anonymiser / Fermer les fenêtres
        self.onglets = None
        if sys.platform == "win32":
            haut = tk.Frame(self.racine, bg=th.fond)
            haut.pack(fill="x", padx=px(14), pady=(px(10), 0))
            self.onglets = Selecteur(haut, th, [("anonymiser", "Anonymiser des documents"),
                                                ("fenetres", "Fermer les fenêtres")],
                                     self.onglet_actif, self.afficher_onglet)
            self.onglets.pack(side="left")
        self.page_anon = tk.Frame(self.racine, bg=th.fond)
        self.page_fenetres = tk.Frame(self.racine, bg=th.fond)
        self.page_anon.pack(fill="both", expand=True)

        self.construire_bandeau(self.page_anon)

        # Pied de page : état + « premier plan »
        pied = tk.Frame(self.page_anon, bg=th.fond)
        pied.pack(fill="x", side="bottom", padx=px(18), pady=(0, px(10)))
        self.etat = tk.Label(pied, text=self.texte_etat, bg=th.fond, fg=th.discret, font=th.f(9), anchor="w")
        self.etat.pack(side="left", fill="x", expand=True)
        Interrupteur(pied, th, "Toujours au premier plan", self.premier_plan,
                     commande=lambda: self.racine.attributes("-topmost", self.premier_plan.get())).pack(side="right")

        corps = tk.Frame(self.page_anon, bg=th.fond)
        corps.pack(fill="both", expand=True, padx=px(8), pady=(px(4), 0))

        # Choix du mode
        haut = tk.Frame(corps, bg=th.fond)
        haut.pack(fill="x", padx=px(10), pady=(px(6), 0))
        self.choix_mode = Selecteur(haut, th, [("anonymiser", "Anonymiser"), ("relire", "Relire et comparer"),
                                                ("remettre", "Remettre les noms")],
                                    self.mode.get(), self.mode.set, petit=False)
        self.choix_mode.pack(side="left")
        self.resume = tk.Label(corps, text="", bg=th.fond, fg=th.discret, font=th.f(10), justify="left", anchor="w")
        self.resume.pack(fill="x", padx=px(12), pady=(px(8), 0))
        self.resume.bind("<Configure>", lambda e: self.resume.configure(wraplength=max(200, e.width - 4)))

        # Bannière « nouvelle version » (affichée si besoin)
        self.zone_maj = tk.Frame(corps, bg=th.fond)
        self.zone_maj.pack(fill="x")

        # Zone de dépôt
        self.carte_depot = Carte(corps, th, marge=4)
        self.carte_depot.pack(fill="x")
        self.zone = tk.Canvas(self.carte_depot.interieur, height=px(190), bg=th.carte, highlightthickness=0,
                              cursor="hand2")
        self.zone.pack(fill="both", expand=True)
        self.zone.bind("<Configure>", lambda e: self.dessiner_zone())
        self.zone.bind("<Button-1>", lambda e: self.choisir())
        if GLISSER_OK:
            self.zone.drop_target_register(DND_FILES)
            self.zone.dnd_bind("<<Drop>>", self.deposer)
            self.zone.dnd_bind("<<DropEnter>>", lambda e: self.dessiner_zone(survol=True))
            self.zone.dnd_bind("<<DropLeave>>", lambda e: self.dessiner_zone())

        # Actions : coller / copier / ouvrir le dossier
        actions = tk.Frame(corps, bg=th.fond)
        actions.pack(fill="x", padx=px(10), pady=(px(2), 0))
        Bouton(actions, th, "Coller", self.coller, "plein", icone="📥").pack(side="left", padx=(0, px(8)))
        self.bouton_copier = Bouton(actions, th, "Copier les résultats", self.copier_resultats, "second",
                                    icone="📋")
        self.bouton_copier.pack(side="left", padx=(0, px(8)))
        self.bouton = Bouton(actions, th, "Dossier", self.ouvrir_dossier, "neutre", icone="📂")
        self.bouton.pack(side="left")
        self.bouton_copier.activer(bool(self.resultats))
        self.bouton.activer(bool(self.dernier_dossier))

        # Options (repliables)
        self.carte_options = Carte(corps, th, marge=6)
        self.carte_options.pack(fill="x", pady=(px(4), 0))
        entete = tk.Frame(self.carte_options.interieur, bg=th.carte, cursor="hand2")
        entete.pack(fill="x")
        self._pastille = theme.photo(theme.image_pastille(th.accent_doux, th.carte, px(34), False, th.accent))
        icone = tk.Label(entete, image=self._pastille, text="⚙", compound="center", bg=th.carte, fg=th.accent,
                         font=th.f(12, "bold"), bd=0)
        icone.pack(side="left", padx=(0, px(10)))
        textes = tk.Frame(entete, bg=th.carte)
        textes.pack(side="left", fill="x", expand=True)
        self.titre_options = tk.Label(textes, text="Options", bg=th.carte, fg=th.texte, font=th.f(11, "bold"),
                                      anchor="w")
        self.titre_options.pack(fill="x")
        self.sous_titre_options = tk.Label(textes, text="", bg=th.carte, fg=th.discret, font=th.f(9), anchor="w")
        self.sous_titre_options.pack(fill="x")
        self.chevron = tk.Label(entete, text="", bg=th.carte, fg=th.discret, font=th.f(12))
        self.chevron.pack(side="right")
        for w in (entete, icone, textes, self.titre_options, self.sous_titre_options, self.chevron):
            w.bind("<Button-1>", lambda e: self.basculer_options())
        self.liste_options = tk.Frame(self.carte_options.interieur, bg=th.carte)
        for variable, libelle in (
                (self.salaires, "Masquer aussi les salaires et primes"),
                (self.entreprises, "Laisser les noms d’entreprises visibles"),
                (self.lieux, "Masquer aussi les villes citées seules"),
                (self.images, "PDF : masquer entièrement les images"),
                (self.garder_logos, "Garder les logos, signatures et tampons visibles"),
                (self.noir, "Bandes noires (sans couleurs ni codes)"),
                (self.garder_nom, "Garder le nom de fichier d’origine"),
                (self.texte, "PDF et images : produire un texte")):
            Interrupteur(self.liste_options, th, libelle, variable, commande=self.maj_options).pack(
                fill="x", pady=px(3))
        if self.options_ouvertes:
            self.liste_options.pack(fill="x", pady=(px(10), 0))
        self.maj_options()

        # Barre de progression (affichée pendant un traitement)
        self.bas = tk.Frame(corps, bg=th.fond)
        self.bas.pack(fill="x", side="bottom")
        self.barre = ttk.Progressbar(corps, mode="indeterminate", style="Accent.Horizontal.TProgressbar")

        # Suivi
        carte_suivi = Carte(corps, th, marge=2)
        carte_suivi.pack(fill="both", expand=True, pady=(px(4), px(2)))
        titre = tk.Frame(carte_suivi.interieur, bg=th.carte)
        titre.pack(fill="x", padx=px(6), pady=(px(2), px(4)))
        tk.Label(titre, text="Suivi", bg=th.carte, fg=th.texte, font=th.f(10, "bold")).pack(side="left")
        bloc = tk.Frame(carte_suivi.interieur, bg=th.carte)
        bloc.pack(fill="both", expand=True)
        self.journal = tk.Text(bloc, height=6, bg=th.carte, fg=th.texte, relief="flat", wrap="word",
                               font=th.f(9), padx=px(4), pady=px(2), state="disabled",
                               highlightthickness=0, borderwidth=0, cursor="arrow",
                               selectbackground=th.accent_doux_survol, selectforeground=th.texte,
                               inactiveselectbackground=th.accent_doux)
        self.journal.pack(side="left", fill="both", expand=True)
        defil = ttk.Scrollbar(bloc, command=self.journal.yview)
        defil.pack(side="right", fill="y")
        self.journal.configure(yscrollcommand=defil.set)
        bulle = dict(lmargin1=px(12), lmargin2=px(12), rmargin=px(8), lmargincolor=th.carte,
                     rmargincolor=th.carte, spacing1=px(5), spacing3=px(5))
        self.journal.tag_configure("ok", foreground=th.vert, background=th.vert_doux, **bulle)
        self.journal.tag_configure("alerte", foreground=th.ambre, background=th.ambre_doux, **bulle)
        self.journal.tag_configure("erreur", foreground=th.rouge, background=th.rouge_doux, **bulle)
        self.journal.tag_configure("info", foreground=th.discret, background=th.info_doux, **bulle)
        self.journal.tag_configure("maj", foreground=th.accent, background=th.accent_doux, **bulle)
        self.journal.tag_configure("ecart", font=(th.police, 3))

        self.maj_mode()
        self.afficher_banniere_maj()
        if self.en_cours:
            self.barre.pack(side="bottom", fill="x", padx=px(14), pady=(px(6), px(2)), before=self.bas)
            self.barre.start(12)
        if rejouer:
            for texte, style in self.historique:
                self._inserer(texte, style)

    def construire_bandeau(self, parent):
        """Bandeau en dégradé : titre, version, bouton « Personnaliser »."""
        th = self.th
        h = px(82) + round((th.taille - 1) * px(20))
        self.bandeau = tk.Canvas(parent, height=h, highlightthickness=0, bd=0, bg=th.bandeau_haut)
        self.bandeau.pack(fill="x")

        def dessiner(evenement=None):
            c = self.bandeau
            l = c.winfo_width()
            if l < 10:
                return
            c.delete("all")
            self._degrade = theme.photo(theme.image_degrade(l, h, th.bandeau_haut, th.bandeau_bas))
            c.create_image(0, 0, image=self._degrade, anchor="nw")
            blanc = th.sur_bandeau
            c.create_text(px(20), px(16), text="Anonymiseur", anchor="nw", fill=blanc, font=th.f(18, "bold"))
            c.create_text(px(21), h - px(14), anchor="sw", fill=theme.melange(blanc, th.bandeau_haut, 0.25),
                          font=th.f(9), text="Vos documents restent sur cet ordinateur : rien n’est envoyé sur Internet.")
            # pastille de version + bouton Personnaliser (en haut à droite)
            self._img_version = theme.photo(theme.image_pilule(px(46), px(22), theme.melange(th.bandeau_haut, "#ffffff", 0.2),
                                                               theme.melange(th.bandeau_haut, th.bandeau_bas, 0.8),
                                                               px(11)))
            x = l - px(16)
            bouton = c.create_text(x, px(26), anchor="e", text="⚙  Personnaliser", fill=blanc, font=th.f(10, "bold"))
            x0 = c.bbox(bouton)[0] - px(12)
            c.create_image(x0, px(26), image=self._img_version, anchor="e")
            c.create_text(x0 - px(23), px(26), text=self.numero, fill=blanc, font=th.f(9, "bold"))
            c.tag_bind(bouton, "<Button-1>", lambda e: self.ouvrir_personnaliser())
            c.tag_bind(bouton, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(bouton, "<Leave>", lambda e: c.configure(cursor=""))
        self.bandeau.bind("<Configure>", dessiner)

    # ------------------------------------------------------------ fenêtre, options, presse-papiers

    def zone_travail(self):
        """Partie de l'écran hors barre des tâches : (gauche, haut, droite, bas) en pixels."""
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                r = wintypes.RECT()
                if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):  # SPI_GETWORKAREA
                    return r.left, r.top, r.right, r.bottom
            except Exception:
                pass
        return 0, 0, self.racine.winfo_screenwidth(), self.racine.winfo_screenheight() - 48

    def fichier_reglages(self):
        return theme.dossier_reglages() / "fenetre.json"

    def geometrie_initiale(self):
        """Fenêtre compacte en haut à droite de l'écran (ou là où vous l'aviez laissée)."""
        import json
        g, h, d, b = self.zone_travail()
        try:
            sauve = json.loads(self.fichier_reglages().read_text(encoding="utf-8"))
            m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", sauve.get("geometrie", ""))
            if m:
                l, ha, x, y = map(int, m.groups())
                if l <= d - g and ha <= b - h and g - 20 <= x <= d - 100 and h - 20 <= y <= b - 100:
                    self.premier_plan.set(bool(sauve.get("premier_plan")))
                    self.racine.attributes("-topmost", self.premier_plan.get())
                    return sauve["geometrie"]
        except Exception:
            pass
        marge = px(8)
        largeur = min(px(540), (d - g) // 2)
        hauteur = min(px(860), b - h - 2 * marge - px(32))
        return f"{largeur}x{hauteur}+{d - largeur - marge - px(8)}+{h + marge}"

    def quitter(self):
        import json
        try:
            if self.onglet_actif != "anonymiser" and self.geometrie_anon:
                geometrie = self.geometrie_anon
            else:
                geometrie = self.racine.geometry()
            if self.racine.state() == "normal":
                f = self.fichier_reglages()
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps({"geometrie": geometrie, "premier_plan": self.premier_plan.get()}),
                             encoding="utf-8")
        except Exception:
            pass
        self.racine.destroy()

    def basculer_options(self):
        self.options_ouvertes = not self.options_ouvertes
        if self.options_ouvertes:
            self.liste_options.pack(fill="x", pady=(px(10), 0))
            self.zone.configure(height=px(120))  # on fait de la place pour garder le Suivi visible
        else:
            self.liste_options.pack_forget()
            self.zone.configure(height=px(190))
        self.maj_options()

    def maj_options(self):
        actives = sum(v.get() for v in (self.salaires, self.entreprises, self.lieux, self.images, self.noir,
                                        self.garder_nom, self.texte, self.garder_logos))
        self.chevron.configure(text="▾" if self.options_ouvertes else "▸")
        self.sous_titre_options.configure(text=(f"{actives} option(s) activée(s)" if actives else "Réglage habituel")
                                          + ("" if self.options_ouvertes else " — cliquez pour afficher"))

    def raccourci_coller(self, evenement=None):
        # Dans un champ de saisie (filtre de l'autre onglet…), Ctrl+V garde son rôle habituel
        if isinstance(self.racine.focus_get(), (tk.Entry, ttk.Entry)) or self.onglet_actif != "anonymiser":
            return None
        self.coller()
        return "break"

    def raccourci_copier(self, evenement=None):
        focus = self.racine.focus_get()
        if isinstance(focus, (tk.Entry, ttk.Entry)) or self.onglet_actif != "anonymiser":
            return None
        if focus is self.journal and self.journal.tag_ranges("sel"):
            return None  # texte sélectionné dans le Suivi : copie normale du texte
        self.copier_resultats()
        return "break"

    def coller(self):
        import presse_papiers
        chemins = presse_papiers.fichiers_copies(self.racine)
        if not chemins:
            self.ecrire("Rien à coller : copiez d’abord des fichiers ou un dossier dans l’Explorateur ou le Finder "
                        f"(clic droit > Copier, ou {CTRL}C), puis revenez ici et faites {CTRL}V.", "info")
            return
        self.ajouter(chemins)

    def copier_resultats(self):
        import presse_papiers
        fichiers = [f for f in self.resultats if Path(f).exists()]
        if not fichiers:
            self.ecrire("Rien à copier pour l’instant : les fichiers produits pourront être copiés "
                        "après un traitement.", "info")
            return
        try:
            ok = presse_papiers.copier_fichiers(fichiers, self.racine)
        except Exception as e:
            ok = False
            self.ecrire(f"✗ Copie impossible ({e})")
        if ok:
            self.ecrire(f"📋 {len(fichiers)} fichier(s) copié(s) : collez-les ({CTRL}V) dans un dossier, "
                        "un e-mail ou Teams.", "info")
            self.afficher_etat(f"{len(fichiers)} fichier(s) dans le presse-papiers.")

    def afficher_etat(self, texte):
        self.texte_etat = texte
        try:
            self.etat.configure(text=texte)
        except tk.TclError:
            pass

    def maj_mode(self):
        if not hasattr(self, "choix_mode"):
            return
        remettre = self.mode.get() == "remettre"
        self.choix_mode.choisir(self.mode.get())
        self.resume.configure(text=(
            "Les étiquettes [P1], [PERSONNE_1]… redeviennent les vrais noms." if remettre else
            "Déposez des PDF, Word, Excel ou PowerPoint : ils s’ouvrent ensemble avec le caviardage proposé et "
            "la table de correspondance, pour corriger en direct avant d’exporter (même code partout)."
            if self.mode.get() == "relire" else
            "Glissez, collez ou choisissez des documents : les originaux ne sont "
            "pas modifiés, les résultats vont dans « Anonymisés »."))
        self.dessiner_zone()

    def dessiner_zone(self, survol=False):
        th = self.th
        z = self.zone
        try:
            z.delete("all")
        except tk.TclError:
            return
        l, h = z.winfo_width(), z.winfo_height()
        if l < 20 or h < 20:
            return
        z.configure(bg=th.carte)
        k = px(1000) / 1000
        r = px(max(6, th.rayon))
        x0, y0, x1, y1 = 4 * k, 4 * k, l - 4 * k, h - 4 * k
        points = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
                  x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        z.create_polygon(points, smooth=True, fill=th.accent_doux if survol else th.carte_haute,
                         outline=th.accent if survol else theme.melange(th.accent, th.carte, 0.55),
                         dash=(7, 5), width=max(1, round(2 * k)))

        remettre = self.mode.get() == "remettre"
        if self.mode.get() == "relire":
            texte = "Déposez les documents à relire ensemble" if GLISSER_OK else "Cliquez pour choisir"
        elif remettre:
            texte = "Déposez les documents à remettre en clair" if GLISSER_OK else "Cliquez pour choisir"
        else:
            texte = "Déposez vos fichiers ou dossiers ici" if GLISSER_OK else "Cliquez pour choisir vos fichiers"
        sous = f"ou cliquez pour les choisir, ou {CTRL}V" if GLISSER_OK else f"ou {CTRL}V après avoir copié des fichiers"
        cx = l // 2
        if h < 160 * k:  # zone réduite (options dépliées) : texte seul
            z.create_text(cx, h // 2 - 11 * k, text=texte, fill=th.texte, font=th.f(12, "bold"),
                          width=max(120, l - 40), justify="center")
            z.create_text(cx, h // 2 + 13 * k, text=sous, fill=th.discret, font=th.f(9))
            return
        # Une petite page : certaines lignes de texte, d'autres caviardées (couleurs des codes)
        haut = max(14 * k, h // 2 - 84 * k)
        self._page = theme.photo(theme.image_carte(int(64 * k), int(80 * k), th, th.carte, th.carte_haute if not survol
                                                   else th.accent_doux, ombre=True, rayon=6))
        z.create_image(cx, haut + 40 * k, image=self._page)
        lignes = [(0, 30, th.bordure), (0, 40, th.bordure), (22, 40, th.accent), (0, 34, th.bordure),
                  (0, 16, th.second), (20, 40, th.bordure), (0, 28, th.rouge)]
        for i, (a, b, couleur) in enumerate(lignes):
            y = haut + (16 + i * 8) * k
            z.create_rectangle(cx + (a - 20) * k, y, cx + (b - 20) * k, y + 4 * k, fill=couleur, outline="")
        z.create_text(cx, haut + 104 * k, text=texte, fill=th.texte, font=th.f(13, "bold"), width=max(120, l - 40),
                      justify="center")
        z.create_text(cx, haut + 128 * k, text=sous, fill=th.discret, font=th.f(9))
        z.create_text(cx, haut + 150 * k, width=max(120, l - 40), justify="center",
                      text=("Word · Excel · PowerPoint · texte — avec [P1], [PERSONNE_1]…" if remettre
                            else "PDF · Word · Excel · PowerPoint — un caviardage commun" if self.mode.get() == "relire"
                            else "PDF · Word · Excel · PowerPoint · images · texte"),
                      fill=th.accent, font=th.f(9, "bold"))

    def ecrire(self, texte, style=None):
        if style is None:
            style = ("ok" if texte.startswith("✓") else "alerte" if "⚠" in texte
                     else "erreur" if texte.startswith("✗") else "info")
        self.historique.append((texte, style))
        del self.historique[:-400]
        self._inserer(texte, style)

    def _inserer(self, texte, style):
        try:
            self.journal.configure(state="normal")
            if self.journal.index("end-1c") != "1.0":
                self.journal.insert("end", "\n", "ecart")
            self.journal.insert("end", texte + "\n", style)
            self.journal.see("end")
            self.journal.configure(state="disabled")
        except tk.TclError:
            pass

    # ------------------------------------------------------------ fichiers

    def choisir(self):
        if self.mode.get() == "relire" and self.afficher_lecteur():
            return
        fichiers = filedialog.askopenfilenames(title="Choisir les documents à anonymiser", filetypes=TYPES_FICHIERS)
        if fichiers:
            self.ajouter(fichiers)

    def deposer(self, evenement):
        self.dessiner_zone()
        self.ajouter(self.racine.tk.splitlist(evenement.data))

    def ajouter(self, chemins):
        if self.moteur_ko:
            self.ecrire("✗ Fichiers non traités : l’outil n’est pas complètement installé (voir plus haut).")
            return
        if self.mode.get() == "remettre":
            return self.ajouter_remise(chemins)
        if self.mode.get() == "relire":
            return self.ajouter_relecture(chemins)
        from anonymiser import FORMATS, FORMATS_TEXTE, est_un_resultat, NOM_CLE
        extensions = set(FORMATS) | set(FORMATS_TEXTE)
        fichiers, ignores = [], []
        for c in map(Path, chemins):
            if not c.exists():
                # Glissé depuis un e-mail, un zip ou un navigateur : ce n'est pas encore un vrai fichier
                self.ecrire(f"✗ {c.name or c} : fichier introuvable sur le disque. S’il vient d’un e-mail, "
                            "d’un zip ou du navigateur, enregistrez-le d’abord dans un dossier, "
                            "puis déposez-le depuis ce dossier.")
                continue
            if c.is_dir():
                # Dossier : on ne reprend pas les résultats déjà produits (« Anonymisés », « _anonymise »…)
                for f in sorted(c.rglob("*")):
                    if f.is_file() and f.suffix.lower() in extensions and not f.name.startswith("~$"):
                        (ignores if est_un_resultat(f) else fichiers).append(f)
                continue
            # Fichier déposé à la main : traité, sauf si c'est lui-même un résultat de l'outil
            if c.name == NOM_CLE:
                self.ecrire(f"✗ {c.name} : c’est la clé de pseudonymes, elle n’est jamais anonymisée.")
            elif c.name.startswith("~$"):
                self.ecrire(f"✗ {c.name} : fichier temporaire de Word ou Excel, ignoré.")
            elif c.suffix.lower() not in extensions:
                self.ecrire(f"✗ {c.name} : format non pris en charge")
            elif re.search(r"_(anonymise|caviarde|clair)(_INCOMPLET)?$", c.stem):
                self.ecrire(f"✗ {c.name} : c’est déjà un résultat de l’outil, il n’est pas retraité. "
                            "Déposez l’original.")
            else:
                fichiers.append(c)
        if ignores:
            self.ecrire(f"{len(ignores)} fichier(s) déjà anonymisé(s) ignoré(s) dans ce dossier.", "info")
        if not fichiers:
            self.ecrire("Aucun document à traiter dans ce dépôt.", "info")
            return
        options = dict(salaires=self.salaires.get(), entreprises=self.entreprises.get(),
                       garder_nom=self.garder_nom.get(),
                       texte=self.texte.get(), lieux=self.lieux.get(),
                       images=self.images.get(), noir=self.noir.get(), garder_logos=self.garder_logos.get())
        self.travaux.put(("anonymiser", fichiers, options))
        self.ecrire(f"{len(fichiers)} fichier(s) ajouté(s).", "info")

    def options(self):
        return dict(salaires=self.salaires.get(), entreprises=self.entreprises.get(),
                    garder_nom=self.garder_nom.get(), texte=self.texte.get(), lieux=self.lieux.get(),
                    images=self.images.get(), noir=self.noir.get(), garder_logos=self.garder_logos.get())

    def ajouter_relecture(self, chemins):
        """Mode « Relire » : PDF, Word, Excel, PowerPoint déposés s'ouvrent ensemble dans le lecteur."""
        from relecture import EXTENSIONS
        pdfs = []
        for c in map(Path, chemins):
            candidats = sorted(x for x in c.rglob("*") if x.suffix.lower() in EXTENSIONS) if c.is_dir() else [c]
            for f in candidats:
                if f.suffix.lower() not in EXTENSIONS:
                    self.ecrire(f"✗ {f.name} : la relecture prend les PDF, Word, Excel et PowerPoint "
                                "(utilisez « Anonymiser » pour les autres).")
                elif (f.exists() and not f.name.startswith("~$")
                      and not re.search(r"_(caviarde|anonymise)(_INCOMPLET)?$", f.stem)):
                    pdfs.append(f)
        if not pdfs:
            self.ecrire("Aucun document à relire dans ce dépôt.", "info")
            return
        if self.lecteur is not None and self.lecteur.winfo_exists():
            # relecture déjà ouverte : les PDF y sont ajoutés et comparés avec ceux déjà ouverts
            self.afficher_lecteur()
            self.lecteur.ajouter_fichiers(pdfs)
            return
        self.travaux.put(("relire", pdfs, self.options()))
        self.ecrire(f"{len(pdfs)} document(s) à relire : analyse en cours…", "info")

    def ajouter_remise(self, chemins):
        """Mode « Remettre les vrais noms » : chaque document est associé à sa clé de pseudonymes."""
        from anonymiser import NOM_CLE, DOSSIER_CLAIR, chercher_cle
        extensions = {".txt", ".md", ".csv", ".docx", ".xlsx", ".xlsm", ".pptx", ".pptm", ".doc", ".xls", ".ppt"}
        travaux = []
        for c in map(Path, chemins):
            candidats = sorted(c.rglob("*")) if c.is_dir() else [c]
            for f in candidats:
                if not f.is_file() or f.name == NOM_CLE or DOSSIER_CLAIR in f.parts or f.stem.endswith("_clair"):
                    continue
                if f.suffix.lower() not in extensions:
                    if not c.is_dir():
                        self.ecrire(f"✗ {f.name} : impossible de remettre les noms dans ce format "
                                    "(un PDF caviardé a été réellement effacé : utilisez l’original).")
                    continue
                cle = chercher_cle(f) or self.cle_memo
                if cle is None:
                    choix = filedialog.askopenfilename(
                        title=f"Clé de pseudonymes pour « {f.name} »", initialdir=str(f.parent),
                        filetypes=[("Clé de pseudonymes", "*.json")])
                    if not choix:
                        self.ecrire(f"✗ {f.name} : aucune clé choisie.")
                        continue
                    cle = self.cle_memo = Path(choix)
                travaux.append((f, cle))
        if travaux:
            self.travaux.put(("remettre", travaux, None))
            self.ecrire(f"{len(travaux)} fichier(s) à remettre en clair.", "info")

    def ouvrir_dossier(self):
        if not self.dernier_dossier:
            return
        if sys.platform == "win32":
            os.startfile(self.dernier_dossier)
        else:
            subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(self.dernier_dossier)])

    # ------------------------------------------------------------ traitement (en arrière-plan)

    def moteur(self):
        try:
            from anonymiser import Anonymiseur
            self.anon = Anonymiseur()
            from anonymiser import VERSION
            self.file.put(("journal", f"Version de l’outil : {VERSION} (dossier : {ICI})"))
            self.file.put(("etat", "Prêt."))
        except SystemExit as e:
            self.moteur_ko = True
            self.file.put(("journal", f"✗ {e}"))
            self.file.put(("etat", "Le modèle n’a pas pu être chargé : fermez la fenêtre après l’installation."))
            return
        except Exception as e:
            self.moteur_ko = True
            self.file.put(("journal", f"✗ Erreur au démarrage : {e}"))
            return

        from anonymiser import traiter_fichier, remettre_noms, resume, chemin_cle
        while True:
            genre, fichiers, options = self.travaux.get()
            self.file.put(("nouveau_lot", None))
            self.file.put(("debut", None))
            if genre == "relire":
                self.anon.configurer(inclure_org=not options["entreprises"], masquer_salaires=options["salaires"],
                                     inclure_lieux=options["lieux"])
                self.anon.couleurs, self.anon.images_entieres = not options["noir"], options["images"]
                self.anon.logos = not options.get("garder_logos")
                self.anon.noms_produits = set()
                try:
                    import relecture
                    session = relecture.Session(self.anon, fichiers, journal=lambda t: self.file.put(("journal", t)))
                    session.analyser(progression=lambda t: self.file.put(("etat", t)))
                    if session.analyses:
                        self.file.put(("relecture", session))
                        self.file.put(("etat", "Relecture ouverte : corrigez puis « Exporter les documents »."))
                except Exception as e:
                    self.file.put(("erreur", ("Relecture impossible", e)))
                self.file.put(("fin", None))
                continue
            if genre == "ajouter_relecture":
                session, chemins = fichiers
                try:
                    preparation = session.preparer_ajout(chemins, progression=lambda t: self.file.put(("etat", t)))
                except Exception as e:
                    preparation = None
                    self.file.put(("erreur", ("Ajout à la relecture impossible", e)))
                self.file.put(("relecture_ajout", preparation))
                self.file.put(("fin", None))
                continue
            if genre == "exporter_relecture":
                session = fichiers
                try:
                    produits = session.exporter(journal=lambda t: self.file.put(("journal", t)))
                    for produit in produits:
                        self.file.put(("dossier", produit.parent))
                        self.file.put(("resultat", produit))
                    self.file.put(("export_relecture", produits))
                except Exception as e:
                    self.file.put(("erreur", ("Export impossible", e)))
                    self.file.put(("export_relecture", []))
                self.file.put(("fin", None))
                continue
            if genre == "remettre":
                for i, (f, cle) in enumerate(fichiers, 1):
                    self.file.put(("etat", f"Remise en clair {i}/{len(fichiers)} : {f.name}"))
                    try:
                        sortie, n, inconnues = remettre_noms(f, cle)
                        self.file.put(("journal", f"✓ {f.name} → {sortie.name} ({n} étiquettes remplacées)"))
                        if inconnues:
                            self.file.put(("journal", "  ⚠ Étiquettes absentes de cette clé : "
                                                      + ", ".join(sorted(inconnues)[:8])))
                        self.file.put(("dossier", sortie.parent))
                        self.file.put(("resultat", sortie))
                    except Exception as e:
                        self.file.put(("journal", f"✗ {f.name} : {e}"))
                self.file.put(("fin", None))
                continue

            self.anon.configurer(inclure_org=not options["entreprises"], masquer_salaires=options["salaires"],
                                 inclure_lieux=options["lieux"])
            self.anon.couleurs, self.anon.images_entieres = not options["noir"], options["images"]
            self.anon.logos = not options.get("garder_logos")
            cles = set()
            self.anon.noms_produits = set()
            for i, f in enumerate(fichiers, 1):
                self.file.put(("etat", f"Traitement {i}/{len(fichiers)} : {f.name}"))
                try:
                    sortie, n, alertes = traiter_fichier(f, self.anon, texte=options["texte"],
                                                         anonymiser_nom=not options["garder_nom"])
                    self.file.put(("journal", f"✓ {f.name} → {sortie.name} ({n} éléments masqués)"))
                    self.file.put(("journal", f"  {resume(self.anon)}"))
                    if alertes:
                        self.file.put(("journal", f"  ⚠ Données sensibles possibles, à relire à la main : "
                                                  f"{', '.join(sorted(alertes))}"))
                    self.file.put(("dossier", sortie.parent))
                    self.file.put(("resultat", sortie))
                    cles.add(chemin_cle(f, sortie.parent))
                except SystemExit as e:  # par ex. Tesseract absent
                    self.file.put(("journal", f"✗ {f.name} : {e}"))
                except Exception as e:
                    self.file.put(("journal", f"✗ {f.name} : erreur ({e})"))
            for cle in sorted(cles):
                self.file.put(("journal", f"🔑 Clé de pseudonymes à jour : {cle}. Elle contient les vrais noms : "
                                          "envoyez les fichiers anonymisés, jamais le dossier entier. "
                                          "Supprimer le dossier « Anonymisés » efface tout."))
            self.file.put(("fin", None))

    def signaler_erreur(self, contexte, exc=None):
        """Toute erreur est affichée dans le Suivi et gardée dans erreurs.txt (pour le diagnostic)."""
        import traceback
        detail = traceback.format_exc() if exc is None else "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__))
        try:
            import datetime
            f = theme.dossier_reglages() / "erreurs.txt"
            f.parent.mkdir(parents=True, exist_ok=True)
            with open(f, "a", encoding="utf-8") as sortie:
                sortie.write(f"\n--- {datetime.datetime.now():%d/%m/%Y %H:%M} {self.numero} : {contexte}\n{detail}")
            ou = f" (détail dans {f})"
        except Exception:
            ou = ""
        derniere = detail.strip().splitlines()[-1] if detail.strip() else str(exc)
        self.ecrire(f"✗ {contexte} : {derniere}{ou}")

    def ouvrir_lecteur(self, session):
        import lecteur
        try:
            self.lecteur = lecteur.Lecteur(self, session)
        except Exception as e:
            self.lecteur = None
            self.signaler_erreur("La fenêtre de relecture n’a pas pu s’ouvrir", e)
            return
        self.afficher_lecteur()
        self.ecrire(f"✓ Relecture ouverte dans la fenêtre « Relecture » ({len(session.analyses)} document(s)). "
                    "Si vous ne la voyez pas, cliquez dans la zone de dépôt ou sur l’icône dans la barre des tâches.")

    def afficher_lecteur(self):
        """Fenêtre de relecture devant toutes les autres (elle s'ouvre souvent après plusieurs minutes d'OCR)."""
        l = self.lecteur
        if l is None or not l.winfo_exists():
            return False
        l.deiconify()
        l.lift()
        l.attributes("-topmost", True)
        l.after(800, lambda: l.winfo_exists() and l.attributes("-topmost", False))
        l.focus_force()
        return True

    def lire_messages(self):
        try:
            self._lire_messages()
        finally:
            self.racine.after(100, self.lire_messages)  # la lecture des messages ne s'arrête jamais

    def _lire_messages(self):
        while True:
            try:
                genre, valeur = self.file.get_nowait()
            except queue.Empty:
                return
            try:
                self._traiter_message(genre, valeur)
            except tk.TclError:
                pass
            except Exception as e:
                self.signaler_erreur(f"Erreur d’affichage ({genre})", e)

    def _traiter_message(self, genre, valeur):
        if genre == "journal":
            self.ecrire(valeur)
        elif genre == "etat":
            self.afficher_etat(valeur)
            if self.lecteur is not None and self.lecteur.winfo_exists():
                self.lecteur.progression(valeur)
        elif genre == "relecture_ajout":
            if self.lecteur is not None and self.lecteur.winfo_exists():
                self.lecteur.ajout_termine(valeur)
        elif genre == "dossier":
            self.dernier_dossier = valeur
            self.bouton.activer(True)
        elif genre == "resultat":
            self.resultats.append(valeur)
            self.bouton_copier.activer(True)
        elif genre == "nouveau_lot":
            self.resultats = []
        elif genre == "debut":
            self.en_cours = True
            self.barre.pack(side="bottom", fill="x", padx=px(14), pady=(px(6), px(2)), before=self.bas)
            self.barre.start(12)
        elif genre == "fin" and self.travaux.empty():
            self.en_cours = False
            self.barre.stop()
            self.barre.pack_forget()
            if self.mode.get() == "relire" and self.lecteur is not None and self.lecteur.winfo_exists():
                self.afficher_etat("Relecture ouverte dans sa fenêtre : corrigez puis « Exporter les documents ».")
            else:
                self.afficher_etat(f"Terminé. {CTRL}C pour copier les fichiers produits.")
        elif genre == "erreur":
            self.signaler_erreur(*valeur)
        elif genre == "relecture":
            self.ouvrir_lecteur(valeur)
        elif genre == "export_relecture":
            if self.lecteur is not None and self.lecteur.winfo_exists():
                self.lecteur.export_termine(valeur)
        elif genre == "maj_trouvee":
            self.maj_info, self.maj_masquee = valeur, False
            self.afficher_banniere_maj()
        elif genre == "maj_progression":
            self.maj_progression = valeur
            self.afficher_banniere_maj()
        elif genre == "maj_installer":
            self.installer_maj(valeur)

    # ------------------------------------------------------------ onglets

    def afficher_onglet(self, cle):
        if cle == self.onglet_actif or cle not in ("anonymiser", "fenetres"):
            return
        self.onglet_actif = cle
        if self.onglets is not None:
            self.onglets.choisir(cle)
        if cle == "fenetres":
            if self.racine.state() == "normal":
                self.geometrie_anon = self.racine.geometry()
                g, h, d, b = self.zone_travail()
                largeur = min(px(1100), d - g - px(16))
                hauteur = min(max(self.racine.winfo_height(), px(760)), b - h - px(40))
                x = min(max(g, self.racine.winfo_x()), d - largeur - px(8))
                self.racine.geometry(f"{largeur}x{hauteur}+{x}+{max(h, self.racine.winfo_y())}")
            self.page_anon.pack_forget()
            self.page_fenetres.pack(fill="both", expand=True)
            if self.outil_fenetres is None or getattr(self, "fenetres_a_refaire", False):
                self.fenetres_a_refaire = False
                import fenetres
                th = self.th
                # l'outil « Fermer les fenêtres » prend les couleurs du thème choisi
                fenetres.FOND, fenetres.CARTE, fenetres.BORDURE = th.fond, th.carte, th.bordure
                fenetres.TEXTE, fenetres.DISCRET = th.texte, th.discret
                fenetres.BLEU, fenetres.BLEU_SURVOL = th.accent, th.accent_survol
                fenetres.OR, fenetres.OR_SURVOL = th.second, th.second_survol
                fenetres.GRIS, fenetres.GRIS_SURVOL = th.neutre, th.neutre_survol
                fenetres.POLICES_PREFEREES = (th.police,)
                self.outil_fenetres = fenetres.Application(self.racine, parent=self.page_fenetres)
            else:
                self.outil_fenetres.en_affichage()
        else:
            self.page_fenetres.pack_forget()
            self.page_anon.pack(fill="both", expand=True)
            if self.geometrie_anon and self.racine.state() == "normal":
                self.racine.geometry(self.geometrie_anon)

    # ------------------------------------------------------------ mises à jour

    def verifier_maj(self, manuel=True):
        """Demande à GitHub s'il existe une version plus récente (en arrière-plan)."""
        def travail():
            import maj
            try:
                info = maj.nouvelle_version()
            except Exception as e:  # noqa: BLE001
                if manuel:
                    self.file.put(("journal", f"⚠ Impossible de vérifier les mises à jour ({e}). Vérifiez la "
                                              f"connexion à Internet, ou ouvrez {maj.PAGE}"))
                return
            if info:
                self.file.put(("maj_trouvee", info))
            elif manuel:
                self.file.put(("journal", f"✓ Vous avez la dernière version ({self.numero})."))
        if manuel:
            self.ecrire("Recherche d’une mise à jour…", "info")
        threading.Thread(target=travail, daemon=True).start()

    def afficher_banniere_maj(self):
        """Bannière « Nouvelle version » en haut de la fenêtre (comme une notification)."""
        try:
            for w in self.zone_maj.winfo_children():
                w.destroy()
        except tk.TclError:
            return
        info = self.maj_info
        if not info or self.maj_masquee:
            return
        th = self.th
        carte = Carte(self.zone_maj, th, couleur=th.accent_doux, marge=6, bord=False)
        carte.pack(fill="x", pady=(px(4), 0))
        fond = th.accent_doux
        tk.Label(carte.interieur, text=f"Nouvelle version : v{info['numero']}", bg=fond, fg=th.accent,
                 font=th.f(13, "bold"), anchor="w").pack(fill="x")
        if self.maj_progression:
            texte = self.maj_progression
        elif info.get("fichier"):
            texte = (f"Vous avez la {self.numero}. Télécharger la nouvelle version et l’installer par-dessus ? "
                     "Vos réglages et vos clés de pseudonymes sont conservés.")
        else:
            texte = (f"Vous avez la {self.numero}. Aucun fichier d’installation pour cet ordinateur : "
                     "ouvrez la page des versions.")
        message = tk.Label(carte.interieur, text=texte, bg=fond, fg=th.texte, font=th.f(10), anchor="w",
                           justify="left")
        message.pack(fill="x", pady=(px(4), px(8)))
        message.bind("<Configure>", lambda e: message.configure(wraplength=max(200, e.width - 4)))
        boutons = tk.Frame(carte.interieur, bg=fond)
        boutons.pack(fill="x")
        if self.maj_progression is None:
            if info.get("fichier"):
                Bouton(boutons, th, "Télécharger et installer", self.telecharger_maj, "plein",
                       icone="⬇").pack(side="right")
            else:
                Bouton(boutons, th, "Ouvrir la page", lambda: self.ouvrir_lien(info["page"]), "plein").pack(side="right")
            Bouton(boutons, th, "Plus tard", self.masquer_maj, "fantome").pack(side="right", padx=(0, px(6)))

    def masquer_maj(self):
        self.maj_masquee = True
        self.afficher_banniere_maj()

    def ouvrir_lien(self, url):
        import webbrowser
        webbrowser.open(url)

    def telecharger_maj(self):
        info = self.maj_info

        def travail():
            import maj

            def progression(fait, total):
                pourcent = f" — {fait * 100 // total} %" if total else ""
                self.file.put(("maj_progression", f"Téléchargement de {info['fichier']['name']} : "
                                                  f"{fait / 1e6:.0f} Mo{pourcent}"))
            try:
                chemin = maj.telecharger(info["fichier"], progression=progression)
            except Exception as e:  # noqa: BLE001
                self.file.put(("maj_progression", None))
                self.file.put(("journal", f"✗ Téléchargement impossible ({e}). Vous pouvez aussi l’installer "
                                          f"depuis {info['page']}"))
                return
            self.file.put(("maj_installer", chemin))
        self.maj_progression = "Téléchargement…"
        self.afficher_banniere_maj()
        threading.Thread(target=travail, daemon=True).start()

    def installer_maj(self, chemin):
        import maj
        if self.en_cours:
            self.maj_progression = "Téléchargée. L’installation démarrera quand le traitement en cours sera fini."
            self.afficher_banniere_maj()
            self.racine.after(2000, lambda: self.installer_maj(chemin))
            return
        try:
            resultat = maj.lancer_installation(chemin)
        except Exception as e:  # noqa: BLE001
            self.ecrire(f"✗ Installation impossible ({e}). Le fichier est ici : {chemin}")
            return
        if resultat == "installation":
            self.maj_progression = "Installation en cours : l’Anonymiseur va se fermer puis se rouvrir tout seul."
            self.afficher_banniere_maj()
            self.racine.after(1500, self.quitter)
        else:
            self.maj_progression = (f"Image disque ouverte ({Path(chemin).name}) : glissez l’Anonymiseur dans "
                                    "Applications pour remplacer l’ancienne version, puis rouvrez-le.")
            self.afficher_banniere_maj()

    # ------------------------------------------------------------ personnaliser

    def ouvrir_personnaliser(self, recreer=False):
        """Panneau de réglages de l'apparence et des mises à jour (les changements s'appliquent tout de suite)."""
        position = None
        if self.panneau is not None and self.panneau.winfo_exists():
            if not recreer:
                self.panneau.lift()
                self.panneau.focus_force()
                return
            position = self.panneau.geometry()
            self.panneau.destroy()
        th = self.th
        p = self.panneau = tk.Toplevel(self.racine)
        p.title("Personnaliser l’Anonymiseur")
        p.configure(bg=th.fond)
        p.transient(self.racine)
        p.resizable(False, True)
        barre_titre(p, th.sombre)
        if position:
            p.geometry(position)
        else:
            x = self.racine.winfo_rootx() - px(400)
            p.geometry(f"{px(430)}x{min(px(820), self.racine.winfo_screenheight() - px(80))}+{max(0, x)}+"
                       f"{self.racine.winfo_rooty()}")
        r = self.reglages
        # contenu défilable (petits écrans, grande taille de texte)
        toile = tk.Canvas(p, bg=th.fond, highlightthickness=0, bd=0)
        defil = ttk.Scrollbar(p, command=toile.yview)
        toile.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        toile.pack(side="left", fill="both", expand=True)
        contenu = tk.Frame(toile, bg=th.fond)
        fenetre = toile.create_window(0, 0, window=contenu, anchor="nw")
        contenu.bind("<Configure>", lambda e: toile.configure(scrollregion=toile.bbox("all")))
        toile.bind("<Configure>", lambda e: toile.itemconfigure(fenetre, width=e.width))

        def molette(e):
            if e.widget.winfo_toplevel() is p:
                toile.yview_scroll(int(-e.delta / (1 if MAC else 120)) or (-1 if e.num == 4 else 1), "units")
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            p.bind_all(sequence, molette, add="+")
        p.bind("<Destroy>", lambda e: e.widget is p and [p.unbind_all(q) for q in
                                                        ("<MouseWheel>", "<Button-4>", "<Button-5>")])
        parent_panneau = p
        p = contenu

        def section(titre, sous=None):
            c = Carte(p, th, marge=8)
            c.pack(fill="x", padx=px(6), pady=(px(2), 0))
            tk.Label(c.interieur, text=titre, bg=th.carte, fg=th.texte, font=th.f(11, "bold"),
                     anchor="w").pack(fill="x")
            if sous:
                tk.Label(c.interieur, text=sous, bg=th.carte, fg=th.discret, font=th.f(9), anchor="w",
                         justify="left", wraplength=px(340)).pack(fill="x")
            corps = tk.Frame(c.interieur, bg=th.carte)
            corps.pack(fill="x", pady=(px(8), 0))
            return corps

        tk.Label(p, text="Personnaliser", bg=th.fond, fg=th.texte, font=th.f(16, "bold"), anchor="w").pack(
            fill="x", padx=px(18), pady=(px(14), 0))
        tk.Label(p, text="Les changements s’appliquent tout de suite et sont gardés pour la prochaine fois.",
                 bg=th.fond, fg=th.discret, font=th.f(9), anchor="w").pack(fill="x", padx=px(18), pady=(0, px(4)))

        s = section("Apparence")
        Selecteur(s, th, [("clair", "Clair"), ("sombre", "Sombre"), ("auto", "Comme le système")], r["mode"],
                  lambda v: self.changer_reglage("mode", v)).pack(anchor="w")

        s = section("Couleurs", "Couleur principale des boutons et du bandeau.")
        grille = tk.Frame(s, bg=th.carte)
        grille.pack(anchor="w")
        self._pastilles = []
        for i, (cle, (nom, accent, second)) in enumerate(theme.PALETTES.items()):
            choisie = r["palette"] == cle and not r.get("accent_perso")
            img = theme.photo(theme.image_pastille(accent, th.carte, px(36), choisie, th.texte))
            self._pastilles.append(img)
            cellule = tk.Frame(grille, bg=th.carte)
            cellule.grid(row=i // 4, column=i % 4, padx=px(4), pady=px(2))
            pastille = tk.Label(cellule, image=img, bg=th.carte, cursor="hand2", bd=0)
            pastille.pack()
            libelle = tk.Label(cellule, text=nom, bg=th.carte, fg=th.texte if choisie else th.discret,
                               font=th.f(8, "bold") if choisie else th.f(8))
            libelle.pack()
            for w in (pastille, libelle):
                w.bind("<Button-1>", lambda e, c=cle: self.changer_reglage("palette", c))
        ligne = tk.Frame(s, bg=th.carte)
        ligne.pack(fill="x", pady=(px(8), 0))

        def couleur_perso():
            from tkinter import colorchooser
            choix = colorchooser.askcolor(color=th.accent, parent=parent_panneau, title="Couleur principale")
            if choix and choix[1]:
                self.reglages["accent_perso"] = choix[1]
                self.appliquer_apparence()
        Bouton(ligne, th, "Autre couleur…", couleur_perso, "neutre", petit=True, icone="🎨").pack(side="left")
        if r.get("accent_perso"):
            tk.Label(ligne, text=f"  {r['accent_perso']}", bg=th.carte, fg=th.accent, font=th.f(9, "bold")).pack(
                side="left")

        s = section("Texte")
        tk.Label(s, text="Police", bg=th.carte, fg=th.discret, font=th.f(9), anchor="w").pack(fill="x")
        Selecteur(s, th, [("moderne", "Moderne"), ("elegante", "Élégante (Garamond)")], r["police"],
                  lambda v: self.changer_reglage("police", v)).pack(anchor="w", pady=(px(2), px(8)))
        tk.Label(s, text="Taille", bg=th.carte, fg=th.discret, font=th.f(9), anchor="w").pack(fill="x")
        Selecteur(s, th, [("normale", "Normale"), ("grande", "Grande"), ("tres_grande", "Très grande")], r["taille"],
                  lambda v: self.changer_reglage("taille", v)).pack(anchor="w", pady=(px(2), 0))

        s = section("Formes")
        Selecteur(s, th, [("carres", "Angles droits"), ("doux", "Arrondis"), ("ronds", "Très arrondis")],
                  r["arrondis"], lambda v: self.changer_reglage("arrondis", v)).pack(anchor="w", pady=(0, px(8)))
        self.var_ombres = tk.BooleanVar(value=r["ombres"])
        Interrupteur(s, th, "Ombres sous les cartes", self.var_ombres,
                     commande=lambda: self.changer_reglage("ombres", self.var_ombres.get())).pack(fill="x")

        s = section("Mises à jour", "Seule la question « quelle est la dernière version ? » est posée à GitHub : "
                                    "aucun document ni aucune donnée n’est envoyé.")
        self.var_maj = tk.BooleanVar(value=r["maj_auto"])

        def basculer_maj():
            self.reglages["maj_auto"] = self.var_maj.get()
            theme.enregistrer(self.reglages)
        Interrupteur(s, th, "Rechercher une nouvelle version au démarrage", self.var_maj,
                     commande=basculer_maj).pack(fill="x", pady=(0, px(8)))
        Bouton(s, th, "Rechercher maintenant", self.verifier_maj, "doux", petit=True, icone="🔄").pack(anchor="w")

        bas = tk.Frame(p, bg=th.fond)
        bas.pack(fill="x", padx=px(18), pady=px(12))

        def retablir():
            maj_auto = self.reglages.get("maj_auto", True)
            self.reglages = dict(theme.DEFAUT, maj_auto=maj_auto)
            self.appliquer_apparence()
        Bouton(bas, th, "Fermer", parent_panneau.destroy, "plein").pack(side="right")
        Bouton(bas, th, "Rétablir l’apparence d’origine", retablir, "fantome", petit=True).pack(side="left")

    def lancer(self):
        self.racine.mainloop()


if __name__ == "__main__":
    import lancer as _lanceur
    _lanceur.main()
