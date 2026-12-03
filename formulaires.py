"""Formulaires simplifiés « façon Excel » dans un PDF.

Chaque case créée a un nom (C1, C2… ou un nom choisi) et peut être utilisée dans des formules simples, écrites
comme dans Excel en français : =SI(C1=0;SOMME(C2;C3);0), =C2*C3, =SI(ET(C1;C4>100);"Oui";"Non")…
- case à cocher = VRAI / FAUX ;
- cellule texte ou nombre = valeur tapée ;
- cellule formule = calculée (dans l'Anonymiseur, et aussi dans Acrobat / les lecteurs PDF qui exécutent le
  JavaScript des formulaires, car la formule est traduite en script de calcul PDF).
La formule d'origine est gardée dans l'info-bulle du champ (/TU), pour pouvoir la relire et la modifier."""
import math
import re

FONCTIONS = {  # nom français (et anglais) -> nom interne
    "SI": "SI", "IF": "SI", "SOMME": "SOMME", "SUM": "SOMME", "ET": "ET", "AND": "ET", "OU": "OU", "OR": "OU",
    "NON": "NON", "NOT": "NON", "MOYENNE": "MOYENNE", "AVERAGE": "MOYENNE", "MIN": "MIN", "MAX": "MAX",
    "ARRONDI": "ARRONDI", "ROUND": "ARRONDI", "ABS": "ABS", "ESTVIDE": "ESTVIDE", "ISBLANK": "ESTVIDE",
    "CONCAT": "CONCAT", "CONCATENER": "CONCAT", "PRODUIT": "PRODUIT", "PRODUCT": "PRODUIT",
}
ERREUR = "#ERREUR"


class ErreurFormule(ValueError):
    pass


# ------------------------------------------------------------------ lecture de la formule

_JETON = re.compile(r"""\s*(?:
    (?P<texte>"(?:[^"]|"")*")
  | (?P<nombre>\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?)
  | (?P<nom>[A-Za-zÀ-ÿ_][A-Za-zÀ-ÿ0-9_.]*)
  | (?P<op><=|>=|<>|[-+*/^&=<>();:,%])
)""", re.X)


def jetons(formule):
    texte = formule.strip()
    if texte.startswith("="):
        texte = texte[1:]
    liste, i = [], 0
    while i < len(texte):
        if texte[i].isspace():
            i += 1
            continue
        m = _JETON.match(texte, i)
        if not m or m.end() == i:
            raise ErreurFormule(f"caractère inattendu : « {texte[i]} »")
        genre = m.lastgroup
        valeur = m.group(genre)
        liste.append((genre, valeur))
        i = m.end()
    # « , » : séparateur d'arguments (comme « ; »), sauf entre deux chiffres (déjà lu comme décimale)
    # « : » entre deux noms = plage (C1:C4) ; sinon c'est un séparateur tapé par erreur
    propres = []
    for k, (genre, valeur) in enumerate(liste):
        if genre == "op" and valeur == ",":
            valeur = ";"
        if genre == "op" and valeur == ":":
            avant = liste[k - 1][0] if k else None
            apres = liste[k + 1][0] if k + 1 < len(liste) else None
            if not (avant == "nom" and apres == "nom"):
                valeur = ";"
        propres.append((genre, valeur))
    return propres


