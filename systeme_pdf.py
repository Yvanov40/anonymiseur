"""Intégration au système, pour que l'Anonymiseur serve de lecteur PDF par défaut :
  - un PDF ouvert depuis l'Explorateur / le Finder s'ouvre dans la fenêtre déjà lancée (une seule fenêtre) ;
  - inscription comme lecteur PDF (Windows : « Ouvrir avec », applications par défaut ; Mac : Finder) ;
  - impression : boîte d'impression de Windows (choix de l'imprimante, des pages et du nombre de copies),
    lp sur Mac et Linux.
"""
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
from pathlib import Path

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
IDENTIFIANT_MAC = "fr.usage-interne.anonymiseur"
PROGID = "Anonymiseur.PDF"
EXTENSIONS_LECTEUR = (".pdf",)


def fichiers_arguments(arguments):
    """(fichiers à ouvrir, imprimer ?) d'après la ligne de commande (« Anonymiseur.exe fichier.pdf »,
    « Anonymiseur.exe --imprimer fichier.pdf »)."""
    imprimer = "--imprimer" in arguments
    fichiers = []
    for a in arguments:
        if a.startswith("-"):
            continue
        try:
            p = Path(a)
            if p.is_file():
                fichiers.append(str(p.resolve()))
        except OSError:
            pass
    return fichiers, imprimer


# ------------------------------------------------------------------ une seule fenêtre

def _fichier_instance():
    import theme
    return theme.dossier_reglages() / "instance.json"


def envoyer_a_instance(fichiers, action="ouvrir", delai=2.0):
    """Confie les fichiers à l'Anonymiseur déjà ouvert. Renvoie True s'il les a pris."""
    try:
        infos = json.loads(_fichier_instance().read_text(encoding="utf-8"))
        with socket.create_connection(("127.0.0.1", int(infos["port"])), timeout=delai) as s:
            s.settimeout(delai)
            message = {"jeton": infos["jeton"], "action": action, "fichiers": list(fichiers)}
            s.sendall(json.dumps(message).encode("utf-8") + b"\n")
            return s.recv(16).startswith(b"ok")
    except (OSError, ValueError, KeyError):
        return False


class Instance:
    """Écoute (sur cet ordinateur seulement) les fichiers envoyés par un second lancement."""

    def __init__(self, rappel):
        self.rappel = rappel  # rappel(fichiers, action), appelé depuis un fil : à relayer vers Tk
        self.jeton = secrets.token_hex(16)
        self.serveur = None

    def demarrer(self):
        try:
            self.serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.serveur.bind(("127.0.0.1", 0))
            self.serveur.listen(5)
            port = self.serveur.getsockname()[1]
            f = _fichier_instance()
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"port": port, "jeton": self.jeton, "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            self.serveur = None
            return False
        threading.Thread(target=self._ecouter, daemon=True).start()
        return True

    def _ecouter(self):
        while self.serveur is not None:
            try:
                connexion, _ = self.serveur.accept()
            except OSError:
                return
            with connexion:
                try:
                    connexion.settimeout(3)
                    donnees = b""
                    while not donnees.endswith(b"\n") and len(donnees) < 1_000_000:
                        morceau = connexion.recv(65536)
                        if not morceau:
                            break
                        donnees += morceau
                    message = json.loads(donnees.decode("utf-8"))
                    if message.get("jeton") != self.jeton:
                        continue
                    fichiers = [str(f) for f in message.get("fichiers", []) if Path(str(f)).is_file()]
                    connexion.sendall(b"ok\n")
                    self.rappel(fichiers, message.get("action", "ouvrir"))
                except (OSError, ValueError):
                    continue

    def arreter(self):
        serveur, self.serveur = self.serveur, None
        if serveur is not None:
            try:
                serveur.close()
            except OSError:
                pass
            try:
                infos = json.loads(_fichier_instance().read_text(encoding="utf-8"))
                if infos.get("jeton") == self.jeton:
                    _fichier_instance().unlink()
            except (OSError, ValueError):
                pass


