# -*- coding: utf-8 -*-
"""
Fermeture des fenêtres ouvertes sous Windows, avec interface graphique.

- La liste montre toutes les fenêtres ouvertes sur l'ordinateur.
- Cliquez sur une ligne pour la cocher ou la décocher.
- "Tout cocher" puis un clic sur les fenêtres à garder, et "Fermer".
- Clic droit sur une ligne : afficher cette fenêtre au premier plan.

La fermeture est « polie » : c'est comme cliquer sur la croix de chaque
fenêtre. Si un document n'est pas enregistré, le programme vous demandera
s'il faut l'enregistrer.

Fonctionne uniquement sous Windows. Nécessite seulement Python 3.
"""

import os
import sys
import tkinter as tk
import echelle
from echelle import px
from tkinter import ttk, messagebox

WINDOWS = sys.platform.startswith("win")

# Polices : la première installée sur l'ordinateur est utilisée
POLICES_PREFEREES = ("Garamond", "EB Garamond", "Adobe Garamond Pro",
                     "Cormorant Garamond", "Georgia", "Times New Roman")
POLICE = "Times"  # remplacée au démarrage

# Palette : bleu nuit (14, 45, 57) et or (167, 125, 47)
FOND = "#f7f4ee"
CARTE = "#fffdf9"
BORDURE = "#e2dacb"
TEXTE = "#1c2a30"
DISCRET = "#7c7466"
BLEU, BLEU_SURVOL = "#0e2d39", "#0a2029"
OR, OR_SURVOL = "#a77d2f", "#8a6726"
ROUGE, ROUGE_SURVOL = "#a3402e", "#863324"
GRIS, GRIS_SURVOL = "#eee8dc", "#e3dac8"

CLASSES_SYSTEME = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                   "Windows.UI.Core.CoreWindow"}


# ----------------------------------------------------------------------
# Accès aux fenêtres de Windows
# ----------------------------------------------------------------------
if WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        dwmapi = None

    ProcEnum = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (ProcEnum, wintypes.LPARAM)
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.IsWindow.argtypes = (wintypes.HWND,)
    user32.IsIconic.argtypes = (wintypes.HWND,)
    user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    kernel32.GetConsoleWindow.restype = wintypes.HWND
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_APPWINDOW = 0x00040000
    GW_OWNER = 4
    WM_CLOSE = 0x0010
    DWMWA_CLOAKED = 14


def _nom_programme(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return "?"
    try:
        tampon = ctypes.create_unicode_buffer(1024)
        taille = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, tampon, ctypes.byref(taille)):
            return os.path.basename(tampon.value)
        return "?"
    finally:
        kernel32.CloseHandle(h)


def _est_cachee(hwnd):
    """Fenêtres « fantômes » de Windows 10/11 (applications en arrière-plan)."""
    if dwmapi is None:
        return False
    valeur = ctypes.c_int(0)
    try:
        dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CLOAKED,
                                     ctypes.byref(valeur), ctypes.sizeof(valeur))
    except Exception:
        return False
    return valeur.value != 0


def lister_fenetres():
    """Retourne les fenêtres visibles, comme celles de la barre des tâches."""
    if not WINDOWS:
        return []
    fenetres = []
    moi = os.getpid()
    console = kernel32.GetConsoleWindow()

    def rappel(hwnd, _):
        if not hwnd or not user32.IsWindowVisible(hwnd) or hwnd == console:
            return True
        longueur = user32.GetWindowTextLengthW(hwnd)
        if longueur == 0:
            return True
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex & WS_EX_TOOLWINDOW and not ex & WS_EX_APPWINDOW:
            return True
        if user32.GetWindow(hwnd, GW_OWNER) and not ex & WS_EX_APPWINDOW:
            return True
        if _est_cachee(hwnd):
            return True
        classe = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, classe, 256)
        if classe.value in CLASSES_SYSTEME:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == moi:
            return True  # on ne liste pas cette application elle-même
        titre = ctypes.create_unicode_buffer(longueur + 1)
        user32.GetWindowTextW(hwnd, titre, longueur + 1)
        fenetres.append({"hwnd": hwnd, "titre": titre.value,
                         "programme": _nom_programme(pid.value), "cochee": False})
        return True

    user32.EnumWindows(ProcEnum(rappel), 0)
    fenetres.sort(key=lambda f: (f["programme"].lower(), f["titre"].lower()))
    return fenetres