class _Lecteur:
    def __init__(self, formule):
        self.j = jetons(formule)
        self.i = 0

    def voir(self):
        return self.j[self.i] if self.i < len(self.j) else (None, None)

    def prendre(self, valeur=None):
        g, v = self.voir()
        if valeur is not None and v != valeur:
            raise ErreurFormule(f"« {valeur} » attendu" + (f" au lieu de « {v} »" if v else " à la fin"))
        self.i += 1
        return g, v

    def lire(self):
        if not self.j:
            raise ErreurFormule("formule vide")
        arbre = self.comparaison()
        if self.i < len(self.j):
            raise ErreurFormule(f"« {self.j[self.i][1]} » en trop")
        return arbre

    def comparaison(self):
        g = self.concat()
        while self.voir()[1] in ("=", "<>", "<", ">", "<=", ">="):
            op = self.prendre()[1]
            g = ("op", op, g, self.concat())
        return g

    def concat(self):
        g = self.somme()
        while self.voir()[1] == "&":
            self.prendre()
            g = ("op", "&", g, self.somme())
        return g

    def somme(self):
        g = self.produit()
        while self.voir()[1] in ("+", "-"):
            op = self.prendre()[1]
            g = ("op", op, g, self.produit())
        return g

    def produit(self):
        g = self.puissance()
        while self.voir()[1] in ("*", "/"):
            op = self.prendre()[1]
            g = ("op", op, g, self.puissance())
        return g

    def puissance(self):
        g = self.unaire()
        while self.voir()[1] == "^":
            self.prendre()
            g = ("op", "^", g, self.unaire())
        return g

    def unaire(self):
        if self.voir()[1] in ("-", "+"):
            op = self.prendre()[1]
            x = self.unaire()
            return ("neg", x) if op == "-" else x
        x = self.primaire()
        if self.voir()[1] == "%":
            self.prendre()
            x = ("op", "/", x, ("num", 100.0))
        return x

    def primaire(self):
        g, v = self.voir()
        if g == "nombre":
            self.prendre()
            return ("num", float(v.replace(",", ".")))
        if g == "texte":
            self.prendre()
            return ("str", v[1:-1].replace('""', '"'))
        if v == "(":
            self.prendre()
            x = self.comparaison()
            self.prendre(")")
            return x
        if g == "nom":
            self.prendre()
            haut = v.upper()
            if self.voir()[1] == "(":
                if haut not in FONCTIONS:
                    raise ErreurFormule(f"fonction inconnue : {v}")
                self.prendre("(")
                args = []
                if self.voir()[1] != ")":
                    args.append(self.argument())
                    while self.voir()[1] == ";":
                        self.prendre()
                        args.append(self.argument())
                self.prendre(")")
                return ("fn", FONCTIONS[haut], args)
            if haut in ("VRAI", "TRUE"):
                return ("bool", True)
            if haut in ("FAUX", "FALSE"):
                return ("bool", False)
            return ("ref", v)
        raise ErreurFormule("formule incomplète" if g is None else f"« {v} » inattendu")

    def argument(self):
        if self.voir()[0] == "nom" and self.i + 2 < len(self.j) and self.j[self.i + 1][1] == ":":
            a = self.prendre()[1]
            self.prendre(":")
            b = self.prendre()[1]
            return ("plage", a, b)
        return self.comparaison()


def lire_formule(formule):
    return _Lecteur(formule).lire()


def plage(a, b, noms):
    """C1:C4 -> [C1, C2, C3, C4] (noms existants, même préfixe, numéros consécutifs)."""
    ma, mb = re.fullmatch(r"(.*?)(\d+)", a), re.fullmatch(r"(.*?)(\d+)", b)
    if not ma or not mb or ma.group(1).upper() != mb.group(1).upper():
        raise ErreurFormule(f"plage {a}:{b} incomprise")
    debut, fin = sorted((int(ma.group(2)), int(mb.group(2))))
    connus = {n.upper(): n for n in noms}
    return [connus[f"{ma.group(1)}{k}".upper()] for k in range(debut, fin + 1) if f"{ma.group(1)}{k}".upper() in connus]


def references(arbre, noms=()):
    """Noms des cellules utilisées par une formule."""
    genre = arbre[0]
    if genre == "ref":
        return {arbre[1]}
    if genre == "plage":
        return set(plage(arbre[1], arbre[2], noms))
    if genre == "op":
        return references(arbre[2], noms) | references(arbre[3], noms)
    if genre == "neg":
        return references(arbre[1], noms)
    if genre == "fn":
        return set().union(*(references(a, noms) for a in arbre[2])) if arbre[2] else set()
    return set()


# ------------------------------------------------------------------ calcul (dans l'Anonymiseur)

def nombre(v):
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[\s\u00a0\u202f€]", "", str(v or "")).replace(",", ".")
    if s == "":
        return 0.0
    try:
        return float(s)
    except ValueError:
        raise ErreurFormule(f"« {v} » n'est pas un nombre") from None