# ------------------------------------------------------------------ lecteur PDF par défaut

def executable():
    """Programme à lancer pour ouvrir un fichier (application installée, ou script en développement)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{Path(__file__).with_name("lancer.py")}"'


def inscrire_windows():
    """Inscrit l'Anonymiseur parmi les lecteurs PDF de Windows, pour ce compte (sans droits administrateur) :
    « Ouvrir avec », et la page « Applications par défaut ». Ne change PAS le lecteur par défaut tout seul."""
    if not WINDOWS:
        return False
    import winreg
    commande = executable()
    icone = sys.executable if getattr(sys, "frozen", False) else ""
    valeurs = [
        (rf"Software\Classes\{PROGID}", "", "Document PDF"),
        (rf"Software\Classes\{PROGID}", "FriendlyTypeName", "Document PDF"),
        (rf"Software\Classes\{PROGID}\DefaultIcon", "", f"{icone},0" if icone else ""),
        (rf"Software\Classes\{PROGID}\shell\open", "FriendlyAppName", "Anonymiseur"),
        (rf"Software\Classes\{PROGID}\shell\open\command", "", f'{commande} "%1"'),
        (rf"Software\Classes\{PROGID}\shell\print\command", "", f'{commande} --imprimer "%1"'),
        (r"Software\Classes\.pdf\OpenWithProgids", PROGID, ""),
        (r"Software\Classes\Applications\Anonymiseur.exe\SupportedTypes", ".pdf", ""),
        (r"Software\Anonymiseur\Capabilities", "ApplicationName", "Anonymiseur"),
        (r"Software\Anonymiseur\Capabilities", "ApplicationDescription",
         "Lecteur PDF : lire, annoter, signer, organiser, modifier le texte, anonymiser"),
        (r"Software\Anonymiseur\Capabilities\FileAssociations", ".pdf", PROGID),
        (r"Software\RegisteredApplications", "Anonymiseur", r"Software\Anonymiseur\Capabilities"),
    ]
    try:
        for chemin, nom, valeur in valeurs:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, chemin, 0, winreg.KEY_SET_VALUE) as cle:
                winreg.SetValueEx(cle, nom, 0, winreg.REG_SZ, valeur)
        # Explorateur prévenu : la liste « Ouvrir avec » est mise à jour tout de suite
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
        return True
    except OSError:
        return False


def inscription_windows_ok():
    if not WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROGID}\shell\open\command") as cle:
            return winreg.QueryValueEx(cle, "")[0] == f'{executable()} "%1"'
    except OSError:
        return False


def lecteur_par_defaut_mac():
    """Mac : l'Anonymiseur devient l'application des PDF (comme « Lire les informations > Ouvrir avec >
    Tout modifier » dans le Finder). Renvoie True si macOS l'a accepté."""
    if not MAC:
        return False
    try:
        import ctypes
        cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cs = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreServices.framework/CoreServices")
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cs.LSSetDefaultRoleHandlerForContentType.restype = ctypes.c_int32
        cs.LSSetDefaultRoleHandlerForContentType.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        utf8 = 0x08000100
        genre = cf.CFStringCreateWithCString(None, b"com.adobe.pdf", utf8)
        appli = cf.CFStringCreateWithCString(None, IDENTIFIANT_MAC.encode(), utf8)
        return cs.LSSetDefaultRoleHandlerForContentType(genre, 0xFFFFFFFF, appli) == 0
    except Exception:  # noqa: BLE001
        return False


