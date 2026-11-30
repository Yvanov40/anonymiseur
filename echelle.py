"""Adaptation à la taille et à la résolution de l'écran (écrans 4K, zoom Windows à 125 %, 150 %…).

echelle.adapter(racine) mesure la résolution une fois ; px(n) convertit ensuite une taille prévue
pour un écran standard (96 ppp) en pixels réels."""
import sys

_facteur = 1.0


def activer_haute_resolution():
    """À appeler avant de créer la fenêtre : affichage net sur les écrans à zoom (Windows)."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def adapter(racine):
    global _facteur
    try:
        _facteur = max(1.0, racine.winfo_fpixels("1i") / 96.0)
    except Exception:
        _facteur = 1.0
    return _facteur


def px(n):
    return int(round(n * _facteur))