def vrai(v):
    if isinstance(v, str):
        if v.strip().upper() in ("VRAI", "TRUE", "OUI", "YES", "X"):
            return True
        if v.strip().upper() in ("FAUX", "FALSE", "NON", "NO", "OFF", ""):
            return False
    return nombre(v) != 0


def afficher(v):
    """Valeur calculée -> texte affiché dans la cellule (à la française)."""
    if isinstance(v, bool):
        return "VRAI" if v else "FAUX"
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return ERREUR
        v = round(v, 2)
        if v == int(v):
            return str(int(v))
        return f"{v}".replace(".", ",")
    return str(v)


def evaluer(arbre, valeur_de):
    """valeur_de(nom) -> valeur de la cellule (bool, float ou texte)."""
    genre = arbre[0]
    if genre in ("num", "str", "bool"):
        return arbre[1]
    if genre == "ref":
        return valeur_de(arbre[1])
    if genre == "neg":
        return -nombre(evaluer(arbre[1], valeur_de))
    if genre == "plage":
        raise ErreurFormule("une plage (C1:C4) ne s'utilise que dans une fonction (SOMME…)")
    if genre == "op":
        op, a, b = arbre[1], evaluer(arbre[2], valeur_de), evaluer(arbre[3], valeur_de)
        if op == "&":
            return afficher(a) + afficher(b)
        if op in ("=", "<>", "<", ">", "<=", ">="):
            try:
                x, y = nombre(a), nombre(b)
            except ErreurFormule:
                x, y = afficher(a).lower(), afficher(b).lower()
            return {"=": x == y, "<>": x != y, "<": x < y, ">": x > y, "<=": x <= y, ">=": x >= y}[op]
        x, y = nombre(a), nombre(b)
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if op == "/":
            if y == 0:
                raise ErreurFormule("division par zéro")
            return x / y
        if op == "^":
            return x ** y
    if genre == "fn":
        nom, args = arbre[1], arbre[2]

        def valeurs():
            for a in args:
                if a[0] == "plage":
                    for n in a[3] if len(a) > 3 else []:
                        yield valeur_de(n)
                else:
                    yield evaluer(a, valeur_de)
        if nom == "SI":
            if not 2 <= len(args) <= 3:
                raise ErreurFormule("SI(condition;si vrai;si faux)")
            if vrai(evaluer(args[0], valeur_de)):
                return evaluer(args[1], valeur_de)
            return evaluer(args[2], valeur_de) if len(args) == 3 else False
        liste = list(valeurs())
        if nom == "SOMME":
            return sum(nombre(v) for v in liste)
        if nom == "PRODUIT":
            return math.prod(nombre(v) for v in liste) if liste else 0.0
        if nom == "MOYENNE":
            return sum(nombre(v) for v in liste) / len(liste) if liste else 0.0
        if nom == "MIN":
            return min((nombre(v) for v in liste), default=0.0)
        if nom == "MAX":
            return max((nombre(v) for v in liste), default=0.0)
        if nom == "ET":
            return all(vrai(v) for v in liste)
        if nom == "OU":
            return any(vrai(v) for v in liste)
        if nom == "NON":
            return not vrai(liste[0]) if liste else True
        if nom == "ABS":
            return abs(nombre(liste[0]))
        if nom == "ARRONDI":
            chiffres = int(nombre(liste[1])) if len(liste) > 1 else 0
            x = nombre(liste[0])
            return math.floor(abs(x) * 10 ** chiffres + 0.5) / 10 ** chiffres * (1 if x >= 0 else -1)
        if nom == "ESTVIDE":
            return liste[0] in ("", None)
        if nom == "CONCAT":
            return "".join(afficher(v) for v in liste)
    raise ErreurFormule("formule incomprise")