def est_lecteur_par_defaut():
    """True / False si l'on sait dire si l'Anonymiseur ouvre les PDF par défaut, None sinon."""
    try:
        if WINDOWS:
            import winreg
            chemin = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.pdf\UserChoice"
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chemin) as cle:
                    return winreg.QueryValueEx(cle, "ProgId")[0] == PROGID
            except FileNotFoundError:
                return False
        if MAC:
            import ctypes
            cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            cs = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreServices.framework/CoreServices")
            cf.CFStringCreateWithCString.restype = ctypes.c_void_p
            cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
            cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
            cs.LSCopyDefaultRoleHandlerForContentType.restype = ctypes.c_void_p
            cs.LSCopyDefaultRoleHandlerForContentType.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            genre = cf.CFStringCreateWithCString(None, b"com.adobe.pdf", 0x08000100)
            appli = cs.LSCopyDefaultRoleHandlerForContentType(genre, 0xFFFFFFFF)
            if not appli:
                return False
            tampon = ctypes.create_string_buffer(512)
            cf.CFStringGetCString(appli, tampon, 512, 0x08000100)
            return tampon.value.decode(errors="replace").lower() == IDENTIFIANT_MAC.lower()
        sortie = subprocess.run(["xdg-mime", "query", "default", "application/pdf"], capture_output=True, text=True,
                                timeout=5).stdout
        return "anonymiseur" in sortie.lower()
    except Exception:  # noqa: BLE001
        return None


