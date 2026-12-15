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
from tkinter import filedialog, messagebox, ttk

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import echelle  # noqa: E402
import icones  # noqa: E402
import theme  # noqa: E402
from echelle import px  # noqa: E402
from theme import Bouton, Carte, Interrupteur, Selecteur  # noqa: E402

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD  # noqa: F401 (DND_FILES : utilisé par lecteur.py)
    GLISSER_OK = True
except ImportError:
    GLISSER_OK = False

MAC = sys.platform == "darwin"
CTRL = "⌘" if MAC else "Ctrl+"  # libellé des raccourcis

TYPES_FICHIERS = [("Documents pris en charge", "*.pdf *.docx *.doc *.xlsx *.xlsm *.xls *.pptx *.pptm *.ppt *.txt *.md *.csv *.png *.jpg *.jpeg *.tif *.tiff"),
                  ("Tous les fichiers", "*.*")]


class ElementRail(tk.Frame):
    """Commande de la colonne de gauche : icône dessinée et texte cliquables, grisés quand elle n'est pas
    disponible."""

    def __init__(self, parent, th, icone, texte, commande, fond, aide=None):
        import inspect
        self.th, self.commande, self.fond, self.actif, self.nom_icone = th, commande, fond, True, icone
        super().__init__(parent, bg=fond, cursor="hand2")
        self.icone = tk.Label(self, image=icones.icone(icone, th.accent, px(17)), bg=fond, width=px(22))
        self.icone.pack(side="left", padx=(px(4), px(7)), pady=px(4))
        self.texte = tk.Label(self, text=texte, bg=fond, fg=th.texte, font=th.f(10), anchor="w")
        self.texte.pack(side="left", fill="x", expand=True, pady=px(3))
        self.survol = theme.melange(fond, th.texte, 0.07)
        for w in (self, self.icone, self.texte):
            w.bind("<Enter>", self._entrer)
            w.bind("<Leave>", self._sortir)
            w.bind("<Button-1>", self.lancer)
        if aide:
            from lecteur_pdf import Infobulle
            Infobulle(self.texte, aide, th)
        try:  # une commande à un paramètre reçoit l'élément (menu ouvert juste à côté)
            self.avec_widget = len(inspect.signature(commande).parameters) == 1
        except (TypeError, ValueError):
            self.avec_widget = False

    def _peindre(self, fond):
        for w in (self, self.icone, self.texte):
            w.configure(bg=fond)

    def _entrer(self, _e=None):
        if self.actif:
            self._peindre(self.survol)

    def _sortir(self, _e=None):
        self._peindre(self.fond)

    def lancer(self, evenement=None):
        if not self.actif:
            return
        try:
            self.commande(self) if self.avec_widget else self.commande()
        except Exception as erreur:  # noqa: BLE001
            from tkinter import messagebox
            messagebox.showerror("Liasse", f"Action impossible : {erreur}", parent=self)

    def activer(self, actif=True):
        self.actif = actif
        self.texte.configure(fg=self.th.texte if actif else self.th.discret)
        self.icone.configure(image=icones.icone(self.nom_icone, self.th.accent if actif else self.th.discret, px(17)))
        for w in (self, self.icone, self.texte):
            w.configure(cursor="hand2" if actif else "arrow")