def _developper(arbre, noms):
    """Remplace les plages par la liste de leurs cellules (gardée dans le nœud)."""
    genre = arbre[0]
    if genre == "plage":
        return ("plage", arbre[1], arbre[2], plage(arbre[1], arbre[2], noms))
    if genre == "op":
        return ("op", arbre[1], _developper(arbre[2], noms), _developper(arbre[3], noms))
    if genre == "neg":
        return ("neg", _developper(arbre[1], noms))
    if genre == "fn":
        return ("fn", arbre[1], [_developper(a, noms) for a in arbre[2]])
    return arbre


class Classeur:
    """Les cellules d'un formulaire : {nom: {"genre": "case"|"texte"|"nombre"|"formule", "valeur", "formule"}}."""

    def __init__(self, cellules):
        self.cellules = cellules
        self.noms = list(cellules)
        self._connus = {n.upper(): n for n in self.noms}
        self.arbres, self.erreurs, self.resultats = {}, {}, {}
        for nom, c in cellules.items():
            if c.get("genre") == "formule":
                try:
                    self.arbres[nom] = _developper(lire_formule(c.get("formule") or ""), self.noms)
                except ErreurFormule as e:
                    self.erreurs[nom] = str(e)

    def valeur_saisie(self, nom):
        c = self.cellules[nom]
        if c.get("genre") == "case":
            return bool(c.get("valeur"))
        v = c.get("valeur") or ""
        try:
            return nombre(v) if str(v).strip() else ""
        except ErreurFormule:
            return str(v)

    def calculer(self):
        """Calcule toutes les formules. Renvoie {nom: texte affiché} (erreurs : « #ERREUR »)."""
        self.resultats, en_cours = {}, set()

        def valeur_de(nom):
            vrai_nom = self._connus.get(nom.upper())
            if vrai_nom is None:
                raise ErreurFormule(f"cellule inconnue : {nom}")
            if vrai_nom not in self.arbres:
                if vrai_nom in self.erreurs:
                    raise ErreurFormule(f"{vrai_nom} : {self.erreurs[vrai_nom]}")
                return self.valeur_saisie(vrai_nom)
            if vrai_nom in self.resultats:
                r = self.resultats[vrai_nom]
                if isinstance(r, ErreurFormule):
                    raise r
                return r
            if vrai_nom in en_cours:
                raise ErreurFormule(f"référence circulaire ({vrai_nom})")
            en_cours.add(vrai_nom)
            try:
                r = evaluer(self.arbres[vrai_nom], valeur_de)
            except ErreurFormule as e:
                self.resultats[vrai_nom] = e
                raise
            finally:
                en_cours.discard(vrai_nom)
            self.resultats[vrai_nom] = r
            return r
        affichage = {}
        for nom in self.arbres:
            try:
                affichage[nom] = afficher(valeur_de(nom))
            except ErreurFormule as e:
                self.erreurs.setdefault(nom, str(e))
                affichage[nom] = ERREUR
        for nom in self.erreurs:
            affichage.setdefault(nom, ERREUR)
        return affichage

    def ordre(self):
        """Formules dans l'ordre de calcul (celles dont dépendent les autres d'abord)."""
        vues, ordre = set(), []

        def visiter(nom, chemin=()):
            if nom in vues or nom in chemin or nom not in self.arbres:
                return
            for dep in references(self.arbres[nom], self.noms):
                visiter(self._connus.get(dep.upper(), dep), chemin + (nom,))
            vues.add(nom)
            ordre.append(nom)
        for nom in self.arbres:
            visiter(nom)
        return ordre


# ------------------------------------------------------------------ traduction en JavaScript PDF (Acrobat…)

