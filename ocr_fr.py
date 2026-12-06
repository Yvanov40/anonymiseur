"""Relecture de l'OCR des scans en français.

Tesseract lit bien un scan propre ; sur un fax, une photo ou un scan en basse résolution il laisse des erreurs
typiques : virgule lue comme un point, lettre confondue (l/t, l/f, ]/l…), accent perdu, majuscule à la place d'une
minuscule de même forme (S/s), nombre lu comme des lettres. Elles sont corrigées ici, mot par mot, avec :
- le vocabulaire du modèle français déjà installé (700 000 formes, noms propres compris) ;
- l'image elle-même : position de la virgule, accent au-dessus de la lettre, hauteur de la première lettre,
  nombre relu seul en noir et blanc ;
- quelques règles du français écrit (pas de point avant une minuscule, ni avant un code postal…).
Un nom propre n'est jamais « corrigé » en mot courant (sauf caractère impossible dans un mot : Pau] -> Paul) :
l'anonymisation doit continuer à le reconnaître."""
import functools
import json
import re
from pathlib import Path

FIN = ",.;:!?…»)\"'’"
DEBUT = "«(\"'’"
NOMBRE = re.compile(r"[+-]?\d[\d\u00a0\u202f .,/-]*(€|%|e|er|ère|re|ème|eme|nd|nde|°)?|\d{1,2}[:h]\d{2}")
FRANCAIS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-'’"
               "àâçéèêëîïôûùüÿœæÀÂÇÉÈÊËÎÏÔÛÙÜŸŒÆ")
LETTRES = "abcdefghijklmnopqrstuvwxyzéèêàùçôîû"
# confusions de l'OCR : lettre lue -> {lettre probable: poids} (3 = très fréquent sur les scans)
CONFUSIONS = {"l": {"t": 3, "i": 3, "f": 2, "I": 2, "1": 2}, "t": {"l": 3, "f": 2, "i": 1}, "f": {"t": 3, "l": 2},
              "i": {"l": 3, "j": 1, "t": 1}, "j": {"i": 2}, "1": {"l": 2, "I": 2}, "I": {"l": 3, "1": 2},
              "c": {"e": 3, "o": 2}, "e": {"c": 2, "é": 2, "o": 1}, "o": {"a": 2, "e": 2, "c": 2}, "a": {"o": 2},
              "n": {"u": 2, "h": 2, "r": 2}, "k": {"l": 2, "h": 1}, "u": {"n": 2}, "h": {"b": 2, "n": 2}, "b": {"h": 2}, "r": {"t": 1},
              "v": {"y": 2}, "y": {"v": 2}, "0": {"O": 2}, "O": {"0": 2, "D": 1}, "D": {"O": 1}, "5": {"S": 2},
              "S": {"5": 2}, "8": {"B": 2}, "B": {"8": 2}, "é": {"e": 2, "è": 1}, "è": {"e": 2, "é": 2},
              "à": {"a": 2}, "ê": {"e": 2, "é": 1}, "î": {"i": 2}, "ï": {"i": 2}, "ô": {"o": 2}, "ç": {"c": 2},
              "q": {"g": 2}, "g": {"q": 2}, "ü": {"û": 3, "u": 2}, "ë": {"é": 2, "è": 2, "e": 2},
              "ä": {"à": 2, "a": 2}, "ö": {"ô": 2, "o": 2}, "â": {"à": 2, "a": 1}, "û": {"ù": 2, "u": 1}}