class ChoixMode(tk.Canvas):
    """Interrupteur à deux positions « Lecture | Anonymiser » : on change de mode de travail, pas une simple
    commande. La position active est une pilule pleine (couleur principale)."""

    MODES = (("pdf", "lire", "Lecture"), ("anonymiser", "anonymiser", "Anonymiser"))

    def __init__(self, parent, app):
        self.app, self.th = app, app.th
        fond = parent["bg"]
        super().__init__(parent, height=px(38), bg=fond, highlightthickness=0, bd=0, cursor="hand2")
        self.fond = fond
        self.valeur = app.onglet_actif if app.onglet_actif in ("pdf", "anonymiser") else "pdf"
        self.survol = None
        self.bind("<Configure>", lambda e=None: self.dessiner())
        self.bind("<Button-1>", self.clic)
        self.bind("<Motion>", self._bouger)
        self.bind("<Leave>", lambda e=None: self._bouger(None))

    def _bouger(self, e):
        s = None if e is None else (0 if e.x < self.winfo_width() / 2 else 1)
        if s != self.survol:
            self.survol = s
            self.dessiner()

    def dessiner(self):
        import tkinter.font as tkfont
        th, l, h = self.th, self.winfo_width(), int(self["height"])
        if l < 20:
            return
        self.delete("all")
        self._images = [theme.photo(theme.image_pilule(l, h, theme.melange(self.fond, th.texte, 0.08), self.fond,
                                                       h // 2))]
        self.create_image(0, 0, image=self._images[0], anchor="nw")
        police = th.f(10, "bold")
        mesure = tkfont.Font(font=police)
        moitie = l / 2
        for k, (cle, icone, texte) in enumerate(self.MODES):
            actif = cle == self.valeur
            x0 = k * moitie
            if actif or self.survol == k:
                couleur = th.accent if actif else theme.melange(self.fond, th.texte, 0.15)
                img = theme.photo(theme.image_pilule(int(moitie) - px(6), h - px(6), couleur,
                                                     theme.melange(self.fond, th.texte, 0.08), (h - px(6)) // 2))
                self._images.append(img)
                self.create_image(x0 + px(3), px(3), image=img, anchor="nw")
            encre = th.sur_accent if actif else th.texte
            largeur_texte = mesure.measure(texte)
            avec_icone = largeur_texte + px(22) < moitie - px(10)
            debut = x0 + (moitie - largeur_texte - (px(21) if avec_icone else 0)) / 2
            if avec_icone:
                self.create_image(debut, h / 2, image=icones.icone(icone, encre, px(16)), anchor="w")
                debut += px(21)
            self.create_text(debut, h / 2, text=texte, anchor="w", fill=encre, font=police)

    def clic(self, e=None):
        self.clic_mode(self.MODES[0 if e is None or e.x < self.winfo_width() / 2 else 1][0])

    def clic_mode(self, cle):
        if cle == self.app.onglet_actif:
            return
        if cle == "anonymiser":
            self.app.entrer_anonymisation()
        else:
            self.app.afficher_onglet("pdf")

    def choisir(self, valeur):
        self.valeur = valeur
        self.dessiner()


class RailFonctions(tk.Frame):
    """Colonne de gauche : toutes les commandes, rangées en groupes dépliables (Fichier, Organiser, Pages,
    Commentaires, Document). En mode « Anonymiser » (interrupteur en haut de la colonne), les commandes
    d'anonymisation s'affichent en premier, sur fond coloré."""

    ICONES = {"Fichier": "fichier", "Organiser": "organiser", "Pages": "pages", "Commentaires": "commentaires",
              "Document": "document", "Anonymiser": "anonymiser"}

    def __init__(self, parent, app):
        self.app, self.th = app, app.th
        fond = self.fond = parent["bg"]
        super().__init__(parent, bg=fond)
        self.groupes, self.elements, self.cadres, self._entetes = {}, {}, {}, {}
        replies = app.reglages.setdefault("rail_replies", ["Document", "Pages"])
        L = app.action_lecteur
        groupes = [
            ("Anonymiser", [("exporter", "Exporter les documents…", app.exporter_anonymises,
                             "Un document anonymisé par document ouvert ; un document renommé garde son nom"),
                            ("options", "Options de détection…", app.ouvrir_options),
                            ("copier", "Copier les résultats", app.copier_resultats),
                            ("dossier", "Dossier des résultats", app.ouvrir_dossier),
                            ("voir", "Voir les résultats ici", app.resultats_dans_lecteur),
                            ("remettre", "Remettre les vrais noms…", app.choisir_remise)]),
            ("Fichier", [("ouvrir", "Ouvrir…", lambda: L("choisir", rester=True)),
                         ("recents", "Récents", lambda w: L("menu_recents", w, rester=True)),
                         ("enregistrer", "Enregistrer", lambda: L("enregistrer", rester=True)),
                         ("enregistrer_sous", "Enregistrer sous…", lambda: L("enregistrer_sous", rester=True)),
                         ("tout_enregistrer", "Tout enregistrer…", lambda: L("enregistrer_tout", rester=True),
                          "Enregistre tous les documents modifiés ; les nouveaux PDF vont, sous leur nom, dans un "
                          "dossier choisi une fois"),
                         ("renommer", "Renommer…", lambda: L("renommer", rester=True),
                          "Renomme le document affiché (aussi : double-clic sur son nom, à droite) ; l’export "
                          "anonymisé garde ce nom"),
                         ("imprimer", "Imprimer…", lambda: L("imprimer", rester=True)),
                         ("fermer", "Fermer le document", lambda: L("fermer_document", rester=True)),
                         ("tout_fermer", "Tout fermer", app.tout_fermer)]),
            ("Organiser", [("combiner", "Combiner des PDF…", lambda: L("combiner", rester=True),
                            "Réunit plusieurs PDF en un seul, dans l’ordre choisi ; au choix, avec un bordereau de "
                            "pièces en tête et « Pièce n°… - page …/… » sur chaque page"),
                           ("comparer", "Comparer deux PDF…", lambda: L("comparer_pdf", rester=True),
                            "Les deux documents côte à côte : mots enlevés en rouge, ajoutés en vert"),
                           ("fractionner", "Fractionner le PDF…", lambda: L("fractionner_pdf", rester=True),
                            "Découpe le PDF en plusieurs fichiers : toutes les N pages, aux pages choisies, page par "
                            "page ou par signet"),
                           ("extraire", "Extraire des pages…", lambda: L("extraire")),
                           ("inserer", "Insérer un PDF…", lambda: L("ajouter_pdf"))]),
            ("Pages", [("pivoter_gauche", "Pivoter à gauche", lambda: L("action_page", "gauche")),
                       ("pivoter_droite", "Pivoter à droite", lambda: L("action_page", "pivoter")),
                       ("page_blanche", "Page blanche après", lambda: L("action_page", "blanche")),
                       ("numeroter", "Numéroter les pages…", lambda: L("numeroter_pages"),
                        "Numéro de page, de pièce, date : en bas ou en haut de chaque page"),
                       ("aligner", "Aligner des blocs…", lambda: L("fenetre_aligner"),
                        "Aligne à gauche, centre, à droite ou répartit les paragraphes choisis de la page"),
                       ("supprimer", "Supprimer la page", lambda: L("action_page", "supprimer"))]),
            ("Commentaires", [("liste", "Liste des commentaires", lambda: L("choisir_panneau", "commentaires")),
                              ("note", "Ajouter une note", lambda: L("choisir_outil", "note")),
                              ("surligner", "Surligner", lambda: L("choisir_outil", "surligner")),
                              ("copier", "Copier les commentaires", lambda: L("copier_commentaires"))]),
            ("Document", [("remplacer", "Rechercher et remplacer…", lambda: L("rechercher_remplacer"),
                           "Remplace un mot ou une phrase dans tout le PDF, dans la police d’origine (Ctrl+H)"),
                          ("ocr", "OCR : rendre cherchable", lambda: L("rendre_cherchable")),
                          ("signet", "Ajouter un signet", lambda: L("ajouter_signet")),
                          ("proprietes", "Propriétés…", lambda: L("fenetre_proprietes")),
                          ("reduire", "Réduire la taille…", lambda: L("reduire")),
                          ("proteger", "Protéger par mot de passe…", lambda: L("proteger")),
                          ("images", "Exporter en images", self.menu_images),
                          ("defaut", "Lecteur PDF par défaut", lambda: L("devenir_lecteur_par_defaut")),
                          ("clavier", "Raccourcis clavier", lambda: L("aide_raccourcis"))]),
        ]
        for nom, actions in groupes:
            self.groupe(nom, actions, nom in replies)
        self.choisir(app.onglet_actif)
        app.bouton_copier = self.elements["Copier les résultats"]
        app.bouton = self.elements["Dossier des résultats"]

    def groupe(self, nom, actions, replie):
        th = self.th
        anonymiser = nom == "Anonymiser"
        fond = theme.melange(self.fond, th.accent, 0.10) if anonymiser else self.fond
        cadre = tk.Frame(self, bg=fond)
        cadre.pack(fill="x", padx=(px(8), px(6)), pady=(px(2), px(4)) if anonymiser else (0, px(1)))
        if not anonymiser:
            tk.Frame(cadre, bg=theme.melange(self.fond, th.bordure, 0.5), height=1).pack(fill="x", pady=(px(2), px(2)))
        entete = tk.Frame(cadre, bg=fond, cursor="arrow" if anonymiser else "hand2")
        entete.pack(fill="x", pady=(px(4), 0) if anonymiser else 0)
        icone = tk.Label(entete, image=icones.icone(self.ICONES[nom], th.discret, px(15)), bg=fond, width=px(22))
        icone.pack(side="left", padx=(px(4), px(7)), pady=px(4))
        titre = tk.Label(entete, text="Anonymisation" if anonymiser else nom, bg=fond,
                         fg=th.accent if anonymiser else th.discret, font=th.f(9, "bold"), anchor="w")
        titre.pack(side="left", fill="x", expand=True)
        fleche = tk.Label(entete, bg=fond)
        fleche.pack(side="right", padx=(0, px(6)))
        if not anonymiser:
            survol = theme.melange(self.fond, th.texte, 0.05)
            parties = (entete, icone, titre, fleche)
            for w in parties:
                w.bind("<Button-1>", lambda e=None: self.basculer(nom))
                w.bind("<Enter>", lambda e=None: [x.configure(bg=survol) for x in parties])
                w.bind("<Leave>", lambda e=None: [x.configure(bg=self.fond) for x in parties])
        corps = tk.Frame(cadre, bg=fond)
        for icone_element, texte, commande, *aide in actions:
            e = ElementRail(corps, th, icone_element, texte, commande, fond, aide[0] if aide else None)
            e.pack(fill="x", padx=(px(4), 0))
            self.elements[texte] = e
        self.groupes[nom] = (entete, corps)
        self.cadres[nom] = cadre
        self._entetes[nom] = (icone, titre, fleche)
        self.montrer(nom, not replie)

    def montrer(self, nom, ouvert):
        entete, corps = self.groupes[nom]
        icone, titre, fleche = self._entetes[nom]
        th = self.th
        if nom == "Anonymiser":  # le groupe entier n'existe qu'en mode Anonymiser
            cadre = self.cadres[nom]
            if ouvert and not cadre.winfo_manager():
                autres = [c for n, c in self.cadres.items() if n != nom and c.winfo_manager()]
                cadre.pack(fill="x", padx=(px(8), px(6)), pady=(px(2), px(4)), **({"before": autres[0]} if autres else {}))
            elif not ouvert:
                cadre.pack_forget()
            icone.configure(image=icones.icone("anonymiser", th.accent, px(15)))
            if not corps.winfo_manager():
                corps.pack(fill="x", pady=(0, px(6)))
            return
        couleur = th.texte if ouvert else th.discret
        fleche.configure(image=icones.icone("chevron_bas" if ouvert else "chevron_droite", th.discret, px(13)))
        icone.configure(image=icones.icone(self.ICONES[nom], couleur, px(15)))
        titre.configure(fg=couleur)
        if ouvert and not corps.winfo_ismapped():
            corps.pack(fill="x", pady=(0, px(4)))
        elif not ouvert:
            corps.pack_forget()

    def ouvert(self, nom):
        if nom == "Anonymiser":
            return self.cadres[nom].winfo_manager() != ""
        return self.groupes[nom][1].winfo_manager() != ""

    def basculer(self, nom):
        if nom == "Anonymiser":  # afficher l'anonymisation, ou revenir à la lecture
            return self.app.entrer_anonymisation() if not self.ouvert(nom) else self.app.afficher_onglet("pdf")
        ouvert = not self.ouvert(nom)
        self.montrer(nom, ouvert)
        replies = self.app.reglages.setdefault("rail_replies", [])
        if ouvert and nom in replies:
            replies.remove(nom)
        elif not ouvert and nom not in replies:
            replies.append(nom)
        try:
            theme.enregistrer(self.app.reglages)
        except Exception:  # noqa: BLE001
            pass

    def choisir(self, valeur):
        """Mode affiché : commandes d'anonymisation visibles pendant l'anonymisation seulement."""
        self.montrer("Anonymiser", valeur == "anonymiser")

    def menu_images(self, widget):
        a = self.app.action_lecteur
        m = theme.MenuJoli(self, self.th, largeur=270)
        m.titre("Exporter en images")
        m.element("Toutes les pages en PNG", lambda: a("exporter_images", "png"), icone="png",
                  detail="Sans perte, idéal pour le texte")
        m.element("Toutes les pages en JPEG", lambda: a("exporter_images", "jpg"), icone="images",
                  detail="Fichiers plus légers, idéal pour les photos")
        m.element("Page affichée en PNG", lambda: a("exporter_images", "png", True), icone="page",
                  detail="Seulement la page à l’écran")
        m.montrer_a_cote(widget)
        return m


class ColonneDefilante(tk.Frame):
    """Cadre qui défile à la molette quand son contenu dépasse la hauteur de la fenêtre."""

    def __init__(self, parent, fond):
        super().__init__(parent, bg=fond)
        self.toile = tk.Canvas(self, bg=fond, highlightthickness=0, bd=0)
        self.toile.pack(fill="both", expand=True)
        self.interieur = tk.Frame(self.toile, bg=fond)
        fen = self.toile.create_window(0, 0, window=self.interieur, anchor="nw")
        self.interieur.bind("<Configure>", lambda e=None: self.toile.configure(scrollregion=self.toile.bbox("all")))
        self.toile.bind("<Configure>", lambda e=None: e is not None and self.toile.itemconfigure(fen, width=e.width))
        self.etiquette = f"Defilante{id(self)}"
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_class(self.etiquette, seq, self._defiler)

    def lier(self, widget=None):
        """La molette fait défiler la colonne depuis n'importe lequel de ses éléments (et seulement eux)."""
        widget = widget or self
        if self.etiquette not in widget.bindtags():
            widget.bindtags((self.etiquette,) + widget.bindtags())
        for enfant in widget.winfo_children():
            self.lier(enfant)

    def _defiler(self, e):
        if self.interieur.winfo_height() <= self.toile.winfo_height():
            return
        pas = -1 if getattr(e, "num", None) == 4 or getattr(e, "delta", 0) > 0 else 1
        self.toile.yview_scroll(pas * 2, "units")


class Journal:
    """Redirige les messages du moteur vers l'interface."""
    def __init__(self, file):
        self.file = file

    def write(self, texte):
        if texte.strip():
            self.file.put(("journal", texte.rstrip("\n")))

    def flush(self):
        pass


_THEME_FENETRES = None  # thème courant, appliqué à la barre de titre de chaque fenêtre ouverte


def _colorref(couleur):
    """« #rrggbb » -> COLORREF Windows (0x00BBGGRR)."""
    c = couleur.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return r | (g << 8) | (b << 16)


def barre_titre(racine, sombre, th=None):
    """Windows : barre de titre aux couleurs du thème (Windows 11 : fond, texte et bord ; Windows 10 : clair ou
    sombre seulement), coins arrondis. Sans effet ailleurs."""
    if not sys.platform.startswith("win"):
        return
    th = th or _THEME_FENETRES
    try:
        import ctypes
        racine.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(racine.winfo_id())
        dwm = ctypes.windll.dwmapi

        def poser(attribut, nombre):
            valeur = ctypes.c_int(nombre)
            return dwm.DwmSetWindowAttribute(hwnd, attribut, ctypes.byref(valeur), ctypes.sizeof(valeur))
        for attribut in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (selon la version de Windows)
            poser(attribut, 1 if sombre else 0)
        if th is not None:
            poser(35, _colorref(th.carte))    # DWMWA_CAPTION_COLOR : même fond que la colonne et les cartes
            poser(36, _colorref(th.texte))    # DWMWA_TEXT_COLOR
            poser(34, _colorref(th.bordure))  # DWMWA_BORDER_COLOR
        poser(33, 2)  # DWMWA_WINDOW_CORNER_PREFERENCE : coins arrondis
    except Exception:  # noqa: BLE001 — Windows ancien : barre d'origine
        pass


def icone_fenetres(racine):
    """Icône de Liasse (au lieu de la plume de Tk) pour la fenêtre et toutes celles qui s'ouvriront ensuite."""
    try:
        from PIL import Image, ImageTk
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        with Image.open(base / "icone.ico") as ico:
            tailles = sorted(ico.info.get("sizes") or [ico.size])
            images = []
            for t in [t for t in tailles if t[0] in (16, 32, 48, 64)] or tailles[-1:]:
                ico.size = t
                images.append(ImageTk.PhotoImage(ico.convert("RGBA").copy(), master=racine))
        racine.iconphoto(True, *reversed(images))
        racine._icones_liasse = images  # gardées (sinon effacées par le ramasse-miettes)
    except Exception:  # noqa: BLE001 — icône absente : celle de Tk
        pass


class Application:
    def __init__(self, fichiers=None, imprimer=False):
        self.racine = TkinterDnD.Tk() if GLISSER_OK else tk.Tk()
        from version import NUMERO
        self.numero = NUMERO
        self.racine.title(f"Liasse {NUMERO}")
        icone_fenetres(self.racine)
        echelle.adapter(self.racine)
        self.reglages = theme.charger()
        self.th = theme.Theme(self.reglages, self.racine)
        global _THEME_FENETRES
        _THEME_FENETRES = self.th
        # chaque fenêtre qui s'ouvre (options, boîtes du lecteur PDF…) prend la barre de titre du thème
        self.racine.bind_class("Toplevel", "<Map>", self._habiller_fenetre, add="+")
        self.racine.minsize(px(1000), px(640))
        self.premier_plan = tk.BooleanVar(value=False)
        self.racine.geometry(self.geometrie_initiale())
        self.racine.protocol("WM_DELETE_WINDOW", self.quitter)
        self.envoyes = set()             # fichiers déjà confiés à l'analyse (anonymisation)
        self._synchro = False            # liste des documents et anonymisation : pas d'aller-retour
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
        self.maj_masquee = False
        self.panneau = None              # fenêtre « Personnaliser »
        self.session = None              # relecture en cours (documents ouverts)
        self.espace = None               # écran de relecture (pages, table, Suivi)
        self.document_pdf = None         # PDF affiché dans l'onglet « Lecteur PDF »
        self.documents_pdf = []          # tous les PDF ouverts dans le Lecteur PDF
        self.lecteur_pdf = None
        self.fenetre_options = None
        self.onglet_actif = "pdf"          # « pdf » (lecture) ou « anonymiser » (bandes + table)
        self.onglets = None
        sys.stdout = sys.stderr = Journal(self.file)

        self.salaires = tk.BooleanVar(value=False)
        self.entreprises = tk.BooleanVar(value=False)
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
        # Lecteur PDF : navigation, zoom, annuler, enregistrer… (sans effet dans les autres fonctions)
        touches = ["<Prior>", "<Next>", "<Home>", "<End>", "<Up>", "<Down>", "<Left>", "<Right>", "<F3>",
                   "<Shift-F3>", "<F5>", "<Escape>", "<BackSpace>"]
        for modificateur in ("Control",) + (("Command",) if MAC else ()):
            touches += [f"<{modificateur}-{t}>" for t in ("o", "O", "s", "S", "p", "P", "w", "W", "f", "F", "z", "Z",
                                                          "y", "Y", "a", "A", "plus", "equal", "minus", "0",
                                                          "KP_Add", "KP_Subtract")]
        for sequence in touches:
            self.racine.bind_all(sequence, self.raccourci_pdf, add="+")

        self.racine.report_callback_exception = self.erreur_tk
        # lecteur PDF par défaut : on rouvre la fonction utilisée en dernier, ou le lecteur si un PDF est ouvert
        self.construire()
        # un seul Anonymiseur : les PDF ouverts depuis l'Explorateur / le Finder arrivent dans cette fenêtre
        import systeme_pdf
        self.instance = systeme_pdf.Instance(lambda f, a: self.file.put(("fichiers_systeme", (f, a))))
        self.instance.demarrer()
        if MAC:  # Finder : double-clic sur un PDF, glisser sur l'icône du Dock, « Imprimer »
            self.racine.createcommand("::tk::mac::OpenDocument", lambda *f: self.ouvrir_fichiers(f))
            self.racine.createcommand("::tk::mac::PrintDocument", lambda *f: self.ouvrir_fichiers(f, "imprimer"))
        # mode prudent : rien n'est écrit dans le registre au démarrage (l'installateur, case « Lecteur PDF »,
        # ou le bouton « Lecteur par défaut » s'en chargent, à la demande de l'utilisateur)
        if fichiers:
            self.racine.after(150, lambda: self.ouvrir_fichiers(fichiers, "imprimer" if imprimer else "ouvrir"))
        if not GLISSER_OK:
            self.ecrire("Glisser-déposer indisponible : utilisez Fichier › Ouvrir.", "alerte")
        # Modèle de langue chargé juste après l'ouverture de la fenêtre et des documents : son chargement
        # (quelques secondes) occupe Python et ralentirait l'affichage des premières pages
        self.racine.after(1500 if fichiers else 700,
                          lambda: threading.Thread(target=self.moteur, daemon=True).start())
        self.racine.after(100, self.lire_messages)
        if self.reglages.get("maj_auto") and not os.environ.get("ANONYMISEUR_SANS_MAJ"):
            self.racine.after(3000, lambda: self.verifier_maj(manuel=False))

    # ------------------------------------------------------------ apparence

    def styles(self):
        theme.appliquer_styles(self.racine, self.th)

    def _habiller_fenetre(self, e):
        w = e.widget
        if getattr(w, "_barre_theme", None) is self.th:
            return
        w._barre_theme = self.th
        barre_titre(w, self.th.sombre, self.th)

    def appliquer_apparence(self):
        """Réglages modifiés : toute la fenêtre est redessinée avec le nouveau thème."""
        theme.enregistrer(self.reglages)
        theme._cache.clear()
        self.th = theme.Theme(self.reglages, self.racine)
        global _THEME_FENETRES
        _THEME_FENETRES = self.th
        if self.espace is not None:
            for d in self.espace.affichage:  # rouverts par le nouvel écran
                d.close()
        for w in self.racine.winfo_children():
            if w is not self.panneau:
                w.destroy()
        self.construire(rejouer=True)
        if self.panneau is not None and self.panneau.winfo_exists():
            self.ouvrir_personnaliser(recreer=True)

    def changer_reglage(self, cle, valeur):
        self.reglages[cle] = valeur
        if cle in ("palette", "ambiance"):
            self.reglages["accent_perso"] = None
        if cle == "ambiance":  # chaque thème a sa couleur principale assortie
            self.reglages["palette"] = "theme"
        self.appliquer_apparence()

    # ------------------------------------------------------------ construction

    def construire(self, rejouer=False):
        th = self.th
        self.racine.configure(bg=th.fond)
        barre_titre(self.racine, th.sombre, th)
        self.styles()
        mode, self.onglet_actif = self.onglet_actif, "pdf"

        # Une seule page pour tout : les commandes à gauche, le document au centre, tous les documents ouverts
        # à droite. « Anonymiser » (à gauche) montre les bandes proposées et ajoute la table de correspondance.
        corps = tk.Frame(self.racine, bg=th.fond)
        corps.pack(fill="both", expand=True)
        fond_rail = self.fond_rail = th.rail
        # Colonne de gauche : titre et réglages, choix du mode, commandes ; masquable et redimensionnable
        self.rail_cadre = tk.Frame(corps, bg=fond_rail, width=px(self.largeur_rail()))
        self.rail_cadre.pack_propagate(False)
        self.construire_tete(self.rail_cadre)
        rail = ColonneDefilante(self.rail_cadre, fond_rail)
        rail.pack(fill="both", expand=True)
        self.rail_replie = self.construire_rail_replie(corps)
        self.poignee = self.construire_poignee(corps)
        self.poignee.pack(side="left", fill="y")
        self.montrer_rail(not self.reglages.get("rail_cache", False), enregistrer=False)
        contenu = tk.Frame(corps, bg=th.fond)
        contenu.pack(side="left", fill="both", expand=True)

        # Barre d'état : avancement, messages du lecteur, « premier plan »
        pied = tk.Frame(contenu, bg=th.fond)
        pied.pack(fill="x", side="bottom", padx=px(16), pady=(px(2), px(8)))
        self.etat = tk.Label(pied, text=self.texte_etat, bg=th.fond, fg=th.discret, font=th.f(9), anchor="w")
        self.etat.pack(side="left", fill="x", expand=True)
        Interrupteur(pied, th, "Toujours au premier plan", self.premier_plan,
                     commande=lambda: self.racine.attributes("-topmost", self.premier_plan.get())).pack(side="right")

        # Bannière « nouvelle version » (affichée si besoin)
        self.zone_maj = tk.Frame(contenu, bg=th.fond)
        self.zone_maj.pack(fill="x", padx=px(8))

        import lecteur
        import lecteur_pdf
        self.lecteur_pdf = lecteur_pdf.LecteurPDF(contenu, self)
        self.lecteur_pdf.pack(fill="both", expand=True)
        # Anonymisation : pages avec bandes (à la place des pages du lecteur), table de correspondance et Suivi
        self.espace = lecteur.Espace(self.lecteur_pdf.corps, self, colonne=self.lecteur_pdf.corps)

        self.onglets = RailFonctions(rail.interieur, self)
        self.onglets.pack(fill="x", pady=(px(4), 0))
        rail.lier()
        self.bouton_copier.activer(bool(self.resultats))
        self.bouton.activer(bool(self.dernier_dossier))

        self.afficher_banniere_maj()
        if rejouer:
            for texte, style in self.historique:
                self._inserer(texte, style)
        if mode == "anonymiser":
            self.afficher_onglet("anonymiser")

    def construire_suivi(self, parent):
        """Suivi (messages de l'outil) en bulles colorées, sous la table de correspondance."""
        th = self.th
        tk.Label(parent, text="Suivi", bg=th.carte, fg=th.texte, font=th.f(10, "bold"), anchor="w").pack(
            fill="x", padx=px(4), pady=(0, px(4)))
        bloc = tk.Frame(parent, bg=th.carte)
        bloc.pack(fill="both", expand=True)
        self.journal = tk.Text(bloc, height=7, bg=th.carte, fg=th.texte, relief="flat", wrap="word",
                               font=th.f(9), padx=px(4), pady=px(2), state="disabled",
                               highlightthickness=0, borderwidth=0, cursor="arrow",
                               selectbackground=th.accent_doux_survol, selectforeground=th.texte,
                               inactiveselectbackground=th.accent_doux)
        self.journal.pack(side="left", fill="both", expand=True)
        defil = ttk.Scrollbar(bloc, command=self.journal.yview)
        defil.pack(side="right", fill="y")
        self.journal.configure(yscrollcommand=defil.set)
        bulle = dict(lmargin1=px(10), lmargin2=px(10), rmargin=px(6), lmargincolor=th.carte,
                     rmargincolor=th.carte, spacing1=px(4), spacing3=px(4))
        self.journal.tag_configure("ok", foreground=th.vert, background=th.vert_doux, **bulle)
        self.journal.tag_configure("alerte", foreground=th.ambre, background=th.ambre_doux, **bulle)
        self.journal.tag_configure("erreur", foreground=th.rouge, background=th.rouge_doux, **bulle)
        self.journal.tag_configure("info", foreground=th.discret, background=th.info_doux, **bulle)
        self.journal.tag_configure("maj", foreground=th.accent, background=th.accent_doux, **bulle)
        self.journal.tag_configure("ecart", font=(th.police, 3))

    def ouvrir_options(self):
        """Options de détection (s'appliquent aux documents ajoutés ensuite)."""
        if self.fenetre_options is not None and self.fenetre_options.winfo_exists():
            self.fenetre_options.lift()
            return
        th = self.th
        f = self.fenetre_options = tk.Toplevel(self.racine)
        f.title("Options")
        f.configure(bg=th.fond)
        f.transient(self.racine)
        f.resizable(False, False)
        barre_titre(f, th.sombre, th)
        carte = Carte(f, th, marge=10)
        carte.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        tk.Label(carte.interieur, text="Options de détection", bg=th.carte, fg=th.texte, font=th.f(12, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(carte.interieur, text="Elles s’appliquent aux documents ajoutés ensuite.", bg=th.carte,
                 fg=th.discret, font=th.f(9), anchor="w").pack(fill="x", pady=(0, px(8)))
        for variable, libelle in (
                (self.salaires, "Masquer aussi les salaires et primes"),
                (self.entreprises, "Laisser les noms d’entreprises visibles"),
                (self.lieux, "Masquer aussi les villes citées seules"),
                (self.images, "PDF : masquer entièrement les images"),
                (self.garder_logos, "Garder les logos, signatures et tampons visibles"),
                (self.noir, "Bandes noires (sans couleurs ni codes)"),
                (self.garder_nom, "Garder le nom de fichier d’origine")):
            Interrupteur(carte.interieur, th, libelle, variable).pack(fill="x", pady=px(3))
        Bouton(carte.interieur, th, "Fermer", f.destroy, "plein", petit=True).pack(anchor="e", pady=(px(10), 0))
        f.update_idletasks()
        f.geometry(f"+{self.racine.winfo_rootx() + px(200)}+{self.racine.winfo_rooty() + px(140)}")

    def choisir_remise(self):
        """Remettre les vrais noms dans des documents anonymisés (avec la clé de pseudonymes)."""
        fichiers = filedialog.askopenfilenames(
            title="Documents anonymisés ET leur clé de pseudonymes (.json) — sélectionnez tout ensemble",
            filetypes=[("Documents anonymisés et clé", "*.pdf *.docx *.xlsx *.xlsm *.pptx *.pptm *.txt *.md *.csv "
                        "*.json *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp"), ("Tous les fichiers", "*.*")])
        if fichiers:
            self.ajouter_remise(fichiers)

    # ------------------------------------------------------------ colonne de gauche

    def largeur_rail(self):
        try:
            return max(170, min(380, int(self.reglages.get("rail_largeur", 220))))
        except (TypeError, ValueError):
            return 220

    def construire_tete(self, parent):
        """Haut de la colonne : logo, nom, version, Personnaliser, masquer la colonne ; puis le choix du mode."""
        from lecteur_pdf import Infobulle
        th, fond = self.th, parent["bg"]
        tete = tk.Frame(parent, bg=fond)
        tete.pack(fill="x", padx=(px(12), px(6)), pady=(px(12), px(8)))
        logo = tk.Label(tete, image=icones.icone("liasse", th.accent, px(24)), bg=fond)
        logo.pack(side="left")
        tk.Label(tete, text="Liasse", bg=fond, fg=th.texte, font=th.f(15, "bold")).pack(side="left", padx=(px(7), 0))
        tk.Label(tete, text=self.numero, bg=th.accent_doux, fg=th.accent, font=th.f(8, "bold"), padx=px(5),
                 pady=0).pack(side="left", padx=(px(6), 0), pady=(px(3), 0))
        Infobulle(logo, "Lecteur de documents et anonymisation : tout reste sur cet ordinateur, rien n’est "
                        "envoyé sur Internet.", th)
        masquer = self.bouton_icone(tete, "chevron_gauche", lambda: self.montrer_rail(False),
                                    "Masquer la colonne (la languette à droite la redimensionne)", fond)
        masquer.pack(side="right")
        self.bouton_personnaliser = self.bouton_icone(tete, "personnaliser", self.ouvrir_personnaliser,
                                                      "Personnaliser : couleurs, police, taille, mises à jour", fond)
        self.bouton_personnaliser.pack(side="right", padx=(0, px(2)))
        self.choix_mode = ChoixMode(parent, self)
        self.choix_mode.pack(fill="x", padx=(px(10), px(8)), pady=(0, px(6)))

    def bouton_icone(self, parent, icone, commande, aide, fond, couleur=None, taille=18):
        """Petit bouton carré à icône (survol coloré, bulle d'aide)."""
        from lecteur_pdf import Infobulle
        th = self.th
        b = tk.Label(parent, image=icones.icone(icone, couleur or th.discret, px(taille)), bg=fond, cursor="hand2",
                     width=px(28), height=px(28))
        survol = theme.melange(fond, th.texte, 0.09)
        b.bind("<Enter>", lambda e=None: b.configure(bg=survol))
        b.bind("<Leave>", lambda e=None: b.configure(bg=fond))
        b.bind("<Button-1>", lambda e=None: commande())
        Infobulle(b, aide, th)
        return b

    def construire_rail_replie(self, corps):
        """Colonne masquée : fine bande d'icônes (rouvrir, modes, Personnaliser)."""
        th, fond = self.th, self.fond_rail
        bande = tk.Frame(corps, bg=fond, width=px(44))
        self.bouton_icone(bande, "liasse", lambda: self.montrer_rail(True), "Afficher la colonne des fonctions",
                          fond, th.accent, 22).pack(pady=(px(12), px(4)))
        self.bouton_icone(bande, "chevron_droite", lambda: self.montrer_rail(True),
                          "Afficher la colonne des fonctions", fond).pack(pady=px(2))
        tk.Frame(bande, bg=th.bordure, height=1, width=px(24)).pack(pady=px(6))
        self.modes_replies = {}
        for cle, icone, texte in ChoixMode.MODES:
            b = self.bouton_icone(bande, icone, lambda c=cle: self.choix_mode.clic_mode(c), texte, fond)
            b.pack(pady=px(2))
            self.modes_replies[cle] = (b, icone)
        tk.Frame(bande, bg=th.bordure, height=1, width=px(24)).pack(pady=px(6))
        self.bouton_icone(bande, "personnaliser", self.ouvrir_personnaliser, "Personnaliser", fond).pack(pady=px(2))
        self.peindre_modes_replies()
        return bande

    def peindre_modes_replies(self):
        th = self.th
        for cle, (b, icone) in getattr(self, "modes_replies", {}).items():
            actif = cle == (self.onglet_actif if self.onglet_actif in ("pdf", "anonymiser") else "pdf")
            fond = th.accent if actif else self.fond_rail
            b.configure(bg=fond, image=icones.icone(icone, th.sur_accent if actif else th.discret, px(18)))
            b.bind("<Leave>", lambda e=None, w=b, f=fond: w.configure(bg=f))

    def construire_poignee(self, corps):
        """Languette entre la colonne et le document : glisser pour élargir ou rétrécir (jusqu'à la masquer),
        cliquer pour masquer ou afficher."""
        th = self.th
        c = tk.Canvas(corps, width=px(9), bg=self.fond_rail, highlightthickness=0, bd=0,
                      cursor="sb_h_double_arrow")
        self._poignee_survol = False

        def dessiner(e=None):
            c.delete("all")
            h = c.winfo_height()
            couleur = th.accent if self._poignee_survol else theme.melange(self.fond_rail, th.texte, 0.22)
            c.create_line(px(9) - 1, 0, px(9) - 1, h, fill=theme.melange(self.fond_rail, th.bordure, 0.7))
            m, l = h / 2, px(22)
            c.create_line(px(4), m - l, px(4), m + l, fill=couleur, width=px(4), capstyle="round")

        def survol(dessus):
            self._poignee_survol = dessus
            dessiner()

        def appui(e):
            self._glisse_rail = (e.x_root, self.rail_cadre.winfo_width() if self.rail_cadre.winfo_manager() else 0)

        def glisse(e):
            debut = getattr(self, "_glisse_rail", None)
            if not debut:
                return
            largeur = debut[1] + e.x_root - debut[0]
            if largeur < px(120):
                if self.rail_cadre.winfo_manager():
                    self.montrer_rail(False, enregistrer=False)
                return
            largeur = min(largeur, px(380))
            self.rail_cadre.configure(width=max(px(170), largeur))
            if not self.rail_cadre.winfo_manager():
                self.montrer_rail(True, enregistrer=False)

        def relache(e):
            debut, self._glisse_rail = getattr(self, "_glisse_rail", None), None
            if debut and abs(e.x_root - debut[0]) < 3:  # simple clic : masquer / afficher
                self.montrer_rail(not self.rail_cadre.winfo_manager())
                return
            if self.rail_cadre.winfo_manager():
                self.reglages["rail_largeur"] = round(self.rail_cadre.winfo_width() / max(0.01, px(100) / 100))
            self.montrer_rail(bool(self.rail_cadre.winfo_manager()))

        c.bind("<Configure>", dessiner)
        c.bind("<Enter>", lambda e=None: survol(True))
        c.bind("<Leave>", lambda e=None: survol(False))
        c.bind("<ButtonPress-1>", appui)
        c.bind("<B1-Motion>", glisse)
        c.bind("<ButtonRelease-1>", relache)
        return c

    def montrer_rail(self, visible, enregistrer=True):
        """Affiche la colonne des fonctions, ou la remplace par une fine bande d'icônes."""
        if visible:
            self.rail_replie.pack_forget()
            if not self.rail_cadre.winfo_manager():
                self.rail_cadre.pack(side="left", fill="y", before=self.poignee)
        else:
            self.rail_cadre.pack_forget()
            if not self.rail_replie.winfo_manager():
                self.rail_replie.pack(side="left", fill="y", before=self.poignee)
            self.peindre_modes_replies()
        if enregistrer:
            self.reglages["rail_cache"] = not visible
            try:
                theme.enregistrer(self.reglages)
            except Exception:  # noqa: BLE001
                pass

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
            m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", sauve.get("geometrie_v27", ""))
            if m:
                l, ha, x, y = map(int, m.groups())
                if l <= d - g and ha <= b - h and g - 20 <= x <= d - 100 and h - 20 <= y <= b - 100:
                    self.premier_plan.set(bool(sauve.get("premier_plan")))
                    self.racine.attributes("-topmost", self.premier_plan.get())
                    return sauve["geometrie_v27"]
        except Exception:
            pass
        largeur = min(px(1500), d - g - px(40))
        hauteur = min(px(940), b - h - px(60))
        return f"{largeur}x{hauteur}+{g + (d - g - largeur) // 2}+{h + px(10)}"

    def quitter(self):
        import json
        if any(d.modifie for d in self.documents_pdf):
            from tkinter import messagebox
            if not messagebox.askyesno("Liasse", "Un PDF ouvert dans le Lecteur PDF a des modifications non "
                                                      "enregistrées. Quitter quand même ?"):
                return
        try:
            geometrie = self.racine.geometry()
            if self.racine.state() == "normal":
                f = self.fichier_reglages()
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps({"geometrie_v27": geometrie, "premier_plan": self.premier_plan.get()}),
                             encoding="utf-8")
        except Exception:
            pass
        try:
            if self.lecteur_pdf is not None:
                self.lecteur_pdf.memoriser(enregistrer=False)  # PDF rouvert à la même page
            theme.enregistrer(self.reglages)
        except Exception:
            pass
        if getattr(self, "instance", None) is not None:
            self.instance.arreter()
        self.racine.destroy()

    def raccourci_coller(self, evenement=None):
        # Dans un champ de saisie (filtre de l'autre onglet…), Ctrl+V garde son rôle habituel
        if isinstance(self.racine.focus_get(), (tk.Entry, ttk.Entry)):
            return None
        self.coller()
        return "break"

    def raccourci_pdf(self, evenement=None):
        if self.onglet_actif != "pdf" or self.lecteur_pdf is None:
            return None
        try:
            return self.lecteur_pdf.raccourci(evenement)
        except tk.TclError:
            return None

    def raccourci_copier(self, evenement=None):
        if self.onglet_actif == "pdf" and self.lecteur_pdf is not None:
            return self.lecteur_pdf.raccourci_copier()
        try:
            focus = self.racine.focus_get()
        except KeyError:
            return None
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
        self.deposer(chemins)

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

    def options(self):
        return dict(salaires=self.salaires.get(), entreprises=self.entreprises.get(),
                    garder_nom=self.garder_nom.get(), texte=False, lieux=self.lieux.get(),
                    images=self.images.get(), noir=self.noir.get(), garder_logos=self.garder_logos.get())

    def action_lecteur(self, nom, *args, rester=False):
        """Commande du lecteur lancée depuis la colonne de gauche ; celles qui changent les pages reviennent
        d'abord à la lecture (rester=True : ouvrir, enregistrer… gardent l'anonymisation affichée)."""
        if not rester:
            self.afficher_onglet("pdf")
        return getattr(self.lecteur_pdf, nom)(*args)

    def resultats_dans_lecteur(self):
        """Ouvre dans le Lecteur PDF les PDF produits par le dernier export (ou en choisir)."""
        pdfs = [p for p in getattr(self, "derniers_produits", []) if Path(p).suffix.lower() == ".pdf" and Path(p).exists()]
        self.afficher_onglet("pdf")
        if not pdfs:
            return self.lecteur_pdf.choisir()
        for p in pdfs:
            self.lecteur_pdf.ouvrir(p)

    def ajouter_remise(self, chemins):
        """Mode « Remettre les vrais noms » : chaque document est associé à sa clé de pseudonymes."""
        from anonymiser import NOM_CLE, DOSSIER_CLAIR, IMAGES, chercher_cle, est_cle
        extensions = {".txt", ".md", ".csv", ".docx", ".xlsx", ".xlsm", ".pptx", ".pptm", ".doc", ".xls", ".ppt",
                      ".pdf", *IMAGES}
        travaux = []
        donnees = [f for c in map(Path, chemins) for f in (sorted(c.rglob("*")) if c.is_dir() else [c])]
        # Clé donnée avec les fichiers (sélectionnée ou déposée en même temps) : utilisée pour tous
        cles = [f for f in donnees if f.suffix.lower() == ".json" and f.is_file() and est_cle(f)]
        if cles:
            self.cle_memo = cles[0]
            if len(cles) > 1:
                self.ecrire(f"⚠ Plusieurs clés données : « {cles[0].name} » ({cles[0].parent}) est utilisée.")
        for c in map(Path, chemins):
            candidats = sorted(c.rglob("*")) if c.is_dir() else [c]
            for f in candidats:
                if (not f.is_file() or f.name == NOM_CLE or f.suffix.lower() == ".json" or DOSSIER_CLAIR in f.parts
                        or f.stem.endswith("_clair")):
                    continue
                if f.suffix.lower() not in extensions:
                    if not c.is_dir():
                        self.ecrire(f"✗ {f.name} : impossible de remettre les noms dans ce format.")
                    continue
                cle = cles[0] if cles else (chercher_cle(f) or self.cle_memo)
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
                self.configurer_moteur(options)
                self.anon.noms_produits = set()
                try:
                    import relecture
                    session = relecture.Session(self.anon, fichiers, journal=lambda t: self.file.put(("journal", t)))
                    session.analyser(progression=lambda t: self.file.put(("etat", t)))
                    if session.analyses:
                        self.file.put(("relecture", session))
                    else:
                        self.file.put(("relecture_echec", None))
                except Exception as e:
                    self.file.put(("erreur", ("Relecture impossible", e)))
                    self.file.put(("relecture_echec", None))
                self.file.put(("fin", None))
                continue
            if genre == "ajouter_relecture":
                session, chemins = fichiers
                self.configurer_moteur(options)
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
                    produits = session.exporter(anonymiser_nom=not self.garder_nom.get(),
                                                journal=lambda t: self.file.put(("journal", t)),
                                                dossier_sortie=(options or {}).get("dossier"))
                    for produit in produits:
                        self.file.put(("dossier", produit.parent))
                        self.file.put(("resultat", produit))
                    self.derniers_produits = list(produits)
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

    def configurer_moteur(self, options):
        self.anon.configurer(inclure_org=not options["entreprises"], masquer_salaires=options["salaires"],
                             inclure_lieux=options["lieux"])
        self.anon.couleurs, self.anon.images_entieres = not options["noir"], options["images"]
        self.anon.logos = not options.get("garder_logos")

    def erreur_tk(self, typ, exc, tb):
        import traceback
        texte = "".join(traceback.format_tb(tb))
        if isinstance(exc, AttributeError) and "deletecommand" in texte:
            return  # minuterie d'un élément déjà détruit (changement de thème) : sans conséquence
        self.signaler_erreur("Erreur", exc)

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
            if self.espace is not None:
                self.espace.progression(valeur)
        elif genre == "relecture":
            self.session = valeur
            self.espace.attacher(valeur)
            self.ecrire(f"✓ {len(valeur.analyses)} document(s) ouvert(s) : corrigez en direct, puis « Exporter "
                        "les documents ».")
        elif genre == "relecture_echec":
            self.espace.analyse_echouee()
        elif genre == "relecture_ajout":
            self.espace.ajout_termine(valeur)
        elif genre == "export_relecture":
            self.espace.export_termine(valeur)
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
        elif genre == "fin" and self.travaux.empty():
            self.en_cours = False
        elif genre == "erreur":
            self.signaler_erreur(*valeur)
        elif genre == "maj_trouvee":
            self.maj_info, self.maj_masquee = valeur, False
            self.afficher_banniere_maj()
        elif genre == "fichiers_systeme":
            self.ouvrir_fichiers(*valeur)

    def ouvrir_fichiers(self, fichiers, action="ouvrir"):
        """Fichiers ouverts depuis le système (double-clic, « Ouvrir avec », glisser sur l'icône) : les PDF dans le
        lecteur, les autres documents dans l'anonymisation. La fenêtre passe au premier plan."""
        fichiers = [str(f) for f in fichiers]
        pdf = [f for f in fichiers if f.lower().endswith(".pdf")]
        autres = [f for f in fichiers if not f.lower().endswith(".pdf")]
        try:
            if self.racine.state() == "iconic":
                self.racine.deiconify()
            self.racine.lift()
            self.racine.attributes("-topmost", True)
            self.racine.after(300, lambda: self.racine.attributes("-topmost", self.premier_plan.get()))
            self.racine.focus_force()
        except tk.TclError:
            pass
        self.deposer(pdf + autres)
        if pdf and action == "imprimer":
            self.racine.after(200, self.lecteur_pdf.imprimer)

    # ------------------------------------------------------------ onglets

    def afficher_onglet(self, cle):
        """« pdf » : lecture des documents ; « anonymiser » : les mêmes documents avec les bandes proposées, plus
        la table de correspondance et le Suivi."""
        if cle == self.onglet_actif or cle not in ("anonymiser", "pdf"):
            return
        self.onglet_actif = cle
        if self.onglets is not None:
            self.onglets.choisir(cle)
        if getattr(self, "choix_mode", None) is not None:
            self.choix_mode.choisir(cle)
            self.peindre_modes_replies()
        lp, esp = self.lecteur_pdf, self.espace
        if lp is None or esp is None:
            return
        if cle == "anonymiser":
            lp.centre.pack_forget()
            esp.colonne_droite.pack(side="right", fill="y", padx=(px(6), 0), after=lp.carte_documents)
            esp.pack(side="left", fill="both", expand=True, after=esp.colonne_droite)
            esp.after_idle(esp.mise_en_page)
            self.synchroniser_anonymisation()
            if self.document_pdf is not None:
                self.document_choisi(self.document_pdf)
            if self.vide_anonymisation():
                self.afficher_etat("Anonymiser : ouvrez ou déposez des documents, ils sont analysés ensemble.")
        else:
            esp.pack_forget()
            esp.colonne_droite.pack_forget()
            lp.centre.pack(side="left", fill="both", expand=True)
            lp.after_idle(lp.mise_en_page)

    def entrer_anonymisation(self):
        """« Anonymiser » déplié : les documents modifiés dans le lecteur sont enregistrés d'abord (l'analyse lit
        le fichier)."""
        for d in self.documents_pdf:
            if d.modifie and not getattr(d, "converti_depuis", None):
                if messagebox.askyesno("Liasse", f"« {d.chemin.name} » a des modifications : les enregistrer "
                                                      "avant de l’anonymiser ?", parent=self.racine):
                    self.lecteur_pdf.enregistrer(d)
        self.afficher_onglet("anonymiser")

    def vide_anonymisation(self):
        return not self.documents_pdf and (self.session is None or not self.session.analyses)

    # ------------------------------------------------------------ documents (un seul endroit pour tous)

    def deposer(self, chemins):
        """Documents glissés, collés ou ouverts depuis le système : ouverts avec les autres, et analysés aussi
        quand « Anonymiser » est affiché."""
        chemins = [str(c) for c in chemins]
        if any(Path(c).suffix.lower() == ".json" for c in chemins):
            return self.ajouter_remise(chemins)  # documents anonymisés + clé : retour aux vrais noms
        if self.onglet_actif == "anonymiser":
            return self.ajouter(chemins)
        self.ouvrir_documents(chemins)

    def ouvrir_documents(self, chemins):
        import relecture
        for c in map(Path, chemins):
            if c.is_dir():
                for f in sorted(x for x in c.rglob("*") if x.suffix.lower() in relecture.EXTENSIONS
                                and not x.name.startswith("~$")):
                    self.lecteur_pdf.ouvrir(f)
            elif c.is_file():
                self.lecteur_pdf.ouvrir(c)
            else:
                self.ecrire(f"✗ {c.name or c} : fichier introuvable sur le disque.")

    def ajouter(self, chemins):
        """Documents à anonymiser : ouverts avec les autres et analysés tout de suite (« Anonymiser » affiché)."""
        chemins = [str(c) for c in chemins]
        if any(Path(c).suffix.lower() == ".json" for c in chemins):
            return self.ajouter_remise(chemins)
        self.afficher_onglet("anonymiser")
        if not self.espace.occupe:
            self.envoyes.update(Path(c).resolve() for c in chemins)
            self.espace.ajouter_fichiers(chemins)
        self._synchro = True  # l'analyse est lancée : l'ouverture dans la liste ne la relance pas
        try:
            self.ouvrir_documents(chemins)
        finally:
            self._synchro = False

    def ajouter_choisis(self):
        """Choisir des documents (zone de dépôt de l'anonymisation) : ouverts puis analysés."""
        import conversion_pdf
        dossier = str(self.document_pdf.chemin.parent) if self.document_pdf is not None else None
        fichiers = filedialog.askopenfilenames(parent=self.racine, title="Ouvrir des documents", initialdir=dossier,
                                               filetypes=conversion_pdf.TYPES_FICHIERS)
        if fichiers:
            self.ajouter(fichiers)

    def a_analyser(self, document):
        """Fichier analysé pour un document ouvert : l'original (Word, Excel…) s'il est pris en charge, sinon le PDF."""
        import relecture
        original = self.lecteur_pdf.original(document)
        return original if original.suffix.lower() in relecture.EXTENSIONS else Path(document.chemin).resolve()

    def rang_relecture(self, document):
        if self.session is None:
            return None
        cles = {self.a_analyser(document), self.lecteur_pdf.original(document), Path(document.chemin).resolve()}
        for i, a in enumerate(self.session.analyses):
            if a.source.resolve() in cles:
                return i
        return None

    def synchroniser_anonymisation(self):
        """« Anonymiser » affiché : les documents ouverts qui n'ont pas encore été analysés le sont (en
        arrière-plan, quand l'analyse précédente est finie)."""
        if (self.onglet_actif != "anonymiser" or self.espace is None or self.lecteur_pdf is None
                or self.espace.occupe or self.moteur_ko):
            return
        deja = {a.source.resolve() for a in self.session.analyses} if self.session else set()
        a_faire = []
        for d in self.documents_pdf:
            f = self.a_analyser(d)
            if f not in deja and f not in self.envoyes and f not in a_faire:
                a_faire.append(f)
        if a_faire:
            self.envoyes.update(a_faire)
            self.espace.ajouter_fichiers(a_faire)

    def document_choisi(self, document, page=0):
        """Document choisi dans la liste (ou ouvert) : pendant l'anonymisation, montré avec ses bandes."""
        if self.onglet_actif != "anonymiser" or self._synchro or self.espace is None:
            return
        self.synchroniser_anonymisation()
        i = self.rang_relecture(document)
        if i is not None:
            self._synchro = True
            try:
                self.espace.ouvrir(i, page)
            finally:
                self._synchro = False

    def relecture_choisie(self, i):
        """Document affiché par l'anonymisation (table, recherche) : en surbrillance dans la liste."""
        if self._synchro or self.lecteur_pdf is None or self.session is None or i >= len(self.session.analyses):
            return
        source = self.session.analyses[i].source.resolve()
        for d in self.documents_pdf:
            if source in (self.a_analyser(d), self.lecteur_pdf.original(d)):
                if d is not self.document_pdf:
                    self._synchro = True
                    try:
                        self.lecteur_pdf.activer(d)
                    finally:
                        self._synchro = False
                return

    def apres_analyse(self):
        """Analyse finie : les documents analysés sont aussi dans la liste, et ceux ouverts entre-temps partent
        à l'analyse."""
        if self.session is not None and self.lecteur_pdf is not None:
            ouverts = set()
            for d in self.documents_pdf:
                ouverts |= {self.a_analyser(d), self.lecteur_pdf.original(d)}
            self._synchro = True
            try:
                for a in self.session.analyses:
                    if a.source.resolve() not in ouverts and a.source.exists():
                        self.lecteur_pdf.ouvrir(a.source)
            finally:
                self._synchro = False
            if self.onglet_actif == "anonymiser" and self.document_pdf is not None:
                i = self.rang_relecture(self.document_pdf)
                if i is not None and i != self.espace.doc:
                    self._synchro = True
                    try:
                        self.espace.ouvrir(i)
                    finally:
                        self._synchro = False
        self.racine.after_idle(self.synchroniser_anonymisation)

    def apres_tout_fermer(self):
        """Anonymisation refermée : ses documents quittent aussi la liste."""
        self.envoyes.clear()
        if self.lecteur_pdf is None:
            return
        for d in list(self.documents_pdf):
            if d.modifie and getattr(d, "converti_depuis", None):
                d.modifie = False  # simple conversion pour l'affichage : rien à enregistrer
            self.lecteur_pdf.fermer_document(d)

    def tout_fermer(self):
        """Ferme tous les documents (et l'anonymisation en cours)."""
        if self.espace is not None and not self.espace.vide:
            self.espace.tout_fermer()
            return
        for d in list(self.documents_pdf):
            self.lecteur_pdf.fermer_document(d)
        self.envoyes.clear()

    def document_renomme(self, ancien, nouveau):
        """Fichier d'un document renommé (ou nouveau PDF enregistré) : l'anonymisation suit le nouveau chemin."""
        ancien, nouveau = Path(ancien).resolve(), Path(nouveau)
        if ancien in self.envoyes:
            self.envoyes.discard(ancien)
            self.envoyes.add(nouveau.resolve())
        if self.session is None:
            return
        for a in self.session.analyses:
            if Path(a.source).resolve() == ancien:
                a.source = nouveau
            if Path(getattr(a, "chemin", a.source)).resolve() == ancien:
                a.chemin = nouveau
        if self.espace is not None:
            self.espace.remplir_docs()

    def noms_export(self):
        """Nom choisi dans Liasse pour chaque fichier analysé : l'export anonymisé le reprend."""
        noms = {}
        for d in self.documents_pdf:
            if getattr(d, "nom", None):
                noms[self.a_analyser(d)] = d.nom
        return noms

    def exporter_anonymises(self):
        self.afficher_onglet("anonymiser")
        self.espace.exporter()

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
        if info.get("fichier"):
            texte = (f"Vous avez la {self.numero}. Téléchargez l’installateur avec votre navigateur, puis "
                     "ouvrez-le (Liasse fermé) : il s’installe par-dessus, vos réglages et vos clés de "
                     "pseudonymes sont conservés.")
        else:
            texte = (f"Vous avez la {self.numero}. Aucun fichier d’installation pour cet ordinateur : "
                     "ouvrez la page des versions.")
        message = tk.Label(carte.interieur, text=texte, bg=fond, fg=th.texte, font=th.f(10), anchor="w",
                           justify="left")
        message.pack(fill="x", pady=(px(4), px(8)))
        message.bind("<Configure>", lambda e: message.configure(wraplength=max(200, e.width - 4)))
        boutons = tk.Frame(carte.interieur, bg=fond)
        boutons.pack(fill="x")
        import maj
        if info.get("fichier"):
            Bouton(boutons, th, "Télécharger", lambda: self.ouvrir_lien(maj.lien_telechargement(info)), "plein",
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

    # ------------------------------------------------------------ personnaliser

    def _clic_hors_panneau(self, e):
        """Clic dans la fenêtre principale pendant que « Personnaliser » est ouvert : le panneau se ferme."""
        p = self.panneau
        if p is None or getattr(self, "_panneau_recent", False) or getattr(e, "num", 1) not in (1, 2, 3):
            return  # (molette sous Linux = boutons 4 et 5 : pas un clic)
        try:
            if not p.winfo_exists() or e.widget.winfo_toplevel() is p:
                return
            p.destroy()
        except (tk.TclError, AttributeError):
            pass

    def ouvrir_personnaliser(self, recreer=False):
        """Panneau de réglages de l'apparence et des mises à jour (les changements s'appliquent tout de suite)."""
        position = None
        if self.panneau is not None and self.panneau.winfo_exists():
            if not recreer:
                self.panneau.lift()
                self.panneau.focus_force()
                return
            if self.panneau.winfo_ismapped() and self.panneau.winfo_width() > 100:
                position = self.panneau.geometry()  # (pas encore affiché : « 1x1+0+0 », on ne le garde pas)
            self.panneau.destroy()
        th = self.th
        p = self.panneau = tk.Toplevel(self.racine)
        # un clic dans la fenêtre principale ferme le panneau (pas le clic qui vient de l'ouvrir)
        self._panneau_recent = True
        self.racine.after(400, lambda: setattr(self, "_panneau_recent", False))
        if not getattr(self, "_clic_dehors_pose", False):
            self.racine.bind("<ButtonPress>", self._clic_hors_panneau, add="+")
            self._clic_dehors_pose = True
        p.title("Personnaliser Liasse")
        p.configure(bg=th.fond)
        p.transient(self.racine)
        p.resizable(False, True)
        barre_titre(p, th.sombre, th)
        if position:
            p.geometry(position)
        else:
            x = self.racine.winfo_rootx() + self.racine.winfo_width() - px(470)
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

        panneau = p  # (p désigne plus bas le contenu défilant)

        def molette(e):
            # la fenêtre sous la souris décide (sous Windows la molette va à la fenêtre qui a le clavier)
            try:
                sous = panneau.winfo_containing(e.x_root, e.y_root)
                dedans = sous is not None and sous.winfo_toplevel() is panneau
            except (tk.TclError, KeyError, AttributeError):
                dedans = False
            if not dedans or contenu.winfo_height() <= toile.winfo_height():
                return None
            if getattr(e, "num", None) in (4, 5):
                pas = -1 if e.num == 4 else 1
            else:
                pas = -1 if e.delta > 0 else 1
                if not MAC and abs(e.delta) >= 240:
                    pas *= abs(e.delta) // 120
            toile.yview_scroll(pas * 2, "units")
            return "break"
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            p.bind_all(sequence, molette, add="+")
        p.bind("<Destroy>", lambda e: e.widget is p and [p.unbind_all(q) for q in
                                                        ("<MouseWheel>", "<Button-4>", "<Button-5>")])
        parent_panneau = p
        p = contenu
        sections = []  # (nom court, carte) : raccourcis en haut du panneau

        def section(titre, sous=None, court=None):
            c = Carte(p, th, marge=8)
            c.pack(fill="x", padx=px(6), pady=(px(2), 0))
            sections.append((court or titre, c))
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
                 bg=th.fond, fg=th.discret, font=th.f(9), anchor="w", justify="left", wraplength=px(370)).pack(
            fill="x", padx=px(18), pady=(0, px(4)))

        s = section("Thème", "Toutes les couleurs de la fenêtre : fonds, colonne, cartes, texte et document.")
        galerie = tk.Frame(s, bg=th.carte)
        galerie.pack(anchor="w")
        self._apercus = []
        choisi_cle = r.get("ambiance", "papier")
        for i, (cle, a) in enumerate(theme.AMBIANCES.items()):
            choisi = cle == choisi_cle
            img = theme.photo(theme.image_apercu(cle, px(158), px(88), choisi, th.accent, th.carte, px(10)))
            self._apercus.append(img)
            cellule = tk.Frame(galerie, bg=th.carte, cursor="hand2")
            cellule.grid(row=i // 2, column=i % 2, padx=(0, px(10)) if i % 2 == 0 else 0, pady=(0, px(8)),
                         sticky="w")
            vignette = tk.Label(cellule, image=img, bg=th.carte, bd=0, cursor="hand2")
            vignette.pack(anchor="w")
            ligne_nom = tk.Frame(cellule, bg=th.carte)
            ligne_nom.pack(fill="x", pady=(px(3), 0))
            nom = tk.Label(ligne_nom, text=a["nom"], bg=th.carte, fg=th.texte if choisi else th.discret,
                           font=th.f(9, "bold") if choisi else th.f(9), anchor="w")
            nom.pack(side="left")
            if a["sombre"]:
                tk.Label(ligne_nom, text="sombre", bg=th.carte, fg=th.discret, font=th.f(8)).pack(side="right")
            for w in (cellule, vignette, nom, ligne_nom):
                w.bind("<Button-1>", lambda e, c=cle: self.changer_reglage("ambiance", c))
        self.var_systeme = tk.BooleanVar(value=bool(r.get("suivre_systeme")))
        Interrupteur(s, th, "Passer en sombre avec le système", self.var_systeme,
                     commande=lambda: self.changer_reglage("suivre_systeme", self.var_systeme.get()),
                     aide="« " + theme.AMBIANCES[theme.AMBIANCE_SOMBRE_AUTO]["nom"]
                          + " » quand l’ordinateur est en sombre.").pack(fill="x", pady=(px(2), 0))

        s = section("Couleur principale", "Boutons, sélections et mises en avant.", court="Couleur")
        grille = tk.Frame(s, bg=th.carte)
        grille.pack(anchor="w")
        self._pastilles = []
        teinte_theme = theme.AMBIANCES[th.ambiance]["accent"]
        choix_couleurs = [("theme", ("Du thème", teinte_theme, None))] + list(theme.PALETTES.items())
        for i, (cle, (nom, accent, second)) in enumerate(choix_couleurs):
            choisie = r.get("palette", "theme") == cle and not r.get("accent_perso")
            if cle == "theme" and r.get("palette") not in theme.PALETTES and not r.get("accent_perso"):
                choisie = True
            img = theme.photo(theme.image_pastille(accent, th.carte, px(34), choisie, th.texte))
            self._pastilles.append(img)
            cellule = tk.Frame(grille, bg=th.carte)
            cellule.grid(row=i // 5, column=i % 5, padx=px(3), pady=px(2))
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
            gardes = {k: v for k, v in self.reglages.items()
                      if k in ("maj_auto", "derniere_verification", "dossier_export", "onglet", "pdf_recents",
                               "pdf_positions", "pdf_vue", "signatures")}
            self.reglages = dict(theme.DEFAUT, **gardes)
            self.appliquer_apparence()
        Bouton(bas, th, "Fermer", parent_panneau.destroy, "plein").pack(side="right")
        Bouton(bas, th, "Rétablir l’apparence d’origine", retablir, "fantome", petit=True).pack(side="left")
        self._navigation_panneau(parent_panneau, toile, contenu, defil, sections)

    def _navigation_panneau(self, fenetre, toile, contenu, defil, sections):
        """Panneau défilant : raccourcis vers chaque partie en haut (la partie visible est mise en avant), et une
        pastille « plus bas » tant qu'il reste des réglages sous le bord de la fenêtre."""
        th = self.th
        barre = tk.Frame(fenetre, bg=th.fond)
        barre.pack(side="top", fill="x", before=defil)
        rangee = tk.Frame(barre, bg=th.fond)
        rangee.pack(fill="x", padx=px(12), pady=(px(8), px(6)))
        tk.Frame(barre, bg=th.bordure, height=1).pack(fill="x")
        puces = []
        visee = {"carte": None}  # partie choisie par un raccourci (reste en avant tant qu'elle est visible)

        def aller(carte):
            hauteur = max(contenu.winfo_height(), 1)
            visee["carte"] = carte
            toile.yview_moveto(max(0.0, (carte.winfo_y() - px(4)) / hauteur))
            suivre()

        for nom, carte in sections:
            puce = tk.Label(rangee, text=nom, bg=th.carte, fg=th.discret, font=th.f(9), padx=px(9), pady=px(3),
                            cursor="hand2", highlightthickness=1, highlightbackground=th.bordure)
            puce.pack(side="left", padx=(0, px(5)), pady=(0, px(4)))
            puce.bind("<Button-1>", lambda e, c=carte: aller(c))
            puces.append((puce, carte))

        plus = tk.Label(fenetre, text="▾  Plus de réglages plus bas", bg=th.accent, fg=th.sur_accent,
                        font=th.f(9, "bold"), padx=px(12), pady=px(4), cursor="hand2")
        plus.bind("<Button-1>", lambda e: toile.yview_scroll(1, "pages"))

        def suivre(*_):
            try:
                haut, bas = toile.yview()
            except tk.TclError:
                return
            # partie visible : la dernière dont le haut est passé sous le haut de la fenêtre
            y = haut * max(contenu.winfo_height(), 1) + px(30)
            actuelle = puces[0][0] if puces else None
            for puce, carte in puces:
                if carte.winfo_y() <= y:
                    actuelle = puce
            if puces and bas >= 0.995:  # tout en bas : la dernière partie
                actuelle = puces[-1][0]
            haut_vu, bas_vu = haut * contenu.winfo_height(), bas * contenu.winfo_height()
            for puce, carte in puces:
                if carte is visee["carte"] and haut_vu - 2 <= carte.winfo_y() < bas_vu:
                    actuelle = puce
            for puce, _carte in puces:
                choisie = puce is actuelle
                puce.configure(bg=th.accent_doux if choisie else th.carte, fg=th.accent if choisie else th.discret,
                               highlightbackground=th.accent if choisie else th.bordure,
                               font=th.f(9, "bold") if choisie else th.f(9))
            if bas < 0.995:
                plus.place(in_=toile, relx=0.5, rely=1.0, anchor="s", y=-px(10))
                plus.lift()
            else:
                plus.place_forget()

        def defilement(premier, dernier):
            defil.set(premier, dernier)
            suivre()
        toile.configure(yscrollcommand=defilement)
        toile.bind("<Configure>", lambda e: toile.after_idle(suivre), add="+")
        fenetre.after(200, suivre)

    def lancer(self):
        self.racine.mainloop()


if __name__ == "__main__":
    import lancer as _lanceur
    _lanceur.main()