def fermer_fenetre(hwnd):
    if WINDOWS and user32.IsWindow(hwnd):
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def afficher_fenetre(hwnd):
    if WINDOWS and user32.IsWindow(hwnd):
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)


# ----------------------------------------------------------------------
# Interface
# ----------------------------------------------------------------------
class Application:
    def __init__(self, root, parent=None):
        """parent : cadre dans lequel s'afficher (None = fenêtre autonome)."""
        echelle.adapter(root)  # tout s'adapte à la taille de l'écran
        global POLICE
        from tkinter import font as tkfont
        installees = {f.lower(): f for f in tkfont.families(root)}
        POLICE = next((installees[p.lower()] for p in POLICES_PREFEREES if p.lower() in installees), "Times")

        self.root = root
        self.parent = parent if parent is not None else root
        if parent is None:
            root.title("Fermer les fenêtres")
            root.geometry(f"{px(1100)}x{px(720)}")
            root.minsize(px(900), px(500))
            root.configure(bg=FOND)

        self.fenetres = []
        self.var_filtre = tk.StringVar()
        self.var_filtre.trace_add("write", lambda *_: self._afficher())
        self.var_statut = tk.StringVar(value="Prêt.")
        self.var_resume = tk.StringVar()

        self._styles()
        self._construire()
        self.actualiser()

    # --- styles --------------------------------------------------------
    def _styles(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure(".", background=FOND, foreground=TEXTE, font=(POLICE, 11))
        s.configure("TFrame", background=FOND)
        s.configure("Titre.Carte.TLabel", background=CARTE, foreground=TEXTE, font=(POLICE, 11, "bold"))
        s.configure("Discret.TLabel", background=FOND, foreground=DISCRET, font=(POLICE, 10))
        s.configure("Resume.TLabel", background=FOND, foreground=BLEU, font=(POLICE, 12, "italic"))
        s.configure("TEntry", fieldbackground="#fbf8f2", foreground=TEXTE, padding=7,
                    bordercolor=BORDURE, lightcolor=BORDURE, darkcolor=BORDURE)
        s.map("TEntry", bordercolor=[("focus", BLEU)], lightcolor=[("focus", BLEU)])

        def bouton(nom, fond, survol, texte="white", gras=True, marge=(14, 8)):
            s.configure(nom, background=fond, foreground=texte, padding=marge,
                        borderwidth=0, focusthickness=0, focuscolor=fond,
                        bordercolor=fond, lightcolor=fond, darkcolor=fond,
                        font=(POLICE, 11, "bold" if gras else "normal"))
            s.map(nom,
                  background=[("disabled", "#d6ccbc"), ("pressed", survol), ("active", survol)],
                  lightcolor=[("active", survol)], darkcolor=[("active", survol)],
                  bordercolor=[("active", survol)], foreground=[("disabled", "#faf6ef")])

        bouton("Bleu.TButton", BLEU, BLEU_SURVOL)
        bouton("Or.TButton", OR, OR_SURVOL)
        bouton("GrandRouge.TButton", ROUGE, ROUGE_SURVOL, marge=(22, 10))
        bouton("Gris.TButton", GRIS, GRIS_SURVOL, texte=TEXTE, gras=False)

        s.configure("Fenetres.Treeview", background=CARTE, fieldbackground=CARTE, foreground=TEXTE,
                    rowheight=30, borderwidth=0, font=(POLICE, 11))
        s.layout("Fenetres.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("Treeview.Heading", background="#efe9de", foreground=DISCRET,
                    font=(POLICE, 10, "bold"), borderwidth=0, padding=(10, 8), relief="flat")
        s.map("Treeview.Heading", background=[("active", GRIS)])
        s.configure("Vertical.TScrollbar", background="#d3cab9", troughcolor=CARTE,
                    bordercolor=CARTE, lightcolor="#d3cab9", darkcolor="#d3cab9",
                    arrowcolor=DISCRET, gripcount=0)

    def _carte(self, parent):
        return tk.Frame(parent, bg=CARTE, highlightbackground=BORDURE, highlightthickness=1)

    # --- construction --------------------------------------------------
    def _construire(self):
        bandeau = tk.Frame(self.parent, bg=BLEU)
        bandeau.pack(fill="x")
        tk.Label(bandeau, text="Fermer les fenêtres", bg=BLEU, fg="white",
                 font=(POLICE, 21)).pack(anchor="w", padx=24, pady=(14, 0))
        tk.Label(bandeau, text="Cochez ce que vous voulez fermer, gardez le reste, et faites place nette.",
                 bg=BLEU, fg="#d4b170", font=(POLICE, 11, "italic")).pack(anchor="w", padx=24, pady=(1, 14))

        etat = ttk.Frame(self.parent, padding=(22, 0, 22, 14))
        etat.pack(fill="x", side="bottom")
        ttk.Label(etat, textvariable=self.var_statut, style="Discret.TLabel").pack(side="left")
        ttk.Label(etat, text="Astuce : un clic sur une ligne la coche ou la décoche.   "
                             "Clic droit : afficher la fenêtre au premier plan.",
                  style="Discret.TLabel").pack(side="right")

        corps = ttk.Frame(self.parent, padding=(22, 18, 22, 0))
        corps.pack(fill="both", expand=True)

        # Recherche
        zone = ttk.Frame(corps)
        zone.pack(fill="x")
        carte = self._carte(zone)
        carte.pack(side="left", fill="x", expand=True, padx=(0, 14))
        tk.Label(carte, text="F", bg=OR, fg="white", width=3,
                 font=(POLICE, 14, "bold")).grid(row=0, column=0, rowspan=2, sticky="ns", padx=(14, 12), pady=14)
        ttk.Label(carte, text="Filtrer la liste (titre ou programme)", style="Titre.Carte.TLabel").grid(
            row=0, column=1, sticky="sw", pady=(12, 0))
        ttk.Entry(carte, textvariable=self.var_filtre, font=(POLICE, 11)).grid(
            row=1, column=1, sticky="ew", pady=(4, 14), padx=(0, 14))
        carte.columnconfigure(1, weight=1)
        ttk.Button(zone, text="⟳  Actualiser", style="Bleu.TButton",
                   command=self.actualiser).pack(side="left", fill="y")

        ttk.Label(corps, textvariable=self.var_resume, style="Resume.TLabel").pack(anchor="w", pady=(16, 8))

        # Boutons
        actions = ttk.Frame(corps)
        actions.pack(fill="x", pady=14, side="bottom")
        for texte, cmd in (("Tout cocher", lambda: self._cocher_tout(True)),
                           ("Tout décocher", lambda: self._cocher_tout(False)),
                           ("Inverser", self._inverser)):
            ttk.Button(actions, text=texte, style="Gris.TButton", command=cmd).pack(side="left", padx=3)
        self.btn_fermer = ttk.Button(actions, text="✕  Fermer les fenêtres cochées",
                                     style="GrandRouge.TButton", command=self.fermer)
        self.btn_fermer.pack(side="right")

        # Tableau
        carte_table = self._carte(corps)
        carte_table.pack(fill="both", expand=True)
        self.arbre = ttk.Treeview(carte_table, columns=("case", "titre", "programme", "decision"),
                                  show="headings", selectmode="none", style="Fenetres.Treeview")
        for col, titre, largeur, ancre in (("case", "", 50, "center"), ("titre", "FENÊTRE", 560, "w"),
                                           ("programme", "PROGRAMME", 200, "w"),
                                           ("decision", "DÉCISION", 170, "w")):
            self.arbre.heading(col, text=titre, anchor=ancre)
            self.arbre.column(col, width=largeur, anchor=ancre, minwidth=40, stretch=col == "titre")
        defil = ttk.Scrollbar(carte_table, orient="vertical", command=self.arbre.yview)
        self.arbre.configure(yscrollcommand=defil.set)
        self.arbre.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)
        defil.pack(side="right", fill="y")
        self.arbre.tag_configure("cochee", background="#f5e3dd", foreground=ROUGE_SURVOL)
        self.arbre.tag_configure("libre", background=CARTE, foreground=TEXTE)
        self.message_vide = tk.Label(carte_table, bg=CARTE, fg=DISCRET, font=(POLICE, 12), justify="center")

        self.arbre.bind("<Button-1>", self._clic)
        self.arbre.bind("<Button-3>", self._clic_droit)

    # --- affichage -----------------------------------------------------
    def _visibles(self):
        filtre = self.var_filtre.get().strip().lower()
        return [i for i, f in enumerate(self.fenetres)
                if not filtre or filtre in f["titre"].lower() or filtre in f["programme"].lower()]

    def _afficher(self):
        if not hasattr(self, "arbre"):
            return
        self.arbre.delete(*self.arbre.get_children())
        for i in self._visibles():
            self.arbre.insert("", "end", iid=str(i))
            self._rafraichir(i)
        if not WINDOWS:
            self.message_vide.config(text="Cet outil fonctionne uniquement sous Windows.")
            self.message_vide.place(relx=0.5, rely=0.5, anchor="center")
        elif not self.fenetres:
            self.message_vide.config(text="Aucune fenêtre ouverte.")
            self.message_vide.place(relx=0.5, rely=0.5, anchor="center")
        elif not self.arbre.get_children():
            self.message_vide.config(text="Aucune fenêtre ne correspond au filtre.")
            self.message_vide.place(relx=0.5, rely=0.5, anchor="center")
        else:
            self.message_vide.place_forget()
        self._maj_resume()

    def _rafraichir(self, i):
        f = self.fenetres[i]
        self.arbre.item(str(i), values=("☑" if f["cochee"] else "☐", "  " + f["titre"],
                                        f["programme"], "✕  À fermer" if f["cochee"] else "Garder ouverte"),
                        tags=("cochee" if f["cochee"] else "libre",))

    def _maj_resume(self):
        n = sum(f["cochee"] for f in self.fenetres)
        self.var_resume.set(f"{len(self.fenetres)} fenêtre(s) ouverte(s)   ·   {n} cochée(s) pour fermeture")

    # --- actions -------------------------------------------------------
    def actualiser(self):
        """Relit la liste des fenêtres en gardant les coches déjà faites."""
        anciennes = {f["hwnd"]: f["cochee"] for f in self.fenetres}
        self.fenetres = lister_fenetres()
        for f in self.fenetres:
            f["cochee"] = anciennes.get(f["hwnd"], False)
        self._afficher()

    en_affichage = actualiser  # appelé par la boîte à outils quand on ouvre cet onglet

    def _clic(self, event):
        if self.arbre.identify_region(event.x, event.y) != "cell":
            return
        iid = self.arbre.identify_row(event.y)
        if iid:
            f = self.fenetres[int(iid)]
            f["cochee"] = not f["cochee"]
            self._rafraichir(int(iid))
            self._maj_resume()

    def _clic_droit(self, event):
        iid = self.arbre.identify_row(event.y)
        if iid:
            afficher_fenetre(self.fenetres[int(iid)]["hwnd"])

    def _cocher_tout(self, valeur):
        for i in self._visibles():
            self.fenetres[i]["cochee"] = valeur
            self._rafraichir(i)
        self._maj_resume()

    def _inverser(self):
        for i in self._visibles():
            self.fenetres[i]["cochee"] = not self.fenetres[i]["cochee"]
            self._rafraichir(i)
        self._maj_resume()

    def fermer(self):
        a_fermer = [f for f in self.fenetres if f["cochee"]]
        if not a_fermer:
            messagebox.showinfo("Rien à fermer", "Cochez d'abord les fenêtres à fermer.")
            return
        if not messagebox.askyesno("Confirmer", f"Fermer {len(a_fermer)} fenêtre(s) ?\n\n"
                                   "Les programmes avec un document non enregistré vous demanderont "
                                   "s'il faut l'enregistrer."):
            return
        for f in a_fermer:
            fermer_fenetre(f["hwnd"])
        self.var_statut.set(f"Demande de fermeture envoyée à {len(a_fermer)} fenêtre(s)…")
        self.btn_fermer.state(["disabled"])
        self.root.after(1500, self._apres_fermeture, len(a_fermer))

    def _apres_fermeture(self, demandees):
        self.btn_fermer.state(["!disabled"])
        self.actualiser()
        restantes = sum(f["cochee"] for f in self.fenetres)
        if restantes:
            self.var_statut.set(f"{demandees - restantes} fenêtre(s) fermée(s). {restantes} attendent "
                                "probablement une réponse (« Enregistrer ? »).")
        else:
            self.var_statut.set(f"{demandees} fenêtre(s) fermée(s).")


if __name__ == "__main__":
    if WINDOWS:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    fenetre = tk.Tk()
    Application(fenetre)
    try:
        fenetre.state("zoomed")
    except tk.TclError:
        fenetre.attributes("-zoomed", True)
    fenetre.mainloop()