PRELUDE_JS = (
    'var d=this;'
    'function v(n){var f=d.getField(n);if(!f)return 0;if(f.type=="checkbox")return f.value!="Off";'
    'var x=f.value;if(typeof x=="number")return x;var s=String(x).replace(/[\\s\\u00a0\\u202f\\u20ac]/g,"")'
    '.replace(",",".");if(s==="")return "";return isNaN(Number(s))?String(x):Number(s);}'
    'function num(x){if(typeof x=="boolean")return x?1:0;if(x===""||x===null)return 0;var y=Number(x);'
    'return isNaN(y)?0:y;}'
    'function vr(x){if(typeof x=="string"){var u=x.toUpperCase();if(u=="VRAI"||u=="OUI"||u=="X")return true;'
    'if(u=="FAUX"||u=="NON"||u=="")return false;}return num(x)!=0;}'
    'function aff(x){if(typeof x=="boolean")return x?"VRAI":"FAUX";if(typeof x=="number"){var r=Math.round(x*100)/100;'
    'return String(r).replace(".",",");}return String(x);}'
    'function cmp(a,b){if(typeof a!="string"&&typeof b!="string")return [num(a),num(b)];'
    'var x=Number(String(a).replace(",",".")),y=Number(String(b).replace(",","."));'
    'if(!isNaN(x)&&!isNaN(y)&&String(a)!==""&&String(b)!=="")return [x,y];'
    'return [aff(a).toLowerCase(),aff(b).toLowerCase()];}'
)


def _js_chaine(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def en_js(arbre):
    genre = arbre[0]
    if genre == "num":
        return repr(arbre[1])
    if genre == "str":
        return _js_chaine(arbre[1])
    if genre == "bool":
        return "true" if arbre[1] else "false"
    if genre == "ref":
        return f"v({_js_chaine(arbre[1])})"
    if genre == "neg":
        return f"(-num({en_js(arbre[1])}))"
    if genre == "plage":
        return ",".join(f"v({_js_chaine(n)})" for n in arbre[3])
    if genre == "op":
        op, a, b = arbre[1], en_js(arbre[2]), en_js(arbre[3])
        if op == "&":
            return f"(aff({a})+aff({b}))"
        if op in ("=", "<>", "<", ">", "<=", ">="):
            js = {"=": "==", "<>": "!=", "<": "<", ">": ">", "<=": "<=", ">=": ">="}[op]
            return f"(function(c){{return c[0]{js}c[1];}})(cmp({a},{b}))"
        if op == "^":
            return f"Math.pow(num({a}),num({b}))"
        return f"(num({a}){op}num({b}))"
    if genre == "fn":
        nom, args = arbre[1], arbre[2]
        if nom == "SI":
            sinon = en_js(args[2]) if len(args) > 2 else "false"
            return f"(vr({en_js(args[0])})?({en_js(args[1])}):({sinon}))"
        liste = "[" + ",".join(en_js(a) for a in args) + "]"
        corps = {
            "SOMME": "var s=0;for(var i=0;i<t.length;i++)s+=num(t[i]);return s;",
            "PRODUIT": "var s=1;for(var i=0;i<t.length;i++)s*=num(t[i]);return t.length?s:0;",
            "MOYENNE": "var s=0;for(var i=0;i<t.length;i++)s+=num(t[i]);return t.length?s/t.length:0;",
            "MIN": "var s=null;for(var i=0;i<t.length;i++)s=(s===null)?num(t[i]):Math.min(s,num(t[i]));return s||0;",
            "MAX": "var s=null;for(var i=0;i<t.length;i++)s=(s===null)?num(t[i]):Math.max(s,num(t[i]));return s||0;",
            "ET": "for(var i=0;i<t.length;i++)if(!vr(t[i]))return false;return true;",
            "OU": "for(var i=0;i<t.length;i++)if(vr(t[i]))return true;return false;",
            "NON": "return !vr(t[0]);",
            "ABS": "return Math.abs(num(t[0]));",
            "ARRONDI": "var p=Math.pow(10,t.length>1?num(t[1]):0);var x=num(t[0]);"
                       "return (x<0?-1:1)*Math.floor(Math.abs(x)*p+0.5)/p;",
            "ESTVIDE": "return t[0]===\"\";",
            "CONCAT": "var s=\"\";for(var i=0;i<t.length;i++)s+=aff(t[i]);return s;",
        }[nom]
        return f"(function(t){{{corps}}})({liste})"
    raise ErreurFormule("formule incomprise")


def script_calcul(formule, noms):
    """Formule Excel -> script de calcul PDF (event.value = …)."""
    arbre = _developper(lire_formule(formule), noms)
    return PRELUDE_JS + f"try{{event.value=aff({en_js(arbre)});}}catch(e){{event.value=\"{ERREUR}\";}}"
