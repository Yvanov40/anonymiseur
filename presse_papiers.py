"""Copier-coller de FICHIERS avec le presse-papiers de Windows.

- fichiers_copies() : fichiers copiés dans l'Explorateur (Ctrl+C), pour les coller dans l'Anonymiseur.
- copier_fichiers(chemins) : met des fichiers dans le presse-papiers, pour les coller (Ctrl+V)
  dans l'Explorateur, un e-mail Outlook, Teams…

Hors Windows (tests), on se rabat sur le texte du presse-papiers : un chemin par ligne."""
import ctypes
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"

# Mac : le presse-papiers du Finder est lu et écrit par un petit script JavaScript for Automation
_MAC_LIRE = """
ObjC.import('AppKit');
function run(argv) {
  var pb = $.NSPasteboard.generalPasteboard;
  var out = [];
  // Liste des fichiers copiés dans le Finder (format reconnu par toutes les versions de macOS)
  var l = pb.propertyListForType($('NSFilenamesPboardType'));
  if (l && l.count) {
    for (var i = 0; i < l.count; i++) { out.push(l.objectAtIndex(i).js); }
  } else {
    var items = pb.pasteboardItems;
    for (var j = 0; items && j < items.count; j++) {
      var s = items.objectAtIndex(j).stringForType('public.file-url');
      if (s && s.js) { out.push($.NSURL.URLWithString(s).path.js); }
    }
  }
  return out.join('\\n');
}
"""
_MAC_ECRIRE = """
ObjC.import('AppKit');
function run(argv) {
  var pb = $.NSPasteboard.generalPasteboard;
  pb.clearContents;
  var arr = $.NSMutableArray.array;
  for (var i = 0; i < argv.length; i++) { arr.addObject($(argv[i])); }
  pb.declareTypesOwner($.NSArray.arrayWithObject($('NSFilenamesPboardType')), null);
  return pb.setPropertyListForType(arr, $('NSFilenamesPboardType')) ? 'ok' : 'non';
}
"""


def _osascript(script, args=()):
    import subprocess
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", script, *args],
                       capture_output=True, text=True, timeout=10)
    return r.stdout.strip()
CF_HDROP = 15
GMEM = 0x0042  # GMEM_MOVEABLE | GMEM_ZEROINIT

if WINDOWS:
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32.OpenClipboard.argtypes = (w.HWND,)
    user32.OpenClipboard.restype = w.BOOL
    user32.CloseClipboard.restype = w.BOOL
    user32.EmptyClipboard.restype = w.BOOL
    user32.GetClipboardData.argtypes = (w.UINT,)
    user32.GetClipboardData.restype = w.HANDLE
    user32.SetClipboardData.argtypes = (w.UINT, w.HANDLE)
    user32.SetClipboardData.restype = w.HANDLE
    user32.IsClipboardFormatAvailable.argtypes = (w.UINT,)
    user32.RegisterClipboardFormatW.argtypes = (w.LPCWSTR,)
    user32.RegisterClipboardFormatW.restype = w.UINT
    kernel32.GlobalAlloc.argtypes = (w.UINT, ctypes.c_size_t)
    kernel32.GlobalAlloc.restype = w.HGLOBAL
    kernel32.GlobalLock.argtypes = (w.HGLOBAL,)
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = (w.HGLOBAL,)
    kernel32.GlobalFree.argtypes = (w.HGLOBAL,)
    shell32.DragQueryFileW.argtypes = (w.HANDLE, w.UINT, w.LPWSTR, w.UINT)
    shell32.DragQueryFileW.restype = w.UINT

    class DROPFILES(ctypes.Structure):
        _fields_ = [("pFiles", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("fNC", w.BOOL), ("fWide", w.BOOL)]


def _ouvrir(hwnd, essais=10):
    import time
    for _ in range(essais):  # le presse-papiers peut être brièvement occupé par une autre application
        if user32.OpenClipboard(hwnd):
            return True
        time.sleep(0.05)
    return False


def fichiers_copies(racine=None):
    """Chemins des fichiers copiés dans l'Explorateur (liste vide s'il n'y en a pas)."""
    if MAC:
        try:
            import unicodedata  # le Mac écrit « é » en deux caractères : on remet la forme habituelle
            chemins = [unicodedata.normalize("NFC", c) for c in _osascript(_MAC_LIRE).splitlines() if c.strip()]
            if chemins:
                return chemins
        except Exception:
            pass
    if not WINDOWS:
        try:
            texte = racine.clipboard_get() if racine is not None else ""
        except Exception:
            return []
        return [l.strip().strip('"') for l in texte.splitlines() if l.strip() and Path(l.strip().strip('"')).exists()]
    if not user32.IsClipboardFormatAvailable(CF_HDROP):
        # Chemins copiés en texte (« Copier en tant que chemin d'accès » de l'Explorateur)
        try:
            texte = racine.clipboard_get() if racine is not None else ""
        except Exception:
            return []
        return [l.strip().strip('"') for l in texte.splitlines() if l.strip() and Path(l.strip().strip('"')).exists()]
    if not _ouvrir(None):
        return []
    try:
        h = user32.GetClipboardData(CF_HDROP)
        if not h:
            return []
        n = shell32.DragQueryFileW(h, 0xFFFFFFFF, None, 0)
        chemins = []
        for i in range(n):
            longueur = shell32.DragQueryFileW(h, i, None, 0)
            tampon = ctypes.create_unicode_buffer(longueur + 1)
            shell32.DragQueryFileW(h, i, tampon, longueur + 1)
            chemins.append(tampon.value)
        return chemins
    finally:
        user32.CloseClipboard()


def _bloc_memoire(octets):
    h = kernel32.GlobalAlloc(GMEM, len(octets))
    if not h:
        raise OSError("mémoire insuffisante pour le presse-papiers")
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, octets, len(octets))
    kernel32.GlobalUnlock(h)
    return h


def copier_fichiers(chemins, racine=None):
    """Place des fichiers dans le presse-papiers, comme un Ctrl+C dans l'Explorateur."""
    chemins = [str(Path(c).resolve()) for c in chemins]
    if not chemins:
        return False
    if MAC:
        return _osascript(_MAC_ECRIRE, chemins).startswith("ok")
    if not WINDOWS:
        if racine is not None:
            racine.clipboard_clear()
            racine.clipboard_append("\n".join(chemins))
        return True
    entete = DROPFILES(ctypes.sizeof(DROPFILES), 0, 0, False, True)
    donnees = bytes(entete) + ("\0".join(chemins) + "\0\0").encode("utf-16-le")
    hwnd = racine.winfo_id() if racine is not None else None  # une fenêtre doit « posséder » le presse-papiers
    if not _ouvrir(hwnd):
        return False
    try:
        user32.EmptyClipboard()
        h = _bloc_memoire(donnees)
        if not user32.SetClipboardData(CF_HDROP, h):
            kernel32.GlobalFree(h)
            return False
        # « Copier » (et non « Couper ») quand on colle dans l'Explorateur
        effet = user32.RegisterClipboardFormatW("Preferred DropEffect")
        h2 = _bloc_memoire((1).to_bytes(4, "little"))
        if not user32.SetClipboardData(effet, h2):
            kernel32.GlobalFree(h2)
        return True
    finally:
        user32.CloseClipboard()