MULTIPLES = [("rn", "m"), ("m", "rn"), ("cl", "d"), ("d", "cl"), ("vv", "w"), ("li", "h"), ("ni", "m")]
CHIFFRES_LUS = {"O": "0", "o": "0", "D": "0", "Q": "0", "l": "1", "I": "1", "i": "1", "|": "1", "]": "1",
                "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "g": "9", "q": "9", "G": "6", "b": "6"}
ELISIONS = {"l", "d", "j", "m", "n", "s", "t", "c", "qu", "jusqu", "lorsqu", "puisqu", "quoiqu"}
TITRES = {"madame", "monsieur", "mademoiselle", "messieurs", "mesdames", "maître", "docteur", "cher", "chère",
          "chers", "chères"}
ABREVIATIONS = {"env", "etc", "cf", "art", "réf", "ref", "tél", "tel", "fax", "min", "max", "app", "apt", "bât",
                "bat", "esc", "av", "bd", "pl", "imp", "rte", "cie", "ste", "sté", "vol", "chap", "fig", "éd",
                "coll", "op", "cit", "ibid", "ex", "nb", "mme", "mlle", "mr", "dr", "pr", "st", "anc", "nouv",
                "suiv", "préc", "janv", "févr", "fév", "avr", "juil", "sept", "oct", "nov", "déc", "lun", "mer",
                "jeu", "ven", "sam", "dim", "hab", "dép", "dpt", "pce", "qté", "réc", "ttc", "ht", "tva", "cpt"}
DEBUTS_PHRASE = {"Le", "La", "Les", "L'", "L’", "Nous", "Je", "J'", "J’", "Il", "Elle", "Ils", "Elles", "Vous",
                 "On", "Ce", "Cet", "Cette", "Ces", "Un", "Une", "Des", "Mon", "Ma", "Mes", "Notre", "Nos",
                 "Votre", "Vos", "Veuillez", "Pour", "Par", "En", "Dans", "Si", "Toutefois", "Cependant",
                 "Ainsi", "Enfin", "Du", "Au", "Aux", "Cordialement", "Merci", "Nous", "Sans", "Avec"}
# « Il » / « Ils » en début de phrase, mal lus (ll, li, 11, H…)
IL_LUS = {"ll", "li", "lI", "Ii", "I1", "1l", "l1", "11", "H", "1", "IL", "|l", "l|", "I|", "il"}
ILS_LUS = {"lls", "I1s", "1ls", "lIs", "11s", "Ils", "ils"}
COURTS = set("""a à y ô ai as au ça ce ci de du dû en es et eu il je la là le lu ma me mi ne ni né nu on or os ou
où pu qu sa se si su ta te tu un va vu an ans bas bel bis bon but cas ces cet cou cri des dès dit dos dur eau
eaux elle eux fin fit foi fut gré ici ils jeu jus les leur loi lot lui mai mal mer mes moi mon mot mur nez nom
nos nul oui par pas peu pré pur que qui rue sec ses sol son sud sur sûr tel tes thé toi ton tôt tri une vie vin
vis vol vos vue été âge âme ont bon art car nés été dit dès lit vie vît eût fût aux""".split())
ARTICLES = {"Le", "La", "Les", "Un", "Une", "Des", "Du", "De", "Au", "Aux", "Et", "En", "Par", "Pour", "Sur",
            "Dans", "Avec"}
# mots courants avec et sans accent : l'accent n'est gardé que s'il est sur l'image
ACCENT_DOUTEUX = {"où": "ou", "à": "a", "là": "la", "dès": "des", "sûr": "sur", "dû": "du"}
UNITES = {"euros", "euro", "€", "eur", "%", "bis", "ter", "rue", "avenue", "boulevard", "bd", "av", "place",
          "chemin", "allée", "impasse", "route", "quai", "km", "ans", "mois", "jours", "francs", "m²", "m2", "ha",
          "kg", "heures", "h", "mètres", "places", "lots", "pièces"}
APRES_NUMERO = {"n°", "N°", "no", "No", "numéro", "°"}
MOIS = {"janvier", "février", "fevrier", "mars", "avril", "mai", "juin", "juillet", "août", "aout", "septembre",
        "octobre", "novembre", "décembre", "decembre", "trimestre", "semestre", "étage", "alinéa", "jour", "janv.",
        "févr.", "sept.", "oct.", "nov.", "déc."}
# « 1er » mal lu : corrigé quand le mot suivant le confirme (1er mars, 1er étage…)
PREMIER_MAL_LU = {"ter", "Ier", "Ter", "1e1", "1el", "ler", "Ler", "lcr", "1cr", "ier", "er", "Îer", "îer", "ïer",
                  "Ïer", "|er", "]er", "1e", "lre"}
CORRECTIONS = {"ler": "1er", "lère": "1ère", "lre": "1re"}
# deux mots justes, mais l'un est presque toujours celui voulu après une préposition (« de voire courrier »)
APRES_PREPOSITION = {"voire": "votre", "noire": "notre"}
PREPOSITIONS = {"de", "à", "a", "pour", "par", "sur", "dans", "avec", "en", "vers", "selon", "chez", "sans", "sous",
                "entre", "et", "ou", "envers", "malgré", "concernant"}


# ------------------------------------------------------------------ vocabulaire

@functools.lru_cache(maxsize=1)
def vocabulaire():
    """Toutes les formes connues du modèle français (fichier strings.json du modèle spaCy livré avec l'outil)."""
    dossiers = []
    try:
        import importlib.util
        spec = importlib.util.find_spec("fr_core_news_md")
        if spec and spec.origin:
            dossiers.append(Path(spec.origin).parent)
    except Exception:  # noqa: BLE001
        pass
    try:
        import anonymiser as A
        dossiers.append(A.dossier_ressources() / "fr_core_news_md")
    except Exception:  # noqa: BLE001
        pass
    for dossier in dossiers:
        for f in sorted(dossier.glob("fr_core_news_md-*/vocab/strings.json")) + [dossier / "vocab" / "strings.json"]:
            try:
                return frozenset(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    return frozenset()


@functools.lru_cache(maxsize=1)
def frequents():
    """Mots français courants (liste du modèle français de Tesseract, livrée avec l'outil) : départage deux
    corrections possibles (Anticle -> Article plutôt que Antide)."""
    import gzip
    dossiers = [Path(__file__).resolve().parent]
    try:
        import anonymiser as A
        dossiers.append(A.dossier_ressources())
    except Exception:  # noqa: BLE001
        pass
    for d in dossiers:
        try:
            with gzip.open(d / "mots_frequents.txt.gz", "rt", encoding="utf-8") as f:
                return frozenset(l.strip() for l in f if l.strip() and not l.startswith("#"))
        except OSError:
            continue
    return frozenset()


def decouper(mot):
    """« (Bordeaux), » -> ("(", "Bordeaux", "),")"""
    i, j = 0, len(mot)
    while i < j and mot[i] in DEBUT:
        i += 1
    while j > i and mot[j - 1] in FIN:
        j -= 1
    return mot[:i], mot[i:j], mot[j:]


def connu(c, strict=False):
    """Mot (sans ponctuation autour) présent dans le vocabulaire, nombre, ou mot composé de mots connus."""
    if not c:
        return True
    v = vocabulaire()
    if not v:
        return True  # sans vocabulaire, on ne corrige rien
    if NOMBRE.fullmatch(c):
        return True
    if len(c) <= 3 and c.isalpha() and c.islower():  # mot court : seulement les vrais mots français
        return c in COURTS
    if len(c) <= 3 and any(ch in "äöü" for ch in c):
        return False
    if c in v or c.lower() in v or (not strict and c.capitalize() in v):
        return True
    m = re.fullmatch(r"([A-Za-zÀ-ÿ]+)['’](.+)", c)
    if m and m.group(1).lower() in ELISIONS:
        return connu(m.group(2), strict)
    if "-" in c.strip("-") and not strict:
        return all(connu(p, strict) for p in c.split("-") if p)
    return False


def etrange(c):
    return any(ch not in FRANCAIS for ch in c)


# ------------------------------------------------------------------ lettres confondues

# caractère impossible dans un mot -> lettres dont il a la forme
PROCHES = {"]": "lIijt", "[": "lItc", "|": "lIi", "!": "lI", "}": "l", "{": "l", "¡": "i", "£": "Ef", "¢": "ce",
           "©": "ce", "®": "R", "ä": "dàa", "ö": "dô", "ü": "uù", "ñ": "n", "å": "a", "ø": "o", "ß": "B",
           "€": "e", "§": "S", "¥": "Y", "°": "o", "¤": "o", "µ": "u", "‘": "", "’": "", "`": ""}


def _remplacements(c):
    """(candidat, poids) : une confusion de l'OCR corrigée ; poids plus fort pour les confusions fréquentes."""
    for i, ch in enumerate(c):
        if ch not in FRANCAIS:
            proches = PROCHES.get(ch, "")
            for k, a in enumerate(proches):
                yield c[:i] + (a.upper() if i == 0 and c[1:2].isupper() else a) + c[i + 1:], 4 if k == 0 else 3 if k < 3 else 2
            for a in LETTRES:
                if a not in proches:
                    yield c[:i] + (a.upper() if i == 0 and c[1:2].isupper() else a) + c[i + 1:], 1
            yield c[:i] + c[i + 1:], 2 if not proches else 1
        else:
            for a, poids in CONFUSIONS.get(ch, {}).items():
                yield c[:i] + a + c[i + 1:], poids
    for a, b in MULTIPLES:
        k = c.find(a)
        while k >= 0:
            yield c[:k] + b + c[k + len(a):], 2
            k = c.find(a, k + 1)


def reparer(c, debut=False):
    """Mot inconnu -> le mot connu à une confusion de l'OCR près (la confusion la plus fréquente l'emporte ; à
    égalité, rien n'est changé). Un nom propre (majuscule) n'est modifié que s'il contient un caractère impossible
    dans un mot (Pau] -> Paul, Maäame -> Madame)."""
    if connu(c):
        return None
    if len(c) < 3:  # mot de deux lettres : seulement vers un vrai mot court (ke -> le, dü -> dû)
        if not (c.isalpha() and (c.islower() or any(ch in "äöü" for ch in c))):
            return None
        bons = {x: p for x, p in _remplacements(c) if x in COURTS}
        if bons:
            meilleur = max(bons.values())
            premiers = [x for x, p in bons.items() if p == meilleur]
            return premiers[0] if len(premiers) == 1 else None
        return None
    chiffres = sum(ch.isdigit() for ch in c)
    if chiffres and chiffres >= len(c) / 2:  # nombre mal lu : 2O24 -> 2024, 447:209 -> 4471209
        n = re.sub(r"(?<=\d{3})[:;](?=\d{3})", "1", c)
        n = "".join(CHIFFRES_LUS.get(ch, ch) for ch in n)
        return n if NOMBRE.fullmatch(n) else None
    nom = c[:1].isupper()
    poids_mini = 0
    if nom and not etrange(c) and not any(ch.isdigit() for ch in c):
        if len(c) < 5 or c.isupper():
            return None
        # Éciuses -> Écluses ; un nom propre bien lu n'est presque jamais à une telle confusion. En début de
        # phrase, la majuscule ne signale pas un nom : confusion ordinaire acceptée (Anticle -> Article)
        poids_mini = 2 if debut else 3
    for niveau in (1, 2):
        if niveau == 1:
            candidats = {}
            for x, poids in _remplacements(c):
                candidats[x] = max(poids, candidats.get(x, 0))
        elif len(c) >= 7 and not nom and not poids_mini:
            candidats = {}
            for x, p1 in _remplacements(c):
                for y, p2 in _remplacements(x):
                    candidats[y] = max(min(p1, p2), candidats.get(y, 0))
        else:
            break
        bons = {x: p for x, p in candidats.items()
                if x != c and len(x) >= 2 and not etrange(x) and p >= poids_mini and connu(x, strict=True)
                and (not nom or x[:1].isupper())}
        if bons:
            meilleur = max(bons.values())
            premiers = [x for x, p in bons.items() if p == meilleur]
            if len(premiers) > 1:  # à égalité : le seul mot courant l'emporte
                premiers = [x for x in premiers if x in frequents() or x.lower() in frequents()]
            return premiers[0] if len(premiers) == 1 else None
    return None


# ------------------------------------------------------------------ image

def _tableau(image):
    import numpy as np
    return np.asarray(image.convert("L"), dtype=np.int16)


def amas(t, boite, seuil=None):
    """Colonnes d'encre d'un mot regroupées : [(x0, x1, haut, bas)] en coordonnées de la page (lettres séparées
    par au moins une colonne blanche ; un accent fait partie de sa lettre)."""
    import numpy as np
    x0, y0, x1, y1 = (int(round(v)) for v in boite)
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(t.shape[1], x1), min(t.shape[0], y1)
    if x1 - x0 < 2 or y1 - y0 < 4:
        return []
    c = t[y0:y1, x0:x1]
    if seuil is None:
        fond, encre = np.percentile(c, 95), np.percentile(c, 2)
        if fond - encre < 50:
            return []
        seuil = (fond + encre) / 2
    bloc = c < seuil
    colonnes = bloc.any(axis=0)
    res, x = [], 0
    while x < len(colonnes):
        if colonnes[x]:
            d = x
            while x < len(colonnes) and colonnes[x]:
                x += 1
            lignes = np.where(bloc[:, d:x].any(axis=1))[0]
            res.append((x0 + d, x0 + x, y0 + lignes[0], y0 + lignes[-1] + 1))
        else:
            x += 1
    return res


X_LETTRES = set("acemnorsuvwxz")
SANS_JAMBAGE = set("abcdefhiklmnorstuvwxzàâçéèêëîïôûùüœæABCDEFGHIJKLMNOPRSTUVWXYZ0123456789ÀÂÇÉÈÊÎÔÛ")
SANS_HAMPE = set("acemnorsuvwxzgpqy")


def _encre(t, m):
    """Haut et bas de l'encre des lettres d'un mot (ponctuation finale exclue) : (x0, x1, haut, bas) ou None."""
    a, c, b = decouper(m["texte"])
    am = m.get("amas")
    if am is None:
        am = m["amas"] = amas(t, (m["x0"], m["y0"] - 1, m["x1"], m["y1"] + 1))
    if b and len(am) > len(b):  # ponctuation et parenthèse fermante (qui descendent) écartées
        am = am[:-len(b)]
    if a and len(am) > len(a):
        am = am[len(a):]
    if not am:
        return None
    return am[0][0], am[-1][1], min(x[2] for x in am), max(x[3] for x in am)


def modele_ligne(t, mots):
    """Ligne d'écriture (haut des minuscules et ligne de base, droites en x pour suivre l'inclinaison) estimée sur
    les mots de la ligne : (xl(x), base(x), hauteur x) ou None. Haut : mots sans hampe ni majuscule ni accent ;
    bas : mots sans jambage (lettres collées ou non)."""
    import numpy as np
    hauts, bas, hampes = [], [], []
    for m in mots:
        _a, c, _b = decouper(m["texte"])
        if not c or not any(ch.isalnum() for ch in c):
            continue
        e = _encre(t, m)
        if e is None:
            continue
        xc = (e[0] + e[1]) / 2
        if all(ch in SANS_JAMBAGE for ch in c):
            bas.append((xc, e[3]))
        if all(ch in SANS_HAMPE for ch in c):
            hauts.append((xc, e[2]))
        elif all(ch in SANS_JAMBAGE for ch in c):
            hampes.append((xc, e[2]))
    if not bas or not (hauts or hampes):
        return None
    pb = np.array(bas, dtype=float)
    if len(pb) >= 3 and np.ptp(pb[:, 0]) >= 200:  # pente médiane (Theil-Sen) : un mot mal mesuré ne pèse pas
        pentes = [(pb[j, 1] - pb[i, 1]) / (pb[j, 0] - pb[i, 0]) for i in range(len(pb)) for j in range(i + 1, len(pb))
                  if abs(pb[j, 0] - pb[i, 0]) > 50]
        pente = float(np.median(pentes)) if pentes else 0.0
        origine = float(np.median(pb[:, 1] - pente * pb[:, 0]))
    else:
        pente, origine = 0.0, float(np.median(pb[:, 1]))

    def fb(x):
        return pente * x + origine
    if hauts:
        hx = float(np.median([fb(x) - y for x, y in hauts]))
    else:  # aucun mot sans hampe : hauteur des minuscules d'après celle des hampes (environ 0,7)
        hx = 0.7 * float(np.median([fb(x) - y for x, y in hampes]))
    if hx < 4:
        return None

    def fh(x):
        return fb(x) - hx
    return fh, fb, hx


def avec_accent(lettre_amas, ligne, t=None):
    """Encre au-dessus du haut des minuscules : nettement (majuscule, hampe, accent), ou un peu mais détachée de
    la lettre par une ligne blanche (accent d'une petite écriture)."""
    import numpy as np
    fh, _fb, hx = ligne
    a = lettre_amas
    xl = fh((a[0] + a[1]) / 2)
    if a[2] < xl - 0.33 * hx:
        return True
    if t is None or a[2] >= xl - 0.15 * hx:
        return False
    zone = t[int(a[2]):int(xl + 0.3 * hx), int(a[0]):int(a[1])]
    if zone.size == 0:
        return False
    corps = t[int(xl):int(a[3]), int(a[0]):int(a[1])]
    seuil = (np.percentile(corps, 95) + np.percentile(corps, 2)) / 2 if corps.size else 128
    lignes = (zone < seuil).any(axis=1)
    blanches = np.where(~lignes)[0]
    return bool(len(blanches) and lignes[:blanches[0]].any() and lignes[blanches[0]:].any())


def hauteur_relative(lettre_amas, ligne):
    """Dépassement du haut d'une lettre au-dessus du haut des minuscules, en hauteur x (0 : minuscule)."""
    fh, _fb, hx = ligne
    a = lettre_amas
    return (fh((a[0] + a[1]) / 2) - a[2]) / hx


def sans_encre_dessus(t, lettre_amas, ligne):
    """Aucune encre au-dessus du haut des minuscules, sur toute la largeur de la lettre : pas d'accent."""
    import numpy as np
    fh, fb, hx = ligne
    a = lettre_amas
    xl = fh((a[0] + a[1]) / 2)
    if a[2] < xl - 0.12 * hx:
        return False
    corps = t[int(xl):int(fb((a[0] + a[1]) / 2)), int(a[0]):int(a[1])]
    dessus = t[int(max(0, xl - 0.7 * hx)):int(xl - 0.12 * hx), int(a[0]):int(a[1])]
    if corps.size == 0 or dessus.size == 0:
        return False
    fond, encre = np.percentile(corps, 95), np.percentile(corps, 2)
    return bool((dessus > fond - 0.25 * (fond - encre)).all())


def forme_accent(t, a, ligne):
    """« aigu », « grave » ou « circonflexe » d'après l'encre au-dessus de la lettre (pente du trait)."""
    import numpy as np
    fh, _fb, hx = ligne
    haut = int(fh((a[0] + a[1]) / 2) - 0.12 * hx)
    zone = t[a[2]:max(a[2] + 1, haut), a[0]:a[1]]
    if zone.size == 0:
        return None
    fond, encre = np.percentile(t[a[2]:a[3], a[0]:a[1]], 95), np.percentile(t[a[2]:a[3], a[0]:a[1]], 2)
    ys, xs = np.where(zone < (fond + encre) / 2)
    if len(xs) < 3:
        return None
    if np.ptp(xs) > 0.75 * (a[1] - a[0]) and len(set(xs)) > 2:
        milieu = xs.mean()
        gauche, droite = ys[xs < milieu], ys[xs >= milieu]
        if len(gauche) and len(droite) and abs(gauche.mean() - droite.mean()) < 0.25 * max(1, np.ptp(ys)):
            centre = ys[abs(xs - milieu) < max(1, np.ptp(xs) / 6)]
            if len(centre) and centre.mean() < min(gauche.mean(), droite.mean()):
                return "circonflexe"
    cov = np.cov(xs, ys)[0, 1] if len(set(xs)) > 1 else 0
    return "aigu" if cov < 0 else "grave"


ACCENTS = {"e": {"aigu": "é", "grave": "è", "circonflexe": "ê"}, "a": {"grave": "à", "circonflexe": "â", "aigu": "à"},
           "u": {"grave": "ù", "circonflexe": "û", "aigu": "ù"}, "o": {"circonflexe": "ô"},
           "i": {}, "c": {}}


def otsu(image):
    import numpy as np
    a = np.asarray(image)
    h = np.bincount(a.ravel(), minlength=256).astype(float)
    p = h / max(1, h.sum())
    w, mu = np.cumsum(p), np.cumsum(p * np.arange(256))
    s = (mu[-1] * w - mu) ** 2 / (w * (1 - w) + 1e-9)
    seuil = int(np.argmax(s))
    return image.point(lambda v: 255 if v > seuil else 0)


def relire_nombre(source, boite, k):
    """Nombre (ou mot court) relu seul : découpé entre ses voisins dans l'image d'origine, agrandi, passé en noir
    et blanc."""
    from PIL import Image, ImageOps
    import anonymiser as A
    x0, y0, x1, y1 = (v * k for v in boite)
    h = y1 - y0
    cadre = (int(max(0, x0)), int(max(0, y0 - h / 4)), int(min(source.width, x1)), int(min(source.height, y1 + h / 4)))
    if cadre[2] - cadre[0] < 3 or cadre[3] - cadre[1] < 3:
        return None, 0
    c = source.crop(cadre).convert("L")
    f = max(2, min(5, round(90 / max(1, c.height))))
    c = ImageOps.expand(otsu(c.resize((c.width * f, c.height * f), Image.BICUBIC)), 20, fill=255)
    pt, langue = A.tesseract()
    d = pt.image_to_data(c, lang=langue, config="--psm 7", output_type=pt.Output.DICT)
    mots = [(d["text"][i], float(d["conf"][i])) for i in range(len(d["text"])) if d["text"][i].strip()]
    if len(mots) != 1:
        return None, 0
    return mots[0]


def relire_mot(image, m):
    """Mot relu seul (avec un peu de marge à droite pour sa ponctuation) : (texte, confiance)."""
    from PIL import ImageOps
    import anonymiser as A
    h = m["y1"] - m["y0"]
    cadre = (int(max(0, m["x0"] - 0.3 * h)), int(max(0, m["y0"] - 0.3 * h)),
             int(min(image.width, m["x1"] + 0.6 * h)), int(min(image.height, m["y1"] + 0.3 * h)))
    c = ImageOps.expand(image.crop(cadre).convert("L"), 10, fill=255)
    pt, langue = A.tesseract()
    d = pt.image_to_data(c, lang=langue, config="--psm 7", output_type=pt.Output.DICT)
    meilleur, recouvre = (None, 0), 0
    for i in range(len(d["text"])):  # le morceau lu qui recouvre le plus le mot (bruit des marges écarté)
        if d["text"][i].strip():
            x0 = cadre[0] + d["left"][i] - 10
            r = min(m["x1"], x0 + d["width"][i]) - max(m["x0"], x0)
            if r > recouvre:
                meilleur, recouvre = (d["text"][i], float(d["conf"][i])), r
    return meilleur


# ------------------------------------------------------------------ correction d'une page

def corriger(mots, image=None, source=None):
    """mots : [{"x0", "y0", "x1", "y1", "texte", "conf", "ligne"}] dans l'ordre de lecture (coordonnées de
    `image`) ; `source` : image d'origine du scan (avant agrandissement), pour relire un nombre douteux.
    Les textes sont corrigés sur place ; renvoie la liste des corrections [(avant, après)]."""
    if not mots:
        return []
    faites = []
    t = _tableau(image) if image is not None else None
    lignes = {}
    for rang, m in enumerate(mots):
        m["_rang"] = rang
        lignes.setdefault(m["ligne"], []).append(m)
    for ms in lignes.values():
        ms.sort(key=lambda m: m["x0"])
        for i, m in enumerate(ms):
            m["_prec"] = ms[i - 1] if i else None
            m["_suiv"] = ms[i + 1] if i + 1 < len(ms) else None

    def changer(m, nouveau, pourquoi):
        if nouveau != m["texte"]:
            faites.append((m["texte"], nouveau, pourquoi))
            m["texte"] = nouveau
            m.pop("amas", None)

    # 1. nombres douteux relus seuls (850 lu « SSD », 8 lu « £ »)
    if source is not None and image is not None:
        k = source.width / image.width
        for m in mots:
            a, c, b = decouper(m["texte"])
            suiv = m["_suiv"]["texte"].lower().strip(FIN) if m["_suiv"] else ""
            prec = m["_prec"]["texte"] if m["_prec"] else ""
            chiffre = any(ch.isdigit() for ch in c)
            symbole = c in {"£", "$", "&", "§", "¢", "¥", "S", "B", "g"} and (suiv in UNITES or prec in APRES_NUMERO)
            lettres = (not chiffre and 1 <= len(c) <= 6 and all(ch in CHIFFRES_LUS for ch in c)
                       and (suiv in UNITES or prec in APRES_NUMERO)
                       and (not connu(c, strict=True) or m["conf"] < 70))
            isole = (m["texte"] in {":", ";", "|", "!", "l", "I", "i", "]"} and m["_suiv"] is not None
                     and m["_suiv"]["texte"][:1].isdigit() and prec[-1:].isalpha())
            if not ((chiffre and m["conf"] < 75 and NOMBRE.fullmatch(c)) or symbole or lettres or isole
                    or (chiffre and not connu(c))):
                continue
            g = m["_prec"]["x1"] + 2 if m["_prec"] else m["x0"] - (m["y1"] - m["y0"])
            d = m["_suiv"]["x0"] - 2 if m["_suiv"] else m["x1"] + (m["y1"] - m["y0"]) * 0.3
            try:
                lu, conf = relire_nombre(source, (max(g, m["x0"] - (m["y1"] - m["y0"])), m["y0"],
                                                  min(d, m["x1"] + (m["y1"] - m["y0"])), m["y1"]), k)
            except Exception:  # noqa: BLE001
                continue
            if not lu:
                continue
            la, lc, lb = decouper(lu)
            if isole and not c:  # « : » isolé : l'ancien texte n'a pas de chiffres
                c, b = m["texte"], ""
                if conf < 60:
                    continue
            if not lc or not NOMBRE.fullmatch(lc) or lc == c:
                continue
            # autant de caractères séparés sur l'image que dans la relecture (850 et non 8950)
            n_amas = len(amas(t, (m["x0"], m["y0"] - 1, m["x1"], m["y1"] + 1))) if t is not None else 0
            if ((conf >= 45 and (not chiffre or conf > m["conf"])) or (conf >= 30 and conf > m["conf"] + 15)
                    or (conf >= 40 and n_amas == len(lc.replace(" ", "")) != len(c.replace(" ", "")))):
                changer(m, a + lc + (b or lb), "nombre relu")

    # 1b. mot court douteux (pas un mot français) relu seul en noir et blanc
    if source is not None and image is not None:
        k = source.width / image.width
        for m in mots:
            a, c, b = decouper(m["texte"])
            if not (1 < len(c) <= 3 and c.isalpha() and c.islower() and not connu(c) and m["conf"] < 70):
                continue
            try:
                lu, conf = relire_nombre(source, (m["x0"] - 1, m["y0"], m["x1"] + 1, m["y1"]), k)
            except Exception:  # noqa: BLE001
                continue
            lc = decouper(lu or "")[1].lower()
            if lc and lc != c and len(lc) == len(c) and lc in COURTS and conf >= 80:
                changer(m, a + lc + b, "mot relu")

    # 2. lettres confondues (mot inconnu -> seul mot connu à une confusion près)
    for m in mots:
        a, c, b = decouper(m["texte"])
        suiv = decouper(m["_suiv"]["texte"])[1] if m["_suiv"] else ""
        if b[:1] in ("!", "?") and c and suiv[:1].islower():
            if c.isalpha():  # détai! -> détail (le « ! » était un l)
                r = reparer(c + "|")
                if r and len(r) == len(c) + 1:
                    changer(m, a + r + b[1:], "lettres")
                    continue
            elif NOMBRE.fullmatch(c):  # 7? septembre -> 7 septembre
                changer(m, a + c + b[1:], "ponctuation")
                continue
        avant = m["_prec"]["texte"] if m["_prec"] else (mots[m["_rang"] - 1]["texte"] if m["_rang"] else "")
        debut = not avant or avant.rstrip("»)\"'’").endswith((".", "!", "?", ":", ";"))
        if debut and (c in IL_LUS or c in ILS_LUS or c in ("il", "ils")):
            continue
        r = reparer(c, debut=debut)
        if r:
            changer(m, a + r + b, "lettres")
        elif (m["texte"].endswith("}") and "(" in " ".join(x["texte"] for x in lignes[m["ligne"]])
              and len(m["texte"]) > 1):
            changer(m, m["texte"][:-1] + ")", "parenthèse")

    # 3. « 1er », « Il » en début de phrase, confusions fixes
    for r, m in enumerate(mots):
        a, c, b = decouper(m["texte"])
        avant = mots[r - 1]["texte"] if r else ""
        debut = not avant or avant.rstrip("»)\"'’").endswith((".", "!", "?"))
        apres = decouper(m["_suiv"]["texte"])[1] if m["_suiv"] else ""
        if (debut and not a and not b and (c in IL_LUS or c in ILS_LUS) and c not in ("Il", "Ils")
                and apres[:1].islower() and apres.isalpha() and apres.lower() not in UNITES
                and apres.lower() not in MOIS):
            changer(m, "Ils" if c in ILS_LUS else "Il", "Il")
            continue
        if c == "*" and not a and m["_prec"] and NOMBRE.fullmatch(decouper(m["_prec"]["texte"])[1] or "x"):
            changer(m, "%" + b, "pour cent")
        elif c in CORRECTIONS:
            changer(m, a + CORRECTIONS[c] + b, "1er")
        elif c in PREMIER_MAL_LU and m["_suiv"] and decouper(m["_suiv"]["texte"])[1].lower() in MOIS:
            changer(m, a + "1er" + b, "1er")
        elif (c in APRES_PREPOSITION and m["_prec"] and decouper(m["_prec"]["texte"])[1].lower() in PREPOSITIONS
              and m["_suiv"] and decouper(m["_suiv"]["texte"])[1][:1].islower()):
            changer(m, a + APRES_PREPOSITION[c] + b, "contexte")

    # 4. image : majuscule de même forme qu'une minuscule (Sera -> sera), accents
    if t is not None and vocabulaire():
        for ms in lignes.values():
            try:
                ligne = modele_ligne(t, ms)
            except Exception:  # noqa: BLE001
                ligne = None
            if ligne is None:
                continue
            for i, m in enumerate(ms):
                a, c, b = decouper(m["texte"])
                if not c or not c.isalpha():
                    continue
                am = m.get("amas")
                if am is None:
                    am = m["amas"] = amas(t, (m["x0"], m["y0"] - 1, m["x1"], m["y1"] + 1))
                if c in ACCENT_DOUTEUX and am and len(am) < len(c):  # lettres collées : place estimée
                    e = _encre(t, m)
                    j = next(k for k, ch in enumerate(c) if ch in "àâéèêùûô")
                    if e and c[:j + 1].islower():
                        w = (e[1] - e[0]) / len(c)
                        x0, x1 = e[0] + j * w + 0.15 * w, e[0] + (j + 1) * w - 0.15 * w
                        if sans_encre_dessus(t, (int(x0), int(x1), e[2], e[3]), ligne):
                            changer(m, a + ACCENT_DOUTEUX[c] + b, "accent")
                    continue
                if len(am) not in (len(c), len(c) + (1 if b[:1] in (",", ".", ";", ":") and b else 0)):
                    continue
                lettres = list(zip(c, am))
                # majuscule douteuse au milieu d'une phrase
                prec = m["_prec"]
                suiv = m["_suiv"]
                if (c in ARTICLES and prec is not None and decouper(prec["texte"])[1][-1:].islower()
                        and not decouper(prec["texte"])[2] and suiv is not None
                        and (decouper(suiv["texte"])[1][:1].islower() or decouper(suiv["texte"])[1][:1].isdigit())):
                    changer(m, a + c.lower() + b, "minuscule")
                    continue
                if (len(c) > 1 and c[0] in "COSUVWXZ" and c[1:].islower() and prec is not None
                        and not prec["texte"].rstrip("»)\"'’").endswith((".", "!", "?", ":"))
                        and c.lower() in vocabulaire() and hauteur_relative(am[0], ligne) < 0.12):
                    changer(m, a + c[0].lower() + c[1:] + b, "minuscule")
                    continue
                if not (c.islower() or (c[0].isupper() and c[1:].islower() and len(c) > 2)):
                    continue
                if c in ACCENT_DOUTEUX:
                    j = next(k for k, ch in enumerate(c) if ch in "àâéèêùûô")
                    if sans_encre_dessus(t, lettres[j][1], ligne):
                        changer(m, a + ACCENT_DOUTEUX[c] + b, "accent")
                    continue
                # accent sur l'image (au-dessus d'une voyelle lue sans accent) -> mot accentué connu
                nouveau = list(c)
                for j, (ch, am_j) in enumerate(lettres):
                    if j == 0 and c[0].isupper():
                        continue
                    if ch not in "eauo" or not avec_accent(am_j, ligne, t):
                        continue
                    connus = [v for v in ACCENTS[ch].values() if connu(c[:j] + v + c[j + 1:], strict=True)]
                    connus = list(dict.fromkeys(connus))
                    if len(connus) > 1:
                        forme = forme_accent(t, am_j, ligne)
                        connus = [v for v in connus if v == ACCENTS[ch].get(forme)]
                    if len(connus) == 1:
                        nouveau[j] = connus[0]
                n = "".join(nouveau)
                if n != c and connu(n, strict=True):
                    changer(m, a + n + b, "accent")

    # 5a. virgule lue à la place d'un point : sur l'image, un point est posé sur la ligne de base, une virgule
    #     descend dessous
    if t is not None and vocabulaire():
        k_source = source.width / image.width if source is not None else 1.0
        rangs = sorted(mots, key=lambda m: m["_rang"])
        for ms in lignes.values():
            ligne = None
            for m in ms:
                a, c, b = decouper(m["texte"])
                if b != "," or not c or c.lower() in TITRES:
                    continue
                am = amas(t, (m["x0"], m["y0"] - 1, m["x1"], m["y1"] + max(2, (m["y1"] - m["y0"]) * 0.3)))
                if len(am) < 2:
                    continue
                if ligne is None:
                    ligne = modele_ligne(t, ms) or False
                if not ligne:
                    break
                fh, fb, hx = ligne
                p = am[-1]
                if p[1] - p[0] > 0.5 * hx or p[0] - am[-2][1] < 1:
                    continue
                d = (p[3] - fb((p[0] + p[1]) / 2)) / hx
                hauteur = (p[3] - p[2]) / hx
                r = m["_rang"]
                suivant = rangs[r + 1]["texte"] if r + 1 < len(rangs) else ""
                fin_de_ligne = m is ms[-1]
                # virgule lue, point sur l'image : seulement en fin de ligne suivie d'une majuscule ou devant un
                # mot qui commence une phrase (une virgule devant un nom propre est normale)
                if (b == "," and d <= 0.08 and hauteur <= 0.5 and hx * k_source >= 6
                        and ((fin_de_ligne and suivant[:1].isupper()) or suivant in DEBUTS_PHRASE)):
                    changer(m, a + c + ".", "point (image)")

    # 5b. deux-points ou point-virgule isolé : le point du bas d'un « ; » est une virgule, qui descend sous la ligne
    #     de base (mesuré sur 30 scans : « : » jamais plus de 0,05 hauteur x, « ; » au moins 0,10)
    if t is not None:
        for ms in lignes.values():
            ligne = None
            for m in ms:
                if m["texte"] not in (":", ";"):
                    continue
                if ligne is None:
                    ligne = modele_ligne(t, ms) or False
                if not ligne:
                    break
                fh, fb, hx = ligne
                am = amas(t, (m["x0"] - 2, m["y0"] - 2, m["x1"] + 2, m["y1"] + max(3, (m["y1"] - m["y0"]) * 0.6)))
                if len(am) != 1 or am[0][1] - am[0][0] > 0.6 * hx:
                    continue
                d = (am[0][3] - fb((am[0][0] + am[0][1]) / 2)) / hx
                if m["texte"] == ":" and d >= 0.08:
                    changer(m, ";", "point-virgule (image)")
                elif m["texte"] == ";" and d <= 0.04:
                    changer(m, ":", "deux-points (image)")

    # 5. ponctuation : règles du français écrit
    ordre = [m for m in mots]
    for i, m in enumerate(ordre):
        a, c, b = decouper(m["texte"])
        if not c or b not in (".", ","):
            continue
        suiv = ordre[i + 1] if i + 1 < len(ordre) else None
        meme_ligne = suiv is not None and suiv is m["_suiv"]
        sa, sc, _sb = decouper(suiv["texte"]) if suiv else ("", "", "")
        mot = c.lower()
        if b == ".":
            if not sc:
                continue
            abrev = mot in ABREVIATIONS or (len(c) < 3 and not c.isdigit()) or not connu(c)
            if sc[0].islower() and not sa and not abrev:
                changer(m, a + c + ",", "virgule")
            elif meme_ligne and re.fullmatch(r"\d{5}", sc) and len(c) >= 2:
                changer(m, a + c + ",", "virgule")
            elif mot in TITRES and sc.lower() in TITRES:
                changer(m, a + c + ",", "virgule")
            elif (meme_ligne and sc.lower() in TITRES and len(c) >= 3 and not abrev
                  and suiv["_suiv"] is not None and (decouper(suiv["_suiv"]["texte"])[1].lower() in TITRES
                                                     or suiv["texte"].endswith(","))):
                changer(m, a + c + ",", "virgule")
        elif b == "," and meme_ligne and sc in DEBUTS_PHRASE and mot not in TITRES:
            apres = ordre[i + 2]["texte"] if i + 2 < len(ordre) and ordre[i + 2] is suiv["_suiv"] else ""
            if not apres[:1].isdigit():
                changer(m, a + c + ".", "point")
    for i, m in enumerate(ordre):  # 254.80 euros -> 254,80 euros
        a, c, b = decouper(m["texte"])
        suiv = m["_suiv"]
        if re.fullmatch(r"\d{1,3}(?:[  ]?\d{3})*\.\d{1,2}", c) and suiv and decouper(suiv["texte"])[1].lower() in (
                "euros", "euro", "€", "eur", "%", "m", "cm", "mm", "km", "m²", "m2", "ha", "kg", "g", "l", "h", "ans"):
            changer(m, a + c.replace(".", ",") + b, "décimale")

    # 6. point final oublié (point pâle d'un JPEG compressé) : dernier mot d'une ligne suivie d'une majuscule
    #    ou de la fin du texte, relu seul ; le point n'est ajouté que si la relecture le voit au même endroit
    if image is not None:
        ordre = sorted(lignes.values(), key=lambda ms: min(m["_rang"] for m in ms))
        for k, ms in enumerate(ordre):
            m = ms[-1]
            a, c, b = decouper(m["texte"])
            if b or not c or not c.isalpha() or len(c) < 3 or not c[-1].islower():
                continue
            suivante = ordre[k + 1][0]["texte"] if k + 1 < len(ordre) else ""
            if suivante and not suivante[:1].isupper():
                continue
            try:
                lu, conf = relire_mot(image, m)
            except Exception:  # noqa: BLE001
                continue
            la, lc, lb = decouper(lu or "")
            if lc == c and lb == "." and conf >= 50:
                changer(m, m["texte"] + ".", "point final")
    for m in mots:
        m.pop("_prec", None)
        m.pop("_suiv", None)
        m.pop("_rang", None)
        m.pop("amas", None)
    return faites