def devenir_lecteur_par_defaut(exemple=None):
    """Fait le nécessaire pour que l'Anonymiseur devienne le lecteur PDF par défaut. Renvoie un message à
    afficher. Windows ne permet pas à un programme de se déclarer seul par défaut : la fenêtre « Ouvrir
    avec » de Windows est ouverte, il suffit d'y choisir l'Anonymiseur et « Toujours »."""
    if WINDOWS:
        inscrire_windows()
        if exemple is None or not Path(exemple).is_file():
            exemple = Path(os.environ.get("TEMP", ".")) / "exemple.pdf"
            if not exemple.exists():
                import pymupdf
                d = pymupdf.open()
                d.new_page().insert_text((72, 72), "Exemple", fontsize=12)
                d.save(str(exemple))
                d.close()
        try:
            subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", str(exemple)])
            return ("Dans la fenêtre de Windows, choisissez « Anonymiseur » puis « Toujours » : tous les PDF "
                    "s’ouvriront ici.")
        except OSError:
            os.startfile("ms-settings:defaultapps")  # noqa: S606
            return "Dans « Applications par défaut », cherchez « .pdf » et choisissez « Anonymiseur »."
    if MAC:
        if lecteur_par_defaut_mac():
            return "✓ L’Anonymiseur est maintenant le lecteur PDF par défaut de ce Mac."
        return ("Dans le Finder : clic droit sur un PDF > Lire les informations > « Ouvrir avec » : Anonymiseur, "
                "puis « Tout modifier… ».")
    try:
        subprocess.run(["xdg-mime", "default", "anonymiseur.desktop", "application/pdf"], check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass
    return "Choisissez l’Anonymiseur comme application des PDF dans les réglages de votre bureau."


# ------------------------------------------------------------------ impression

def imprimer(doc, fenetre=None, titre="Document"):
    """Imprime un document PyMuPDF (tel qu'affiché, modifications comprises). Windows : boîte d'impression du
    système. Ailleurs : renvoie None et laisse lecteur_pdf proposer sa petite fenêtre (imprimante, pages,
    copies) puis appeler imprimer_lp. Renvoie un message, ou None si rien n'a été fait."""
    if WINDOWS:
        return imprimer_windows(doc, fenetre, titre)
    return None


def imprimantes_lp():
    """[(nom, par défaut ?)] des imprimantes connues de CUPS (Mac, Linux)."""
    noms, defaut = [], None
    try:
        sortie = subprocess.run(["lpstat", "-a"], capture_output=True, text=True, timeout=5).stdout
        noms = [l.split()[0] for l in sortie.splitlines() if l.strip()]
        d = subprocess.run(["lpstat", "-d"], capture_output=True, text=True, timeout=5).stdout
        if ":" in d:
            defaut = d.split(":", 1)[1].strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return [(n, n == defaut) for n in noms]


def imprimer_lp(doc, imprimante=None, pages=None, copies=1, titre="Document"):
    """Mac / Linux : envoie le PDF (état affiché) à lp. pages : « 1-3,5 » ou None."""
    import tempfile
    fichier = Path(tempfile.gettempdir()) / f"impression_{os.getpid()}.pdf"
    fichier.write_bytes(doc.tobytes(garbage=1, deflate=True))
    commande = ["lp", "-t", titre, "-n", str(max(1, int(copies)))]
    if imprimante:
        commande += ["-d", imprimante]
    if pages:
        commande += ["-P", pages]
    commande.append(str(fichier))
    resultat = subprocess.run(commande, capture_output=True, text=True, timeout=60)
    if resultat.returncode != 0:
        raise OSError(resultat.stderr.strip() or "lp a refusé l’impression")
    return "Document envoyé à l’imprimante" + (f" « {imprimante} »" if imprimante else "") + "."


if WINDOWS:
    import ctypes
    from ctypes import wintypes

    class PRINTDLGW(ctypes.Structure):
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            _pack_ = 1
        _fields_ = [("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND),
                    ("hDevMode", wintypes.HGLOBAL), ("hDevNames", wintypes.HGLOBAL), ("hDC", wintypes.HDC),
                    ("Flags", wintypes.DWORD), ("nFromPage", wintypes.WORD), ("nToPage", wintypes.WORD),
                    ("nMinPage", wintypes.WORD), ("nMaxPage", wintypes.WORD), ("nCopies", wintypes.WORD),
                    ("hInstance", wintypes.HINSTANCE), ("lCustData", wintypes.LPARAM),
                    ("lpfnPrintHook", ctypes.c_void_p), ("lpfnSetupHook", ctypes.c_void_p),
                    ("lpPrintTemplateName", wintypes.LPCWSTR), ("lpSetupTemplateName", wintypes.LPCWSTR),
                    ("hPrintTemplate", wintypes.HGLOBAL), ("hSetupTemplate", wintypes.HGLOBAL)]

    class DOCINFOW(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_int), ("lpszDocName", wintypes.LPCWSTR), ("lpszOutput", wintypes.LPCWSTR),
                    ("lpszDatatype", wintypes.LPCWSTR), ("fwType", wintypes.DWORD)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    # bibliothèques chargées à part : leurs déclarations de types ne gênent pas le reste de l'application
    _gdi = ctypes.WinDLL("gdi32")
    _comdlg = ctypes.WinDLL("comdlg32")
    _noyau = ctypes.WinDLL("kernel32")
    _gdi.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    _gdi.CreateDCW.restype = wintypes.HDC
    _gdi.StartDocW.argtypes = [wintypes.HDC, ctypes.POINTER(DOCINFOW)]
    _gdi.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    for _f in ("StartPage", "EndPage", "EndDoc", "AbortDoc", "DeleteDC"):
        getattr(_gdi, _f).argtypes = [wintypes.HDC]
    _gdi.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    _gdi.StretchDIBits.argtypes = [wintypes.HDC] + [ctypes.c_int] * 8 + [
        ctypes.c_void_p, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT, wintypes.DWORD]
    _comdlg.PrintDlgW.argtypes = [ctypes.POINTER(PRINTDLGW)]
    _comdlg.CommDlgExtendedError.restype = wintypes.DWORD
    _noyau.GlobalFree.argtypes = [wintypes.HGLOBAL]


def imprimer_windows(doc, fenetre=None, titre="Document"):
    """Boîte d'impression de Windows, puis impression page par page (rendu à 300 points par pouce)."""
    comdlg, gdi = _comdlg, _gdi
    pd = PRINTDLGW()
    pd.lStructSize = ctypes.sizeof(PRINTDLGW)
    try:
        pd.hwndOwner = int(fenetre.winfo_toplevel().wm_frame(), 16) if fenetre is not None else None
    except Exception:  # noqa: BLE001
        pd.hwndOwner = None
    pd.Flags = 0x100 | 0x40000 | 0x4  # PD_RETURNDC | PD_USEDEVMODECOPIESANDCOLLATE | PD_NOSELECTION
    pd.nFromPage, pd.nToPage = 1, len(doc)
    pd.nMinPage, pd.nMaxPage = 1, len(doc)
    pd.nCopies = 1
    if not comdlg.PrintDlgW(ctypes.byref(pd)):
        erreur = comdlg.CommDlgExtendedError()
        if erreur:
            raise OSError(f"boîte d’impression de Windows indisponible (code {erreur})")
        return None  # annulé
    try:
        if pd.Flags & 0x2:  # PD_PAGENUMS
            pages = list(range(max(1, pd.nFromPage) - 1, min(len(doc), pd.nToPage)))
        else:
            pages = list(range(len(doc)))
        imprimer_sur(pd.hDC, doc, pages, titre)
    finally:
        if pd.hDC:
            gdi.DeleteDC(pd.hDC)
        for h in (pd.hDevMode, pd.hDevNames):
            if h:
                _noyau.GlobalFree(h)
    return f"{len(pages)} page(s) envoyée(s) à l’imprimante."


def imprimer_sur(hdc, doc, pages, titre="Document", sortie=None, dpi_max=300):
    """Imprime des pages sur un contexte d'imprimante Windows (sortie : fichier, pour les essais)."""
    from PIL import Image
    gdi = _gdi
    info = DOCINFOW()
    info.cbSize = ctypes.sizeof(DOCINFOW)
    info.lpszDocName = titre
    info.lpszOutput = sortie
    if gdi.StartDocW(hdc, ctypes.byref(info)) <= 0:
        raise OSError("l’imprimante a refusé le document")
    try:
        largeur, hauteur = gdi.GetDeviceCaps(hdc, 8), gdi.GetDeviceCaps(hdc, 10)       # HORZRES, VERTRES
        dpi_x, dpi_y = gdi.GetDeviceCaps(hdc, 88), gdi.GetDeviceCaps(hdc, 90)          # LOGPIXELSX/Y
        for n in pages:
            page = doc[n]
            # page posée dans la zone imprimable : taille réelle si elle y tient, sinon réduite
            pl, ph = page.rect.width / 72 * dpi_x, page.rect.height / 72 * dpi_y
            k = min(1.0, largeur / pl, hauteur / ph)
            l_imp, h_imp = int(pl * k), int(ph * k)
            x, y = (largeur - l_imp) // 2, (hauteur - h_imp) // 2
            dpi = min(dpi_max, max(dpi_x, dpi_y))
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            octets = image.tobytes("raw", "BGRX")
            entete = BITMAPINFOHEADER()
            entete.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            entete.biWidth, entete.biHeight = image.width, -image.height  # lignes de haut en bas
            entete.biPlanes, entete.biBitCount, entete.biCompression = 1, 32, 0
            gdi.StartPage(hdc)
            gdi.SetStretchBltMode(hdc, 4)  # HALFTONE
            tampon = ctypes.create_string_buffer(octets, len(octets))
            gdi.StretchDIBits(hdc, x, y, l_imp, h_imp, 0, 0, image.width, image.height, tampon,
                              ctypes.byref(entete), 0, 0x00CC0020)
            gdi.EndPage(hdc)
        gdi.EndDoc(hdc)
    except Exception:
        gdi.AbortDoc(hdc)
        raise


def essai_impression_windows(doc, sortie):
    """Autotest : impression vers « Microsoft Print to PDF » dans un fichier (sans boîte de dialogue).
    Renvoie True si le fichier a été produit, None si cette imprimante n'existe pas."""
    gdi = _gdi
    hdc = gdi.CreateDCW("WINSPOOL", "Microsoft Print to PDF", None, None)
    if not hdc:
        return None
    try:
        imprimer_sur(hdc, doc, list(range(len(doc))), "Essai", sortie=str(sortie), dpi_max=150)
    finally:
        gdi.DeleteDC(hdc)
    return Path(sortie).exists() and Path(sortie).stat().st_size > 0
