#!/usr/bin/env python3
"""
Anonymiseur local de documents (français).
Fonctionne 100 % hors ligne une fois installé : aucune donnée n'est envoyée sur Internet.

Détecte :
  - par règles : e-mails, téléphones FR, IBAN, cartes bancaires, n° de sécu (NIR),
    SIREN/SIRET, TVA intracom., adresses postales, codes postaux + ville,
    dates et lieux de naissance, nationalité
  - spécifique contrats : n° de contrat / dossier / client / référence
  - spécifique RH : matricules, CNI, passeport, titre de séjour, permis,
    salaires et primes si on le demande (--masquer-salaires) ; les autres montants
    et les dates restent visibles (sauf dates de naissance)
  - alerte (sans masquer) si le texte semble contenir des données sensibles
    au sens du RGPD (santé, syndicat, religion…) : à relire à la main
  - par IA (spaCy, modèle français local) : noms de personnes, lieux, organisations

Sorties :
  - PDF et images -> document CAVIARDÉ (bandes noires ; le texte dessous est
    réellement supprimé, métadonnées effacées). --texte donne un .txt à la place.
  - Word, txt, md, csv -> texte où chaque donnée devient une étiquette ([PERSONNE_1]…)

OCR (PDF scannés, photos de documents) : utilise Tesseract, lui aussi 100 % local.
  Les pages sans texte sont lues automatiquement par OCR ; --ocr force l'OCR partout.

Usage :
  python anonymiser.py contrat.docx
  python anonymiser.py scan_contrat.pdf photo_cni.jpg
  python anonymiser.py dossier/*.pdf
  python anonymiser.py --remettre Anonymisés/note_anonymise.docx   (remet les vrais noms)
  python anonymiser.py note.txt --sans-ia --sans-org
"""
from version import VERSION  # noqa: E402  (numéro de version : fichier version.py)

import argparse
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- règles

def nir_ok(valeur):
    """Contrôle de la clé du n° de sécurité sociale (si elle est présente)."""
    v = re.sub(r"\s", "", valeur).upper().replace("2A", "19").replace("2B", "18")
    if len(v) != 15 or not v.isdigit():
        return len(v) == 13
    return 97 - int(v[:13]) % 97 == int(v[13:])


def dossier_appli():
    """Dossier de l'outil : à côté de l'exécutable une fois installé, sinon à côté de ce script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def dossier_ressources():
    """Fichiers embarqués par l'installateur (modèle, Tesseract) — _internal dans la version installée."""
    return Path(getattr(sys, "_MEIPASS", dossier_appli()))


_NLP = None  # modèle de langue, renseigné au chargement de l'Anonymiseur
_DICO = {}


def mot_du_dictionnaire(mot):
    """Vrai si le mot est un mot ordinaire du français (« Total », « Rémunérations », « Revenus »)."""
    m = mot.lower()
    if m not in _DICO:
        _DICO[m] = bool(_NLP is not None and _NLP.vocab[m].has_vector
                        and _NLP(m)[0].pos_ not in ("PROPN", "X"))
    return _DICO[m]


def ville_plausible(texte):
    """« 33000 Bordeaux » oui ; « 41890 Revenus » ou « 14555 Total » (montants d'un tableau) non."""
    ville = re.sub(r"^\d{5}\s+", "", texte).strip()
    premier = re.split(r"[ \-]", ville)[0]
    if ville.lower() in VILLES or premier.lower() in VILLES:
        return True
    if faux_positif(ville) or faux_positif(premier):
        return False
    # « SAINT-PALAIS-SUR-MER », « Saint-Jean-de-Luz » : nom composé avec traits d'union
    if re.search(r"\w-\w", ville) and sum(c.isupper() for c in ville) >= 2:
        return True
    # Ville écrite en capitales après un code postal (« 40200 MIMIZAN ») : c'est l'usage des adresses
    if ville.isupper() and sum(c.isalpha() for c in ville) >= 3:
        return True
    return not (faux_positif(ville) or mot_du_dictionnaire(premier))


MOTS_ENTREPRISE = re.compile(r"(?i)sir[ée]n|siret|\br\.?\s?c\.?\s?s\b|immatricul|registre|identifiant|"
                             r"identification|n°\s*tva|tva intra|kbis|soci[ée]t[ée]")


def numero_entreprise_ok(valeur, texte=None, d=0, f=0):
    """SIREN / SIRET écrit sans mot-clé juste devant : clé de Luhn exacte, et pas un montant d'un tableau.
    Dans un bilan, deux montants voisins (« 45 678 » puis « 123 456 ») forment souvent 3 groupes de 3 chiffres
    dont la clé tombe juste une fois sur dix : sans « SIREN », « RCS »… autour, ce n'est pas un numéro."""
    if not luhn_ok(valeur):
        return False
    if texte is None:
        return True
    if MOTS_ENTREPRISE.search(texte[max(0, d - 90):f + 60]):
        return True
    if re.search(r"\d[ \u00a0\u202f]$", texte[max(0, d - 2):d]):
        return False  # suite d'un montant plus grand (« 1 234 567 890 »)
    # Voisinage (avant et après, lignes et cases comprises) plein de montants : un tableau, pas un numéro
    autour = texte[max(0, d - 160):d] + " " + texte[f:f + 160]
    montants = re.findall(r"(?<![\w])\d{1,3}(?:[ \u00a0\u202f.]\d{3})+(?:,\d+)?(?![\w])|(?<![\w])\d{3,}(?![\w])", autour)
    return len(montants) < 3


numero_entreprise_ok.contexte = True


def luhn_ok(chiffres: str) -> bool:
    d = [int(c) for c in chiffres if c.isdigit()]
    total = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return len(d) > 0 and total % 10 == 0


MAJ = r"[A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ]"
MOT = r"[A-Za-zÀ-ÿ'\-]"

# Morceaux des règles de références (contrats, polices, dossiers…)
MOT_REF = (r"(?:contrat|avenant|police|dossier|client|adh[ée]rent|soci[ée]taire|abonn[ée]|abonnement|"
           r"souscripteur|sinistre|commande|bon\s+de\s+commande|compte\s+client|r[ée]f[ée]rence|r[ée]f\.?)")
NUM_REF = r"(?:n\s?[°ºo]\.?|num[ée]ro|no\.)"
# Valeur : lettres/chiffres/-/./_ ; des groupes de chiffres séparés par une espace restent ensemble
# Fin de valeur : on prend le numéro en entier (pas de coupure au milieu), et ce n'est pas un montant,
# une durée ni une quantité (« Montant du contrat : 1 250 € », « Durée du contrat : 36 mois »)
FIN_REF = (r"(?![A-Z0-9\-/_]|[ ]\d{2}|[.,]\d)"
           r"(?!\s*(?:€|euros?\b|eur\b|%|mois\b|ans?\b|ann[ée]es?\b|jours?\b|semaines?\b|heures?\b|h\b|"
           r"ht\b|ttc\b|m2|m²|km\b|pages?\b|exemplaires?\b|unit[ée]s?\b))")
VALEUR_REF = r"(?P<v>[A-Z0-9](?:[A-Z0-9\-/_.]|[ ](?=\d{2}))*[A-Z0-9])" + FIN_REF
DATE_SEULE = re.compile(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}")


def reference_ok(valeur):
    """Un vrai numéro : au moins 3 chiffres, et pas une simple date."""
    v = valeur.strip()
    return sum(c.isdigit() for c in v) >= 3 and not DATE_SEULE.fullmatch(v)


REGLES = [
    # (type, motif, validation éventuelle)
    ("EMAIL", re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"), None),
    # Avis d'impôt : numéro fiscal (13 chiffres) et référence de l'avis
    ("NUMERO_FISCAL", re.compile(
        r"(?i)(?:num[ée]ro|n°|identifiant)\s+fiscal[^\d\n]{0,30}(?P<v>\d(?: ?\d){12})(?!\d)"), None),
    ("NUMERO_FISCAL", re.compile(r"(?i)\bSPI\b\s*:?\s*(?P<v>\d(?: ?\d){12})(?!\d)"), None),
    ("REFERENCE", re.compile(
        r"(?i)r[ée]f[ée]rence\s+(?:de\s+l['’]\s?avis|d['’]avis)\s*:?\s*(?P<v>[0-9A-Z](?:[ ]?[0-9A-Z]){9,19})"), None),
    ("TELEDECLARANT", re.compile(
        r"(?i)(?:n°|num[ée]ro)\s+(?:de\s+)?(?:t[ée]l[ée])?d[ée]clarant[^\d\n]{0,10}(?P<v>\d(?: ?\d){7,15})"), None),
    # « société civile LES FAUVETTES », « La société QZR GROUP » : nom en CAPITALES après « société … »
    ("ORGANISATION", re.compile(
        r"(?i:soci[ée]t[ée])(?:[ \t]+(?i:civile(?:[ \t]+immobili[èe]re|[ \t]+de[ \t]+moyens)?|"
        r"par[ \t]+actions[ \t]+simplifi[ée]e(?:[ \t]+unipersonnelle)?|anonyme|"
        r"[àa][ \t]+responsabilit[ée][ \t]+limit[ée]e|en[ \t]+nom[ \t]+collectif|d[ée]nomm[ée]e))?[ \t]+"
        r"[«\"“]?[ \t]*(?P<v>(?:LES|LE|LA|L'|DES|DU|DE)?[ \t]*[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9'’&\-]+"
        r"(?:[ \t]+(?:&|ET|DE|DES|DU|LA|LE|LES)?[ \t]*[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9'’&\-]+){0,4})(?![a-zà-ÿ])"),
     lambda v: not faux_positif(v) and not re.fullmatch(r"[\d ]+", v) and len(re.sub(r"\W", "", v)) >= 3),
    # « SAINT-PALAIS-SUR-MER (17420) » : ville suivie de son code postal entre parenthèses
    ("CP_VILLE", re.compile(
        r"\b(?P<v>[A-ZÀ-Ý][A-Za-zÀ-ÿ'’]+(?:[ \-](?:sur|sous|en|de|du|des|la|le|les|lès|aux|[A-ZÀ-Ý][A-Za-zÀ-ÿ'’]+)){0,5}"
        r"[ \t]*\((?:0[1-9]|[1-8]\d|9[0-8])\d{3}\))"), lambda v: ville_plausible(re.sub(r"\s*\(.*", "", v))),
    # Nom de société après sa forme juridique (« SCI LES TILLEULS », « SARL Dupont & Fils »)
    ("ORGANISATION", re.compile(
        r"\b(?:SCI|SCCV|SCPI|SCP|SCM|SCEA|SCOP|SCIC|SCA|SCS|SC|SARLU|SARL|SASU|SAS|SELARL|SELASU|SELAS|SELAFA|"
        r"SELCA|SELEURL|SPFPL|EURL|SNC|GAEC|EARL|GIE|SEM|SEP|SA)[ \t]+"
        r"(?P<v>(?:(?:DES|DU|DE|LES|LA|LE|L'|D'|ET|&)[ \t]+)?[A-ZÀ-Ý0-9][\w'’\-]*"
        r"(?:[ \t]+(?:(?:des|du|de|les|la|le|et|&|DES|DU|DE|LES|LA|LE|ET)[ \t]+)?"
        r"(?!\d+(?:\s?(?:bis|ter))?,?\s+(?i:rue|avenue|av\.|bd|boulevard|place|chemin|all[ée]e|impasse|route|quai|cours)\b)"
        r"(?!(?i:monsieur|madame|mademoiselle|messieurs|mme|mlle|ma[iî]tre|docteur|dr|me|m)\b\.?)"
        r"[A-ZÀ-Ý0-9][\w'’\-]*){0,5})"),
     lambda v: not faux_positif(v) and not re.fullmatch(r"[\d ]+", v)),
    # Holdings : « QWX HOLDING », « QWX Holding », « HOLDING QWX », « la holding QWX »
    ("ORGANISATION", re.compile(
        r"(?<![\w'’])(?P<v>(?:[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9&'’\-]*[ \t]+){1,3}(?:HOLDING|Holding)S?)(?![\w])"),
     lambda v: not faux_positif(re.sub(r"(?i)\s*holdings?$", "", v))),
    ("ORGANISATION", re.compile(
        r"(?i:holding)[ \t]+(?P<v>[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9&'’\-]+(?:[ \t]+[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9&'’\-]+){0,2})"
        r"(?![a-zà-ÿ])"),
     lambda v: not faux_positif(v) and len(re.sub(r"\W", "", v)) >= 2),
    # Nom après une civilité, même en capitales (« Monsieur Christophe VALLIER »)
    ("PERSONNE", re.compile(
        r"\b(?:Monsieur|Madame|Mademoiselle|MONSIEUR|MADAME|MADEMOISELLE|M\.|Mme|Mlle|Mr|Me|Ma[iî]tre|MA[IÎ]TRE|"
        r"Dr\.?|DR\.?|Docteur|DOCTEUR|Pr\.?|PR\.?|Professeur|PROFESSEUR)[ \t]+"
        r"(?P<v>[A-ZÀ-Ý][A-Za-zÀ-ÿ'’\-]+(?:[ \t]+(?:(?:de|du|des|d'|le|la|van|von|ben|el)[ \t]+)?"
        r"[A-ZÀ-Ý][A-Za-zÀ-ÿ'’\-]+){0,3})"), lambda v: not faux_positif(v)),
    # Signature « NOM Prénom » seule sur sa ligne (« TROMBERT Arthur Florian »)
    ("PERSONNE", re.compile(
        r"^[ \t]*(?P<v>[A-ZÀ-Ý]{2,}(?:[-' ][A-ZÀ-Ý]{2,})?(?:[ \t]+[A-ZÀ-Ý][a-zà-ÿ]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?){1,3})[ \t]*$",
        re.MULTILINE), lambda v: not faux_positif(v.split()[0]) and not faux_positif(v)),
    # N° SIREN / SIRET / RCS annoncé par un mot-clé (même si la clé de contrôle ne correspond pas)
    ("SIREN", re.compile(
        r"(?:SIRET|SIREN|R\.?C\.?S\.?|registre du commerce[^\n]{0,70}?|immatricul[ée]+[^\n]{0,90}?)"
        r"\s*(?:sous le )?(?:n[°o]|num[ée]ro)?\s*:?\s*(?P<v>(?:[A-Z]\s)?\d{3}\s?\d{3}\s?\d{3}(?:\s?\d{5})?)\b",
        re.IGNORECASE), None),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,3})?\b"), None),
    ("NIR", re.compile(r"(?i)(?:s[ée]curit[ée]\s+sociale|n°\s*s[ée]cu|n°\s*ss|\bNIR\b)\s*:?\s*(?P<v>[12](?: ?[\dAB]){12,14})"), None),
    ("NIR", re.compile(r"\b[12] ?\d{2} ?(?:0[1-9]|1[0-2]|[2-9]\d) ?(?:\d{2}|2[AB]) ?\d{3} ?\d{3}(?: ?\d{2})?\b"), nir_ok),
    ("TVA", re.compile(r"\bFR\s?[0-9A-Z]{2}\s?\d{3}\s?\d{3}\s?\d{3}\b"), None),
    # Sans mot-clé : format strict sur une seule ligne, et jamais un montant (pas de décimales autour)
    ("SIRET", re.compile(r"(?<![\d.,])\d{3} ?\d{3} ?\d{3} ?\d{5}(?![\d]|[.,]\d)"), numero_entreprise_ok),
    # Chiffres écrits un par un dans les cases d'un formulaire (« 9 1 3 8 4 6 8 9 5 0 0 0 2 1 »)
    ("SIRET", re.compile(r"(?<![\d|])(?:\d[ \t|]{1,4}){13}\d(?![\d|])"), luhn_ok),
    ("SIREN", re.compile(r"(?<![\d.,])(?:\d{9}|\d{3} \d{3} \d{3})(?![\d]|[.,]\d| \d)"), numero_entreprise_ok),
    # Carte bancaire : groupes de 4 chiffres (ou format Amex 4-6-5)
    ("CARTE", re.compile(r"(?<![\d.,])(?:\d{4}([ \-]?)\d{4}\1\d{4}\1\d{4}(?:\1\d{1,3})?|\d{4}[ \-]?\d{6}[ \-]?\d{5})(?![\d]|[.,]\d)"),
     luhn_ok),
    # Formulaires scannés : SIRET/SIREN écrit en cases, que l'OCR lit mal (« [9[113/8lal6[8lo[5[o »).
    # On masque toute la suite de « chiffres » qui suit le mot-clé sur la même ligne.
    ("SIRET", re.compile(r"(?i)\b(?:n[°o]\s*)?s[il1|]re[tn]\b\s*:?\s*"
                         r"(?P<v>[\[\]{}|/\\()!.,'\-\d oOlIiaAsSBgZDqfFtTrjL]{9,48}[\d\]}|)oOlI])"),
     lambda v: sum(c.isdigit() for c in v) >= 6),
    ("TELEPHONE", re.compile(r"(?:(?:\+|00)33 ?(?:\(0\) ?)?|(?<!\d)0)[1-9](?:[ .\-]?\d{2}){4}(?!\d)"), None),
    ("ADRESSE", re.compile(
        r"\b\d{1,4}(?:\s?[-–à]\s?\d{1,4})?(?:\s?(?:bis|ter))?,?[ \t]+(?:rue|avenue|av\.|boulevard|bd|place|chemin|all[ée]e|impasse|route|quai|cours|square|r[ée]sidence|lotissement)"
        r"[ \t]+[A-Za-zÀ-ÿ'’\- ]{0,50}[A-Za-zÀ-ÿ]",
        re.IGNORECASE), None),
    # Code postal + ville : sur la même ligne, pas dans un tableau de montants (« 112613 Rémunérations »)
    ("CP_VILLE", re.compile(rf"(?<![\d\-–] )(?<![\d.,\-–])\b(?:0[1-9]|[1-8]\d|9[0-8])\d{{3}}[ \t]+{MAJ}{MOT}+"
                            rf"(?:[ \-](?!SIRE|RCS|TVA|T[ée]l|Fax|Email|Tél){MAJ}{MOT}+){{0,3}}"), ville_plausible),
    ("DATE_NAISSANCE", re.compile(
        r"(?:n[ée]e?|n[ée]\(e\))\s+le\s+\d{1,2}(?:er)?[\s/.\-](?:\d{1,2}|[a-zéû]+)[\s/.\-]\d{2,4}", re.IGNORECASE), None),
    ("DATE_NAISSANCE", re.compile(
        r"date\s+de\s+naissance\s*:?\s*(?P<v>\d{1,2}(?:er)?[\s/.\-](?:\d{1,2}|[a-zéû]+)[\s/.\-]\d{2,4})", re.IGNORECASE), None),
    ("LIEU_NAISSANCE", re.compile(
        rf"(?:n[ée]e?|n[ée]\(e\))\s+(?:le\s+\S+\s+)?(?:à|a)\s+(?P<v>{MAJ}{MOT}+(?:[\s\-]{MAJ}{MOT}+)*(?:\s?\(\d{{2,3}}\))?)"), None),
    ("NATIONALITE", re.compile(r"nationalit[ée]\s*:?\s*(?:de\s+)?(?P<v>[A-Za-zÀ-ÿ\-]{4,})", re.IGNORECASE), None),

    # ---- Contrats : la valeur (groupe « v ») est masquée, le libellé reste lisible
    # Numéros de contrat, police, dossier, client… sous toutes leurs formes :
    #   « Contrat n° 45871236 », « N° de contrat : 45871236 », « Numéro client : C00451278 »,
    #   « Contrat : 45871236 », « Réf. contrat : AB123456 », « Votre contrat 45871236 a été… »,
    #   « Police n° 7845 1236 5487 » (groupes de chiffres séparés par des espaces)
    ("REFERENCE", re.compile(
        rf"{MOT_REF}(?:\s+[A-Za-zÀ-ÿ'’]+){{0,3}}?\s*{NUM_REF}\s*:?\s*{VALEUR_REF}", re.IGNORECASE), reference_ok),
    ("REFERENCE", re.compile(
        rf"{NUM_REF}\s*(?:d[eu]\s+|d['’]\s*)?(?:l['’]\s*|la\s+|votre\s+)?{MOT_REF}"
        rf"(?:\s+(?:est|:)\s*(?:le\s+|la\s+)?|\s*:?\s*){VALEUR_REF}", re.IGNORECASE), reference_ok),
    ("REFERENCE", re.compile(
        rf"(?:(?:r[ée]f[ée]rence|r[ée]f\.?|identifiant|id|code)\s+)?{MOT_REF}\s*:\s*{VALEUR_REF}", re.IGNORECASE),
     reference_ok),
    ("REFERENCE", re.compile(
        rf"(?:r[ée]f[ée]rence|r[ée]f\.?|identifiant)\s+{MOT_REF}\s*:?\s*{VALEUR_REF}", re.IGNORECASE), reference_ok),
    ("REFERENCE", re.compile(  # « votre contrat 45871236 » : au moins 5 chiffres, sans n°
        r"(?:contrat|police|dossier|adh[ée]rent|soci[ée]taire|sinistre)\s+(?P<v>(?=[A-Z0-9\-/]*\d{5})"
        r"[A-Z0-9][A-Z0-9\-/_.]*[A-Z0-9])\b" + FIN_REF, re.IGNORECASE), reference_ok),
    ("REFERENCE", re.compile(
        r"(?:r[ée]f[ée]rence|r[ée]f\.)\s*:\s*(?P<v>[A-Z0-9][A-Z0-9\-/_.]{2,}[A-Z0-9])" + FIN_REF, re.IGNORECASE),
     reference_ok),

    # ---- RH
    ("MATRICULE", re.compile(
        r"(?:matricule|(?:n[°o]|num[ée]ro|identifiant|id)\s+(?:de\s+)?(?:salari[ée]|employ[ée]|agent|personnel))"
        r"\s*(?:n[°o])?\s*:?\s*(?P<v>[A-Z0-9][A-Z0-9\-]{2,})", re.IGNORECASE), None),
    ("PIECE_IDENTITE", re.compile(
        r"(?:carte\s+(?:nationale\s+)?d'?\s?identit[ée]|CNI|passeport|titre\s+de\s+s[ée]jour|permis\s+de\s+conduire|permis)"
        r"[^\n\d]{0,25}?(?P<v>(?=[A-Z0-9]*\d)[A-Z0-9]{8,14})\b", re.IGNORECASE), None),
]

# Salaires : visibles par défaut, masqués avec --masquer-salaires (ou la case dans l’interface)
REGLE_SALAIRE = ("REMUNERATION", re.compile(
    r"(?:salaire|r[ée]mun[ée]ration|traitement|prime|indemnit[ée]|bonus|gratification|taux\s+horaire|brut|net)"
    r"[^\n.]{0,50}?(?P<v>\d{1,3}(?:[\s\u202f.]\d{3})*(?:,\d{1,2})?\s?(?:€|euros?|EUR|k€))", re.IGNORECASE), None)

# Vos propres règles : ajoutez des lignes (TYPE, re.compile(r"..."), None).
# Exemple pour des numéros de dossier internes du type « DOS-2024-00123 » :
#   ("DOSSIER_INTERNE", re.compile(r"\bDOS-\d{4}-\d{5}\b"), None),
REGLES_PERSO = [
]

# Données sensibles (art. 9 RGPD) : non masquées automatiquement, mais signalées
# (formulations précises : « syndicat des copropriétaires » ou « grèves, émeutes » ne déclenchent rien)
ALERTES = re.compile(
    r"arr[êe]ts?\s+(?:de\s+travail|maladie)|maladie|certificat\s+m[ée]dical|dossier\s+m[ée]dical|"
    r"m[ée]decin\s+du\s+travail|[ée]tat\s+de\s+sant[ée]|probl[èe]mes?\s+de\s+sant[ée]|donn[ée]es\s+de\s+sant[ée]|"
    r"handicap(?!(?:[ée]e?s?)?\s*:)|RQTH|invalidit[ée]|grossesse|enceinte|accident\s+du\s+travail|th[ée]rapeut|psychiatr|"
    r"appartenance\s+syndicale|d[ée]l[ée]gu[ée]e?\s+syndical|syndiqu[ée]|mandat\s+syndical|gr[ée]viste|"
    r"religio|confession\s+(?:religieuse|musulmane|juive|chr[ée]tienne)|orientation\s+sexuelle|"
    r"casier\s+judiciaire|condamnations?\s+p[ée]nale|origine\s+ethnique|opinions?\s+politiques?", re.IGNORECASE)

TYPES_NUMEROS = {"NUMERO_FISCAL", "TELEDECLARANT", "SIRET", "SIREN", "IBAN", "NIR", "CARTE", "TELEPHONE", "TVA", "PIECE_IDENTITE", "MATRICULE"}

TYPES_IA = {"PER": "PERSONNE", "LOC": "LIEU", "ORG": "ORGANISATION"}

# Civilités retirées devant les noms (« Mme Dubois » -> « Dubois »)
CIVILITES = {"m", "m.", "mr", "mr.", "mme", "mme.", "mlle", "me", "me.", "dr", "dr.", "pr", "monsieur",
             "madame", "mademoiselle", "maître", "maitre", "docteur", "professeur", "messieurs", "mesdames"}

# Mots que le modèle prend parfois pour des noms : jamais masqués seuls
FAUX_POSITIFS = {
    # formulaires, RH
    "carte", "iban", "siret", "siren", "tél", "tel", "téléphone", "email", "e-mail", "mail", "adresse", "objet",
    "article", "contrat", "montant", "date", "total", "client", "société", "signature", "madame", "monsieur",
    "référence", "réf", "annexe", "annexes", "page", "n°", "nom", "prénom", "passeport", "matricule", "salaire",
    "prime", "titre", "nationalité", "cni", "employeur", "salarié", "salariée", "préambule", "entre", "fait",
    # contrats, baux
    "bailleur", "preneur", "preneurs", "copreneur", "copreneurs", "partie", "parties", "locataire", "locataires",
    "propriétaire", "cédant", "cessionnaire", "caution", "garant", "sous-locataire", "bail", "baux", "locaux",
    "loués", "lieux", "immeuble", "travaux", "loyer", "charges", "effet", "durée", "code", "civil", "commerce",
    "tribunal", "tribunal judiciaire", "code civil", "code de commerce", "insee", "tva", "ht", "ttc", "kbis",
    "rcs", "dpe", "dta", "erp", "ilat", "ilc", "icc", "pc", "ar", "lrar", "état", "etat", "ville", "préfet",
    "république française", "conditions particulières", "conditions générales", "espace notarial", "notaires",
    "déductible", "deductible", "csg", "crds", "urssaf", "bnc", "bic", "cfe", "cvae", "siège", "exercice",
    "bilan", "actif", "passif", "résultat", "total", "dossier", "euros", "mission", "compte", "comptes",
    # organismes publics et grandes banques (pas des données personnelles)
    "urssaf", "dgfip", "impots.gouv", "direction générale des finances publiques", "finances publiques",
    "caf", "cpam", "assurance maladie", "pôle emploi", "france travail", "insee", "inpi", "carmf", "carpimko",
    "cipav", "cnavpl", "banque de france", "la poste", "bnp", "bnp paribas", "société générale",
    "crédit agricole", "caisse d'épargne", "crédit mutuel", "lcl", "banque populaire", "cic", "axa",
    "maif", "macif", "matmut", "allianz", "groupama", "france", "république française", "ordre des médecins",
    "conseil de l'ordre", "tribunal de commerce", "greffe", "cour d'appel", "cegid", "quadra",
    # formes de société, fonctions et formules juridiques
    "société civile", "civile", "placement", "immobilier", "immobilière", "anonyme", "sarl", "sas", "sasu",
    "sci", "scm", "scp", "scpi", "eurl", "selarl", "selas", "sa", "gie", "association", "sociétés",
    "directeur", "directrice", "général", "générale", "délégué", "déléguée", "président", "présidente",
    "gérant", "gérante", "co-gérant", "cogérant", "secrétaire", "trésorier", "mandataire", "représentant",
    "convenu", "convenue", "arrêté", "registre", "registre du commerce", "registre du commerce et des sociétés",
    # sigles courants (souvent dans les noms de fichiers)
    "fils", "fille", "filles", "frère", "frères", "soeurs", "sœurs", "associés", "cie",
    "holding", "holdings", "cdi", "cdd", "pv", "ag", "age", "ago", "agm", "ca", "rib", "avis", "bail", "kbis", "dpe", "edl", "cr",
    # vocabulaire des actes de sociétés (souvent écrit en CAPITALES dans les titres)
    "associé", "associée", "associés", "associées", "unique", "décision", "décisions", "collective",
    "gérance", "indivision", "usufruitier", "nu-propriétaire", "ordre", "jour", "feuille", "présence",
    "procès-verbal", "exposé", "préalable", "résolution", "résolutions", "convention", "conventions",
    "compte", "courant", "statuts", "capital", "siège", "social", "identification", "pouvoirs",
    "lot", "lots", "tantièmes", "tantième", "copropriété", "copropriétaire", "copropriétaires", "observations",
    "utilisateur", "déposé", "paraphe", "sous seing privé", "décret", "loi", "arrêté", "considérant", "vu",
}
# Vocabulaire comptable (plan comptable général, bilans, liasses) : jamais un nom (comptable.py)
from comptable import VOCABULAIRE as _VOCABULAIRE_COMPTABLE  # noqa: E402
FAUX_POSITIFS |= _VOCABULAIRE_COMPTABLE

def mots_vides():
    """Mots vides du français (liste de spaCy). Lue au premier besoin, sans charger toute la bibliothèque
    spaCy (plusieurs secondes) : l'ouverture de la fenêtre n'attend pas le modèle de langue."""
    global MOTS_VIDES
    if MOTS_VIDES is None:
        try:
            import importlib.util
            spec = importlib.util.find_spec("spacy")  # trouve le dossier sans exécuter spaCy
            fichier = Path(spec.origin).parent / "lang" / "fr" / "stop_words.py"
            espace = {}
            exec(compile(fichier.read_text(encoding="utf-8"), str(fichier), "exec"), espace)
            MOTS_VIDES = espace["STOP_WORDS"]
        except Exception:  # noqa: BLE001 — application installée : module compilé, import normal
            try:
                from spacy.lang.fr.stop_words import STOP_WORDS
                MOTS_VIDES = STOP_WORDS
            except ImportError:
                MOTS_VIDES = {"le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "à", "au", "aux",
                              "en", "tout"}
    return MOTS_VIDES


MOTS_VIDES = None


# Grandes villes : laissées quand l'option « masquer les villes et lieux » n'est pas cochée
VILLES = {
    "paris", "marseille", "lyon", "toulouse", "nice", "nantes", "montpellier", "strasbourg", "bordeaux", "lille",
    "rennes", "reims", "toulon", "saint-étienne", "le havre", "grenoble", "dijon", "angers", "nîmes",
    "villeurbanne", "clermont-ferrand", "aix-en-provence", "brest", "tours", "amiens", "limoges", "annecy",
    "perpignan", "boulogne-billancourt", "metz", "besançon", "orléans", "rouen", "mulhouse", "caen", "nancy",
    "argenteuil", "montreuil", "saint-denis", "roubaix", "tourcoing", "avignon", "poitiers", "pau",
    "la rochelle", "versailles", "nanterre", "créteil", "colmar", "bayonne", "biarritz", "anglet", "mérignac",
    "pessac", "talence", "bègles", "bruges", "le bouscat", "cenon", "lormont", "gradignan", "villenave-d'ornon",
    "blanquefort", "eysines", "le haillan", "libourne", "arcachon", "agen", "périgueux", "mont-de-marsan",
    "dax", "angoulême", "niort", "cognac", "lens", "sète", "laval", "tulle", "vienne", "valence", "chartres",
    "troyes", "rodez", "albi", "cahors", "auch", "tarbes", "lourdes", "foix", "bourges", "nevers", "vannes",
    "lorient", "quimper", "saint-malo", "cherbourg", "évreux", "beauvais", "calais", "dunkerque", "arras", "france", "gironde", "aquitaine", "nouvelle-aquitaine",
    "île-de-france", "europe",
}


_FAUX_SANS = None


CODE_LIASSE = re.compile(r"[A-H][A-Z]")  # codes de ligne des liasses fiscales (« AA », « BJ », « HN »…)


def faux_positif(texte):
    """Vrai si le texte n'est fait que de mots courants (donc pas un nom propre)."""
    global _FAUX_SANS
    if _FAUX_SANS is None:
        _FAUX_SANS = {sans_accents(x) for x in FAUX_POSITIFS} | {sans_accents(x) for x in mots_vides()}
    t = texte.lower().strip(" .,:;'’«»\"()[]-–")
    if len(t) < 2 or t in FAUX_POSITIFS or sans_accents(t) in _FAUX_SANS:
        return True
    mots = re.findall(r"[\wÀ-ÿ'’-]+", t)
    # sans tenir compte des accents : « associe » (nom de fichier) = « associé »
    return not mots or all(sans_accents(m) in _FAUX_SANS or len(m) < 2 or m.isdigit() for m in mots)


def valeur_normale(texte):
    """Forme comparable d'une valeur : sans accents, minuscules, espaces simples."""
    return re.sub(r"\s+", " ", sans_accents(texte).lower()).strip(" .,;:()«»\"'")


def chercher_valeur(texte, valeur):
    """Positions de « valeur » dans le texte (sans tenir compte des accents, de la casse ni des espaces)."""
    mots = sans_accents(valeur).split()
    if not mots:
        return []
    motif = r"\s+".join(re.escape(m) for m in mots)
    return [m.span() for m in re.finditer(rf"(?<!\w){motif}(?!\w)", sans_accents(texte), re.IGNORECASE)]


class _TableAccents(dict):
    """Caractère -> sa lettre sans accent (calculée une fois par caractère rencontré)."""

    def __missing__(self, code):
        import unicodedata
        lettre = unicodedata.normalize("NFD", chr(code))[0]
        self[code] = lettre
        return lettre


_SANS_ACCENTS = _TableAccents()


def sans_accents(texte):
    """Retire les accents en gardant exactement la même longueur de texte."""
    return texte if texte.isascii() else texte.translate(_SANS_ACCENTS)


def commence_maj(mot):
    return mot[:1].isupper()


# ---------------------------------------------------------------- moteur

class Anonymiseur:
    def __init__(self, utiliser_ia=True, inclure_org=True, table=None, masquer_salaires=False,
                 inclure_lieux=False):
        self.alertes = {}   # mot -> pages où il apparaît
        self.page = None
        self.stats = {}     # type -> nombre d'éléments masqués dans le fichier en cours
        self.originaux = {}  # "[PERSONNE_1]" -> « Jean DUPONT » (forme la plus complète rencontrée)
        self.couleurs = True          # bandes de couleur avec code (P1, S2…) ou noir classique
        self.lire_images = True       # PDF : lecture (OCR) du texte des images incorporées
        self.images_entieres = False  # PDF : masquer entièrement les images (signatures, tampons…)
        self.logos = True             # masquer les logos (petites images d'en-tête, signatures, tampons)
        self.configurer(inclure_org, masquer_salaires, inclure_lieux)
        self.charger_table(table or {})
        self.nlp = None
        if utiliser_ia:
            try:
                import spacy
                try:
                    self.nlp = spacy.load("fr_core_news_md", disable=["lemmatizer"])
                except OSError:
                    # Version installée : le modèle est livré dans le dossier de l'application
                    modeles = sorted(dossier_ressources().glob("fr_core_news_md/fr_core_news_md-*"))
                    if not modeles:
                        raise
                    self.nlp = spacy.load(modeles[-1], disable=["lemmatizer"])
                global _NLP
                _NLP = self.nlp
            except OSError:
                sys.exit("Modèle français introuvable. Dans un terminal, lancez : py -m spacy download fr_core_news_md")
    def configurer(self, inclure_org=True, masquer_salaires=False, inclure_lieux=False):
        """Change les options sans recharger le modèle d'IA."""
        self.regles = REGLES_PERSO + REGLES + ([REGLE_SALAIRE] if masquer_salaires else [])
        self.types_ia = dict(TYPES_IA)
        if not inclure_org:
            self.types_ia.pop("ORG")
        if not inclure_lieux:  # villes et lieux cités seuls : laissés (les adresses restent masquées)
            self.types_ia.pop("LOC")

    def mots_courants(self, toks):
        """Vrai si tous les mots (de 3 lettres et plus) sont des mots ordinaires du français."""
        if not hasattr(self, "_pos_cache"):
            self._pos_cache = {}
        mots = [t.lower_ for t in toks if t.is_alpha and len(t.text) >= 3]
        if not mots:
            return True
        for m in mots:
            if m not in self._pos_cache:
                connu = self.nlp.vocab[m].has_vector
                self._pos_cache[m] = connu and self.nlp(m)[0].pos_ not in ("PROPN", "X")
            if not self._pos_cache[m]:
                return False
        return True

    def compter(self, type_):
        self.stats[type_] = self.stats.get(type_, 0) + 1

    def charger_table(self, table, alias=None, onglets=None):
        self.table = dict(table)          # "TYPE|forme exacte normalisée" -> "[TYPE_n]" ou "[TYPE_nb]"
        self.alias = dict(alias or {})    # "PERSONNE|dubois" -> "[PERSONNE_1]" (nom seul d'une personne connue)
        self.onglets = dict(onglets or {})  # onglets Excel renommés : nouveau nom -> ancien
        self.compteurs = {}
        for etiquette in list(self.table.values()) + list(self.alias.values()):
            t, n = base_etiquette(etiquette).strip("[]").rsplit("_", 1)
            self.compteurs[t] = max(self.compteurs.get(t, 0), int(n))

    def _etiquette(self, type_, valeur, alias=True):
        norm = re.sub(r"\s+", " ", valeur).strip().lower()
        if type_ in TYPES_NUMEROS and len(re.sub(r"\D", "", norm)) >= 9:
            norm = re.sub(r"[^\da-z]", "", norm)  # même numéro, même étiquette, quelle que soit l'écriture
        propre = re.sub(r"\s+", " ", valeur).strip()
        # Clé exacte (majuscules comprises, pour remettre exactement la même écriture) ;
        # pour les numéros, seuls les chiffres comptent
        cle = f"{type_}|{norm}" if type_ in TYPES_NUMEROS else f"{type_}|{propre}"
        if cle in self.table:
            return self.table[cle]
        mots = valeur.split()
        dernier = mots[-1] if mots else ""
        # Nom de famille : le mot écrit en CAPITALES s'il y en a un seul (« FERRAND David Jacques »),
        # sinon le dernier mot (« Claire Dubois »)
        capitales = [m for m in mots if m.isupper() and sum(c.isalpha() for c in m) >= 2]
        if len(capitales) == 1 and len(mots) > 1:
            dernier = capitales[0].strip(",;.")
        # « Dubois » seul = même personne que « Claire Dubois » (seulement pour un vrai nom propre)
        alias_ok = (type_ == "PERSONNE" and len(dernier) >= 3 and commence_maj(dernier)
                    and not faux_positif(dernier))
        cle_alias = f"PERSONNE|{dernier.lower()}"
        # Même texte écrit autrement (« DUBOIS » / « Dubois ») : même personne
        base = next((e for k, e in self.table.items() if k.lower() == cle.lower()), None)
        if base is None and type_ in ("CP_VILLE", "ORGANISATION"):
            base = self.alias.get(f"{type_}|{propre.lower()}")
        if base is None and alias and alias_ok:
            base = self.alias.get(cle_alias) or next(
                (e for k, e in self.table.items() if k.lower() == cle_alias), None)
        if base:
            # Même personne, autre écriture : même numéro, avec une lettre (« [PERSONNE_1b] »),
            # pour pouvoir remettre exactement la bonne forme ensuite
            base = base_etiquette(base)
            prises = {e for e in list(self.table.values()) if base_etiquette(e) == base}
            for lettre in "bcdefghijklmnopqrstuvwxyz":
                etiq = base[:-1] + lettre + "]"
                if etiq not in prises:
                    break
        else:
            self.compteurs[type_] = self.compteurs.get(type_, 0) + 1
            etiq = f"[{type_}_{self.compteurs[type_]}]"
            if alias_ok and " " in norm:
                self.alias.setdefault(cle_alias, etiq)
        self.table[cle] = etiq
        self.originaux.setdefault(etiq, propre)  # forme exacte, pour la remise en clair
        if type_ == "CP_VILLE":
            # La ville d'une adresse masquée est aussi masquée seule ailleurs (« Fait à Saint-Palais-sur-Mer »),
            # sauf les grandes villes (Bordeaux, Paris…) qui n'identifient personne
            ville = re.sub(r"^\d{5}\s+|\s*\(\d{5}\)$", "", propre).strip()
            if len(ville) >= 3 and ville.lower() not in VILLES and not faux_positif(ville):
                self.alias.setdefault(f"CP_VILLE|{ville.lower()}", base_etiquette(etiq))
        elif type_ == "ORGANISATION":
            # Sigle distinctif d'une société (« QZR » de « QZR GROUP ») : masqué aussi quand il est seul
            for mot in re.findall(r"[A-Za-zÀ-ÿ0-9'’\-]{3,}", propre):
                if mot.isupper() and not faux_positif(mot) and not mot_du_dictionnaire(mot) \
                        and mot.lower() not in VILLES:
                    self.alias.setdefault(f"ORGANISATION|{mot.lower()}", base_etiquette(etiq))
        return etiq

    def etiquette_comme(self, base, valeur):
        """Rattache un texte à une donnée déjà masquée (« M. Dupont » = [PERSONNE_1]) : même numéro, avec une
        lettre ([PERSONNE_1c]) pour pouvoir remettre exactement cette écriture-là ensuite."""
        base = base_etiquette(base)
        type_ = base.strip("[]").rsplit("_", 1)[0]
        propre = re.sub(r"\s+", " ", valeur).strip()
        cle = f"{type_}|{propre}"
        if base_etiquette(self.table.get(cle, "")) == base:
            return self.table[cle]
        prises = {e for e in self.table.values() if base_etiquette(e) == base}
        etiq = base
        if base in prises or base in self.originaux:
            for lettre in "bcdefghijklmnopqrstuvwxyz":
                etiq = base[:-1] + lettre + "]"
                if etiq not in prises and etiq not in self.originaux:
                    break
        self.table[cle] = etiq
        self.originaux.setdefault(etiq, propre)
        return etiq

    def detecter(self, texte):
        zones = list(self.zones_modele(texte))  # (debut, fin, type)

        def libre(d, f):
            return all(f <= a or d >= b for a, b, _ in zones)

        self._suite_detection(texte, zones, libre)
        return sorted(zones)

    def zones_modele(self, texte, doc=None):
        """Règles (numéros, adresses…) et modèle de langue : ne dépendent que du texte et des options. Gardé en
        mémoire : une page relue (2e passage, document ajouté, export) ne repasse pas dans le modèle."""
        cache = self.__dict__.setdefault("_cache_modele", {})
        cle = (texte, id(self.regles), tuple(sorted(self.types_ia)), id(self.nlp))
        if cle in cache:
            return cache[cle]
        if len(cache) > 4000:
            cache.clear()
        zones = []

        def libre(d, f):
            return all(f <= a or d >= b for a, b, _ in zones)

        for type_, motif, valider in self.regles:
            for m in motif.finditer(texte):
                groupe = "v" if "v" in motif.groupindex else 0
                d, f = m.span(groupe)
                if valider is None:
                    valide = True
                elif getattr(valider, "contexte", False):  # contrôle qui regarde aussi le texte autour
                    valide = valider(m.group(groupe), texte, d, f)
                else:
                    valide = valider(m.group(groupe))
                if valide and libre(d, f):
                    zones.append((d, f, type_))

        if self.nlp and texte.strip():
            doc = doc if doc is not None else self.nlp(texte)

            def majuscules(tok):  # mot en capitales, ex. « VALORIS SANTE »
                return (tok.is_alpha and len(tok.text) >= 2 and tok.text.isupper()
                        and not faux_positif(tok.text))

            for ent in doc.ents:
                type_ = self.types_ia.get(ent.label_)
                if not type_:
                    continue
                a, b = ent.start, ent.end
                if type_ in ("PERSONNE", "ORGANISATION"):
                    # Raisons sociales en capitales souvent coupées par le modèle : on les complète
                    while b < len(doc) and majuscules(doc[b]):
                        b += 1
                    while a > 0 and majuscules(doc[a - 1]):
                        a -= 1
                if type_ == "PERSONNE":
                    # Prénom renvoyé à la ligne suivante (« TROMBERT Arthur ⏎ Florian »)
                    for _ in range(2):
                        j = b
                        while j < len(doc) and doc[j].is_space:
                            j += 1
                        if (j < len(doc) and doc[j].text.istitle() and doc[j].pos_ == "PROPN"
                                and doc[j].ent_type_ not in ("ORG", "LOC") and not faux_positif(doc[j].text)):
                            b = j + 1
                        else:
                            break
                toks = list(doc[a:b])
                # On retire les civilités et les mots en minuscules au bord (« des », « travaux »…)
                while toks and (toks[0].lower_.rstrip(".") + "." in CIVILITES or toks[0].lower_ in CIVILITES
                                or not (commence_maj(toks[0].text) or toks[0].text[:1].isdigit())):
                    toks.pop(0)
                while toks and not (commence_maj(toks[-1].text) or toks[-1].text[:1].isdigit()):
                    toks.pop()
                # … et les mots courants / numéros au bord (« Lot 53 - Dubois » -> « Dubois »)
                while len(toks) > 1 and (faux_positif(toks[0].text) or CODE_LIASSE.fullmatch(toks[0].text)):
                    toks.pop(0)
                while len(toks) > 1 and (faux_positif(toks[-1].text) or CODE_LIASSE.fullmatch(toks[-1].text)):
                    toks.pop()
                if not toks:
                    continue
                extrait_brut = texte[toks[0].idx:toks[-1].idx + len(toks[-1].text)]
                # Une date (« 1er novembre », « 4 janvier 2027 ») n'est ni une personne ni une société
                if re.fullmatch(r"(?i)\d{1,2}(?:er)?\s+(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|"
                                r"septembre|octobre|novembre|d[ée]cembre)(?:\s+\d{4})?", extrait_brut.strip()):
                    continue
                # Trop court pour être un nom (souvent des restes d'OCR de formulaires : « LU », « NS »…)
                if sum(c.isalpha() for c in extrait_brut) < 3 or (len(toks) == 1 and len(toks[0].text) <= 3):
                    continue
                if "LOC" not in self.types_ia and extrait_brut.lower() in VILLES:
                    continue
                # « NEUROLOGUE », « RÉSULTAT », « Participation des salariés… » : des mots du dictionnaire,
                # pas un nom de société — sauf s'ils suivent « société », « SCI », « cabinet »…
                if type_ in ("ORGANISATION", "LIEU") and self.mots_courants(toks):
                    avant = " ".join(t.lower_ for t in doc[max(0, toks[0].i - 4):toks[0].i])
                    if not re.search(r"soci[ée]t[ée]|\bsci\b|\bsarl\b|\bsas\b|\bscm\b|\bscpi?\b|cabinet|"
                                     r"entreprise|d[ée]nomm[ée]e|d[ée]nomination|raison sociale|groupe|"
                                     r"association|enseigne", avant):
                        continue
                # Un mot seul qui est un verbe, un adjectif… en début de phrase n'est pas un nom
                if len(toks) == 1 and (toks[0].pos_ in {"VERB", "AUX", "ADJ", "ADV", "ADP", "DET", "PRON",
                                                        "CCONJ", "SCONJ", "NUM"}
                                       or (toks[0].pos_ == "NOUN" and not toks[0].text.isupper())):
                    continue
                debut, fin = toks[0].idx, toks[-1].idx + len(toks[-1].text)
                if faux_positif(texte[debut:fin]):
                    continue
                if libre(debut, fin):
                    zones.append((debut, fin, type_))
        cache[cle] = tuple(zones)
        return cache[cle]

    def _suite_detection(self, texte, zones, libre):
        # Les noms déjà repérés (ailleurs dans le document ou le lot) sont masqués partout,
        # y compris écrits sans accents ou en capitales (« SANTÉ » / « Santé » / « SANTE »)
        plat = sans_accents(texte)
        alias = getattr(self, "alias", {})
        etat = (id(self.table), len(self.table), id(alias), len(alias))  # la table ne fait que grandir
        if getattr(self, "_connus", (None,))[0] != etat:
            connus = sorted({tuple(k.split("|", 1)[::-1]) for k in list(self.table) + list(alias)
                             if k.split("|", 1)[0] in ("PERSONNE", "ORGANISATION", "LIEU", "CP_VILLE")},
                            key=lambda x: (-len(x[0]), x[0], x[1]))  # ordre fixe : même résultat à chaque fois
            numeros = []
            for cle in list(self.table):
                type_, valeur = cle.split("|", 1)
                chiffres = re.sub(r"\D", "", valeur)
                if type_ in TYPES_NUMEROS and len(chiffres) >= 9:
                    numeros.append((type_, chiffres))
            self._connus = (etat, connus, numeros)
        _, connus, numeros = self._connus
        plat_bas = plat.lower()
        motifs = self.__dict__.setdefault("_motifs_connus", {})
        for valeur, type_ in connus:
            if valeur not in motifs:
                if len(valeur) < 3 or faux_positif(valeur) or not sans_accents(valeur).split():
                    motifs[valeur] = None
                else:
                    mots = sans_accents(valeur).split()
                    motif = r"\s+".join(re.escape(m) for m in mots)
                    motifs[valeur] = (mots[0].lower(), re.compile(rf"(?<![\w]){motif}(?![\w])", re.IGNORECASE))
            if motifs[valeur] is None or motifs[valeur][0] not in plat_bas:  # absent de la page : rien à chercher
                continue
            for m in motifs[valeur][1].finditer(plat):
                # On ne reprend que les occurrences écrites comme un nom propre (majuscule initiale) ;
                # un sigle de 3 lettres (« QZR ») seulement s'il est écrit en capitales
                if len(valeur) == 3 and not texte[m.start():m.end()].isupper():
                    continue
                if commence_maj(texte[m.start()]) and libre(m.start(), m.end()):
                    zones.append((m.start(), m.end(), type_))

        # Numéros déjà repérés (SIRET, IBAN, téléphone…) : retrouvés quelle que soit leur mise en forme
        chiffres_page = re.sub(r"\D", "", texte)
        motifs_numeros = self.__dict__.setdefault("_motifs_numeros", {})
        for type_, chiffres in numeros:
            if chiffres not in chiffres_page:  # tri rapide : ces chiffres ne se suivent nulle part sur la page
                continue
            if chiffres not in motifs_numeros:
                motif = r"[\s|.\-]{0,4}".join(chiffres)
                motifs_numeros[chiffres] = re.compile(rf"(?<!\d){motif}(?!\d)")
            for m in motifs_numeros[chiffres].finditer(texte):
                if libre(m.start(), m.end()):
                    zones.append((m.start(), m.end(), type_))

        # Corrections de la relecture : textes à masquer partout (ajoutés à la main)…
        for valeur, type_ in getattr(self, "forces", ()):
            for d, f in chercher_valeur(texte, valeur):
                if libre(d, f):
                    zones.append((d, f, type_))
        # … et données laissées visibles (jamais masquées dans ce document)
        if getattr(self, "exclus", None):
            zones[:] = [z for z in zones if valeur_normale(texte[z[0]:z[1]]) not in self.exclus]

        # Alertes « données sensibles » (hors passages déjà masqués, ex. « VALORIS SANTÉ »)
        for m in ALERTES.finditer(texte):
            if libre(m.start(), m.end()):
                pages = self.alertes.setdefault(re.sub(r"\s+", " ", m.group().lower()), set())
                if self.page:
                    pages.add(self.page)

    def anonymiser(self, texte):
        zones = self.detecter(texte)
        morceaux, pos = [], 0
        for d, f, type_ in zones:
            morceaux.append(texte[pos:d])
            morceaux.append(self._etiquette(type_, texte[d:f]))
            self.compter(type_)
            pos = f
        morceaux.append(texte[pos:])
        return "".join(morceaux), len(zones)


# ---------------------------------------------------------------- formats

def traiter_txt(chemin, anon, sortie):
    texte = chemin.read_text(encoding="utf-8", errors="replace")
    resultat, n = anon.anonymiser(texte)
    sortie.write_text(resultat, encoding="utf-8")
    return n


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

PARTIES_WORD = ("document.main", "header", "footer", "footnotes", "endnotes", "comments", "document.glossary")


def anonymiser_segments(elements, anon):
    """Anonymise un texte réparti sur plusieurs segments Word (gras, liens, champs…)
    en ne touchant qu'aux caractères masqués : la mise en forme du reste est conservée."""
    textes = [e.text or "" for e in elements]
    texte = "".join(textes)
    if not texte.strip():
        return 0
    zones = anon.detecter(texte)
    if not zones:
        return 0
    remplacer_segments(elements, [(d, f, anon._etiquette(t, texte[d:f])) for d, f, t in zones])
    for _, _, t in zones:
        anon.compter(t)
    return len(zones)


def remplacer_segments(elements, remplacements):
    """Remplace des passages (début, fin, nouveau texte) dans un texte réparti sur plusieurs
    éléments XML, sans toucher au reste : la mise en forme est conservée."""
    textes = [e.text or "" for e in elements]
    texte = "".join(textes)
    nouveaux = {d: n for d, f, n in remplacements}
    masque = [False] * len(texte)
    for d, f, _ in remplacements:
        for i in range(d, f):
            masque[i] = True
    pos = 0
    for e, t in zip(elements, textes):
        morceaux = []
        for i in range(pos, pos + len(t)):
            if i in nouveaux:
                morceaux.append(nouveaux[i])
            if not masque[i]:
                morceaux.append(texte[i])
        nouveau = "".join(morceaux)
        if nouveau != t:
            e.text = nouveau
            if nouveau != nouveau.strip() and etree_qname(e).namespace:
                e.set(XML_SPACE, "preserve")
        pos += len(t)


def etree_qname(e):
    from lxml import etree
    return etree.QName(e)


def paragraphes_xml(racine):
    """Pour chaque paragraphe (y compris tableaux, zones de texte, en-têtes) : ses segments de texte."""
    for p in racine.iter(W + "p"):
        segments = []
        for t in p.iter(W + "t"):
            parent = t.getparent()
            while parent is not None and parent.tag != W + "p":
                parent = parent.getparent()
            if parent is p:  # pas le texte d'une zone de texte imbriquée
                segments.append(t)
        if segments:
            yield segments


def traiter_docx(chemin, anon, sortie):
    """Word : textes, tableaux, en-têtes/pieds, notes, commentaires, liens, révisions et propriétés."""
    import docx
    from lxml import etree
    doc = docx.Document(str(chemin))

    racines = []  # (partie, racine XML, partie à réécrire ?)
    for partie in doc.part.package.iter_parts():
        if not any(k in partie.content_type for k in PARTIES_WORD):
            continue
        if hasattr(partie, "_element"):
            racines.append((partie, partie._element, False))
        else:
            racines.append((partie, etree.fromstring(partie.blob), True))

    # 1er passage : repérer tous les noms du document avant de remplacer
    for _, racine, _ in racines:
        for segments in paragraphes_xml(racine):
            texte = "".join(e.text or "" for e in segments)
            for d, f, type_ in anon.detecter(texte):
                anon._etiquette(type_, texte[d:f])

    total = 0
    for partie, racine, reecrire in racines:
        for segments in paragraphes_xml(racine):
            total += anonymiser_segments(segments, anon)
        # Texte supprimé en mode révision et codes de champs (ex. liens « mailto: »)
        for balise in ("delText", "instrText"):
            for e in racine.iter(W + balise):
                total += anonymiser_segments([e], anon)
        # Auteurs des commentaires et des révisions
        for e in racine.iter():
            if e.get(W + "author") is not None:
                e.set(W + "author", "Anonyme")
            if e.get(W + "initials") is not None:
                e.set(W + "initials", "A")
        if reecrire:
            partie._blob = etree.tostring(racine, xml_declaration=True, encoding="UTF-8", standalone=True)
        # Cibles des liens (adresses e-mail, etc.)
        for rel in partie.rels.values():
            if rel.is_external:
                rel._target = anon.anonymiser(rel._target)[0]

    # Propriétés du fichier (auteur, dernier modificateur, société…)
    props = doc.core_properties
    props.author = props.last_modified_by = props.comments = props.keywords = ""
    props.title = anon.anonymiser(props.title or "")[0]
    props.subject = anon.anonymiser(props.subject or "")[0]
    for partie in doc.part.package.iter_parts():
        if "extended-properties" in partie.content_type:
            racine = etree.fromstring(partie.blob)
            for e in racine.iter():
                if etree.QName(e).localname in ("Company", "Manager"):
                    e.text = ""
            partie._blob = etree.tostring(racine, xml_declaration=True, encoding="UTF-8", standalone=True)
    doc.save(str(sortie))
    # Ce que python-docx ne voit pas : aperçu, propriétés personnalisées, images, personnes, glossaire…
    paquet = PaquetOffice(sortie)
    total += nettoyer_profond(paquet, anon)
    paquet.enregistrer(sortie)
    return total


ANCIENS_FORMATS = {  # ancien format -> (application Office, code « enregistrer sous », nouveau format)
    ".doc": ("Word.Application", 16, ".docx"),
    ".xls": ("Excel.Application", 51, ".xlsx"),
    ".ppt": ("PowerPoint.Application", 24, ".pptx"),
}


def convertir_ancien_format(chemin):
    """.doc / .xls / .ppt -> format récent temporaire, via Office (ou LibreOffice) installé sur le PC."""
    import shutil
    import subprocess
    import tempfile
    appli, code, ext = ANCIENS_FORMATS[chemin.suffix.lower()]
    dossier = Path(tempfile.mkdtemp())
    cible = dossier / (chemin.stem + ext)
    source = str(chemin.resolve())
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        office = win32com.client.DispatchEx(appli)
        try:
            office.DisplayAlerts = 0 if appli != "PowerPoint.Application" else 1
            if appli == "Word.Application":
                office.Visible = False
                d = office.Documents.Open(source, ReadOnly=True, AddToRecentFiles=False)
                d.SaveAs2(str(cible), FileFormat=code)
            elif appli == "Excel.Application":
                office.Visible = False
                d = office.Workbooks.Open(source, ReadOnly=True, AddToMru=False)
                d.SaveAs(str(cible), FileFormat=code)
            else:
                d = office.Presentations.Open(source, ReadOnly=True, Untitled=False, WithWindow=False)
                d.SaveAs(str(cible), code)
            d.Close() if appli == "PowerPoint.Application" else d.Close(False)
        finally:
            office.Quit()
            pythoncom.CoUninitialize()
    except Exception:
        lo = shutil.which("soffice") or next(
            (c for c in (r"C:\Program Files\LibreOffice\program\soffice.exe",
                         r"C:\Program Files (x86)\LibreOffice\program\soffice.exe") if Path(c).exists()), None)
        if lo:
            subprocess.run([lo, "--headless", "--convert-to", ext[1:], "--outdir", str(dossier), str(chemin)],
                           capture_output=True, timeout=300,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not cible.exists():
        raise ValueError(f"{chemin.name} : ancien format {chemin.suffix} impossible à convertir ici. "
                         f"Ouvrez-le dans Office, « Enregistrer sous » au format {ext}, puis déposez ce fichier.")
    return cible


def traiter_ancien_format(chemin, anon, sortie):
    import shutil
    temporaire = convertir_ancien_format(chemin)
    fonction = {".docx": traiter_docx, ".xlsx": traiter_xlsx, ".pptx": traiter_pptx}[temporaire.suffix]
    try:
        return fonction(temporaire, anon, sortie)
    finally:
        shutil.rmtree(temporaire.parent, ignore_errors=True)


# ------------------------------------------------------------- PowerPoint et Excel
# Ces fichiers sont des archives ZIP de XML : on modifie directement le texte dans le XML,
# ce qui conserve la mise en page, les formules, les graphiques et la mise en forme.

NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
NS_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NS_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _segments_par(racine, balise_p, balise_t):
    """Comme paragraphes_xml, pour n'importe quel jeu de balises (DrawingML, Excel…)."""
    for p in racine.iter(balise_p):
        segments = []
        for t in p.iter(balise_t):
            parent = t.getparent()
            while parent is not None and parent.tag != balise_p:
                parent = parent.getparent()
            if parent is p:
                segments.append(t)
        if segments:
            yield segments


class PaquetOffice:
    """Lecture / réécriture d'un fichier Office (zip) en gardant tout ce qui n'est pas modifié."""

    def __init__(self, chemin):
        import zipfile
        with zipfile.ZipFile(chemin) as z:
            self.infos = z.infolist()
            self.contenu = {i.filename: z.read(i.filename) for i in self.infos}
        self.xml = {}

    def noms(self, motif):
        return [n for n in self.contenu if re.fullmatch(motif, n)]

    def lire(self, nom):
        from lxml import etree
        if nom not in self.xml:
            self.xml[nom] = etree.fromstring(self.contenu[nom])
        return self.xml[nom]

    def enregistrer(self, sortie):
        import zipfile
        from lxml import etree
        for nom, racine in self.xml.items():
            self.contenu[nom] = etree.tostring(racine, xml_declaration=True, encoding="UTF-8", standalone=True)
        with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as z:
            for info in self.infos:
                z.writestr(info, self.contenu[info.filename])


def _textes_communs(paquet, anon, groupes, total):
    """Deux passages sur des groupes de segments : repérage de tous les noms, puis remplacement."""
    for segments in groupes:
        texte = "".join(e.text or "" for e in segments)
        for d, f, type_ in anon.detecter(texte):
            anon._etiquette(type_, texte[d:f])
    for segments in groupes:
        total += anonymiser_segments(segments, anon)
    return total


def _nettoyer_commun(paquet, anon):
    """Propriétés du fichier, auteurs, liens externes (mailto…), fichiers incorporés."""
    from lxml import etree
    total = 0
    if "docProps/core.xml" in paquet.contenu:
        for e in paquet.lire("docProps/core.xml"):
            nom = etree.QName(e).localname
            if nom in ("creator", "lastModifiedBy", "keywords", "description"):
                e.text = ""
            elif nom in ("title", "subject") and e.text:
                e.text = anon.anonymiser(e.text)[0]
    if "docProps/app.xml" in paquet.contenu:
        for e in paquet.lire("docProps/app.xml").iter():
            if etree.QName(e).localname in ("Company", "Manager"):
                e.text = ""
    for nom in paquet.noms(r".*\.rels"):
        for rel in paquet.lire(nom):
            if rel.get("TargetMode") == "External" and rel.get("Target"):
                rel.set("Target", anon.anonymiser(rel.get("Target"))[0])
    # Auteurs des commentaires (anciens et nouveaux formats)
    for nom in paquet.noms(r"(ppt/(commentAuthors|authors)|xl/persons/person)\.xml"):
        for e in paquet.lire(nom).iter():
            for attr in ("name", "displayName", "initials", "userId"):
                if e.get(attr) is not None:
                    e.set(attr, "Anonyme" if attr != "initials" else "A")
    # Classeurs et documents Word incorporés (ex. données source des graphiques)
    import tempfile
    for nom in paquet.noms(r".*/embeddings/[^/]+\.(xlsx|xlsm|docx|pptx)"):
        ext = Path(nom).suffix.lower()
        with tempfile.TemporaryDirectory() as dossier:
            entree, sortie = Path(dossier) / ("in" + ext), Path(dossier) / ("out" + ext)
            entree.write_bytes(paquet.contenu[nom])
            try:
                fonction = {".docx": traiter_docx, ".pptx": traiter_pptx}.get(ext, traiter_xlsx)
                total += fonction(entree, anon, sortie)
                paquet.contenu[nom] = sortie.read_bytes()
            except Exception as e:
                print(f"  ⚠ Fichier incorporé {Path(nom).name} non traité ({e}) : vérifiez-le.")
    autres = paquet.noms(r".*/embeddings/[^/]+\.bin")
    if autres:
        print(f"  ⚠ {len(autres)} objet(s) incorporé(s) d'ancien format non traité(s) : vérifiez-les.")
    if paquet.noms(r".*vbaProject\.bin"):
        print("  ⚠ Le fichier contient des macros (VBA) : leur code n'est pas anonymisé, vérifiez-les.")
    total += nettoyer_profond(paquet, anon)
    return total


TYPES_SANS_BALAYAGE = {"REMUNERATION", "IMAGE", "LOGO"}


def connus_du_lot(anon):
    """[(valeur, étiquette)] de toutes les données repérées dans le lot, pour le balayage final."""
    connus = {}
    for etiquette, valeur in anon.originaux.items():
        type_ = base_etiquette(etiquette).strip("[]").rsplit("_", 1)[0]
        valeur = re.sub(r"\s+", " ", valeur or "").strip()
        if (type_ in TYPES_SANS_BALAYAGE or len(valeur) < 4 or faux_positif(valeur)
                or valeur.lower() in VILLES or not re.search(r"[A-Za-zÀ-ÿ]{2}|\d{6}", valeur)):
            continue
        connus.setdefault(valeur, etiquette)
    for cle, etiquette in getattr(anon, "alias", {}).items():
        type_, valeur = cle.split("|", 1)
        if len(valeur) >= 4 and not faux_positif(valeur) and valeur not in VILLES:
            connus.setdefault(valeur, base_etiquette(etiquette))
    return sorted(connus.items())


def caviarder_medias(paquet, anon):
    """Images incorporées (captures d'écran, scans collés, photos) : lues par OCR et caviardées."""
    if not getattr(anon, "lire_images", True) or not tesseract_dispo():
        return 0
    import io
    from PIL import Image
    total, images = 0, 0
    for nom in paquet.noms(r"(word|ppt|xl)/media/[^/]+\.(png|jpe?g|bmp|gif|tiff?)"):
        if nom in getattr(paquet, "logos_biffes", set()):
            continue
        try:
            with Image.open(io.BytesIO(paquet.contenu[nom])) as img:
                if img.width < 150 or img.height < 40:
                    continue  # icône, puce, filet
                format_ = img.format if img.format in ("PNG", "JPEG", "BMP", "GIF", "TIFF") else "PNG"
                image = img.convert("RGB")
            images += 1
            rects, _, n = zones_a_noircir(mots_ocr(image), anon)
            if not n:
                continue
            image = noircir_image(image, rects, anon=anon)
            tampon = io.BytesIO()
            image.save(tampon, format=format_, **({"quality": 90} if format_ == "JPEG" else {}))
            paquet.contenu[nom] = tampon.getvalue()
            total += n
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ Image {Path(nom).name} non lue ({e}) : vérifiez-la.")
    if images:
        print(f"  ℹ {images} image(s) du document lue(s) par OCR"
              + (f" : {total} donnée(s) masquée(s) dedans." if total else ", rien à masquer."))
    return total


def nettoyer_profond(paquet, anon):
    """Images, métadonnées cachées, puis balayage final et contrôle (voir metadonnees.py)."""
    import metadonnees
    total = 0
    if getattr(anon, "logos", True):
        n = metadonnees.biffer_logos(paquet)
        if n:
            for _ in range(n):
                anon.compter("LOGO")
            print(f"  ℹ {n} logo(s) / signature(s) masqué(s) (en-têtes, pieds de page, petites images).")
        total += n
    total += caviarder_medias(paquet, anon)
    n, restes = metadonnees.nettoyer_paquet(paquet, lambda t: anon.anonymiser(t)[0], connus_du_lot(anon))
    if n:
        print(f"  ℹ Métadonnées et zones cachées : {n} élément(s) nettoyé(s) (propriétés, auteurs, aperçu, "
              "images, liens…).")
    if restes:
        print(f"  ⚠ CONTRÔLE : {len(restes)} donnée(s) encore présente(s) dans le fichier, à vérifier :")
        for valeur, parties in list(restes.items())[:8]:
            print(f"     « {valeur} » dans {', '.join(parties[:3])}")
    return total


def _graphiques(paquet, anon, prefixe):
    """Libellés texte des graphiques (les valeurs numériques sont laissées)."""
    groupes = []
    for nom in paquet.noms(prefixe + r"charts/chart[^/]*\.xml"):
        racine = paquet.lire(nom)
        groupes += list(_segments_par(racine, NS_A + "p", NS_A + "t"))
        for cache in racine.iter(NS_C + "strCache"):
            groupes += [[v] for v in cache.iter(NS_C + "v")]
    return groupes


def traiter_pptx(chemin, anon, sortie):
    """PowerPoint : diapositives, notes, masques, tableaux, SmartArt, graphiques, commentaires."""
    paquet = PaquetOffice(chemin)
    groupes = []
    for nom in paquet.noms(r"ppt/(slides|notesSlides|slideLayouts|slideMasters|notesMasters|handoutMasters|"
                           r"diagrams|comments)/[^/]+\.xml"):
        racine = paquet.lire(nom)
        groupes += list(_segments_par(racine, NS_A + "p", NS_A + "t"))
        groupes += [[e] for e in racine.iter()  # anciens commentaires (<p:text>)
                    if isinstance(e.tag, str) and e.tag.endswith("}text") and e.text]
    groupes += _graphiques(paquet, anon, "ppt/")
    total = _textes_communs(paquet, anon, groupes, 0)
    total += _nettoyer_commun(paquet, anon)
    images = len(paquet.noms(r"ppt/media/[^/]+\.(emf|wmf)"))
    if images:
        print(f"  ℹ {images} dessin(s) vectoriel(s) (EMF/WMF) dans la présentation : leur contenu n'est pas lu, "
              "vérifiez-les.")
    paquet.enregistrer(sortie)
    return total


# En-têtes de colonnes Excel dont TOUTES les valeurs sont des données personnelles
COLONNES = [
    (r"raison sociale|soci[ée]t[ée]|entreprise|employeur|d[ée]nomination", "ORGANISATION"),
    (r"nom|pr[ée]nom|name|client|locataire|bailleur|propri[ée]taire|salari[ée]|contact|interlocuteur|"
     r"signataire|associ[ée]|g[ée]rant|patient|b[ée]n[ée]ficiaire|titulaire|destinataire|copropri[ée]taire|"
     r"collaborateur|employ[ée]|candidat|adh[ée]rent|garant|caution", "PERSONNE"),
    (r"e-?mail|courriel|mail", "EMAIL"),
    (r"t[ée]l[ée]?phone|t[ée]l\b|portable|mobile|phone|fax|gsm", "TELEPHONE"),
    (r"adresse|address|domicile|\brue\b|voie", "ADRESSE"),
    (r"code postal|\bcp\b|ville|commune|localit[ée]|city", "CP_VILLE"),
    (r"iban|\brib\b|\bbic\b|compte bancaire", "IBAN"),
    (r"siret|siren|\brcs\b|tva intra", "SIRET"),
    (r"s[ée]curit[ée] sociale|n° ?s[ée]cu|\bnir\b", "NIR"),
    (r"(date|lieu) de naissance|naissance|n[ée]e? le", "DATE_NAISSANCE"),
    (r"matricule|n° ?(salari[ée]|employ[ée])", "MATRICULE"),
    (r"immatriculation|plaque", "PIECE_IDENTITE"),
]
# … sauf si l'en-tête décrit autre chose qu'une personne (« Nom du produit », « Nom du lot »…)
COLONNES_EXCLUES = re.compile(r"produit|article|lot\b|bien|immeuble|fichier|compte(?! bancaire)|projet|poste|"
                              r"cat[ée]gorie|r[ée]f[ée]rence|libell[ée]|d[ée]signation|montant|total|nombre|"
                              r"\bnb\b|type|statut|date(?! de naissance)|banque|agence", re.IGNORECASE)


def type_colonne(entete):
    if not entete or len(entete) > 60:
        return None
    e = entete.lower()
    for motif, type_ in COLONNES:
        if re.search(motif, e):
            if type_ in ("PERSONNE", "ORGANISATION") and COLONNES_EXCLUES.search(e):
                return None
            return type_
    return None


def _ref_colonne(ref):
    return re.match(r"[A-Z]+", ref).group() if ref else ""


def _ref_ligne(ref):
    m = re.search(r"\d+", ref or "")
    return int(m.group()) if m else 0


def traiter_xlsx(chemin, anon, sortie):
    """Excel : cellules (colonnes « Nom », « Adresse »… entièrement masquées), commentaires,
    en-têtes/pieds de page, zones de texte, graphiques, noms d'onglets. Montants, dates et formules restent."""
    from lxml import etree
    paquet = PaquetOffice(chemin)
    partages = []  # textes partagés : liste de groupes de segments
    if "xl/sharedStrings.xml" in paquet.contenu:
        for si in paquet.lire("xl/sharedStrings.xml").iter(NS_X + "si"):
            partages.append([t for t in si.iter(NS_X + "t") if t.getparent().tag != NS_X + "rPh"])

    def texte_partage(i):
        return "".join(t.text or "" for t in partages[i]) if 0 <= i < len(partages) else ""

    def texte_cellule(c):
        t = c.get("t")
        if t == "s":
            v = c.find(NS_X + "v")
            return texte_partage(int(v.text)) if v is not None and v.text and v.text.isdigit() else ""
        if t == "inlineStr":
            return "".join(x.text or "" for x in c.iter(NS_X + "t"))
        v = c.find(NS_X + "v")
        return v.text if v is not None and v.text else ""

    total = 0
    feuilles = paquet.noms(r"xl/worksheets/sheet[^/]*\.xml")
    a_masquer = []  # (cellule, type) : cellules des colonnes de données personnelles
    for nom in feuilles:
        racine = paquet.lire(nom)
        lignes = list(racine.iter(NS_X + "row"))
        # Ligne d'en-têtes : la première (parmi les 15 premières) qui contient au moins 2 textes
        types_col, ligne_entete = {}, None
        for row in lignes[:15]:
            textes = {_ref_colonne(c.get("r")): texte_cellule(c) for c in row.iter(NS_X + "c")
                      if c.get("t") in ("s", "inlineStr")}
            trouves = {col: type_colonne(t) for col, t in textes.items() if type_colonne(t)}
            if len([t for t in textes.values() if t.strip()]) >= 2 and trouves:
                types_col, ligne_entete = trouves, _ref_ligne(row.get("r"))
                break
        if not types_col:
            continue
        for row in lignes:
            if _ref_ligne(row.get("r")) <= ligne_entete:
                continue
            for c in row.iter(NS_X + "c"):
                type_ = types_col.get(_ref_colonne(c.get("r")))
                valeur = texte_cellule(c).strip()
                if type_ and valeur and c.find(NS_X + "f") is None:
                    a_masquer.append((c, type_, valeur))

    # Colonnes de données personnelles : la valeur entière est remplacée, même un simple numéro
    exclus = getattr(anon, "exclus", None) or set()
    for c, type_, valeur in a_masquer:
        if valeur_normale(valeur) in exclus:
            continue
        etiquette = anon._etiquette(type_, valeur)
        anon.compter(type_)
        if type_ in ("PERSONNE", "ORGANISATION") and " " in valeur:
            for mot in valeur.split():  # « Dupont » seul sera aussi reconnu ailleurs
                if len(mot) >= 3 and commence_maj(mot) and not faux_positif(mot):
                    anon.alias.setdefault(f"{type_}|{mot.lower()}", etiquette)
        if c.get("t") == "s":
            for i, t in enumerate(partages[int(c.find(NS_X + "v").text)]):
                t.text = etiquette if i == 0 else ""
        else:
            for x in list(c):
                c.remove(x)
            c.set("t", "inlineStr")
            is_ = etree.SubElement(c, NS_X + "is")
            etree.SubElement(is_, NS_X + "t").text = etiquette
        total += 1

    # Tout le reste du texte : détection habituelle (noms dans des phrases, numéros, adresses…)
    groupes = [g for g in partages if "".join(t.text or "" for t in g).strip()]
    for nom in feuilles:
        racine = paquet.lire(nom)
        for c in racine.iter(NS_X + "c"):
            if c.get("t") == "inlineStr":
                g = [t for t in c.iter(NS_X + "t")]
                if g and not any((t.text or "").startswith("[") and (t.text or "").endswith("]") for t in g):
                    groupes.append(g)
            elif c.get("t") == "str" and c.find(NS_X + "v") is not None:
                groupes.append([c.find(NS_X + "v")])  # résultat texte d'une formule
        for hf in racine.iter():
            if isinstance(hf.tag, str) and hf.tag.startswith(NS_X) and hf.tag.endswith(("Header", "Footer")) and hf.text:
                groupes.append([hf])
    for nom in paquet.noms(r"xl/comments[^/]*\.xml|xl/comments/[^/]+\.xml"):
        racine = paquet.lire(nom)
        for com in racine.iter(NS_X + "comment"):
            groupes.append([t for t in com.iter(NS_X + "t")])
        for auteur in racine.iter(NS_X + "author"):
            auteur.text = "Anonyme"
    for nom in paquet.noms(r"xl/threadedComments/[^/]+\.xml"):
        for e in paquet.lire(nom).iter():
            if isinstance(e.tag, str) and e.tag.endswith("}text") and e.text:
                groupes.append([e])
    for nom in paquet.noms(r"xl/drawings/[^/]+\.xml"):
        groupes += list(_segments_par(paquet.lire(nom), NS_A + "p", NS_A + "t"))
    groupes += _graphiques(paquet, anon, "xl/")
    total = _textes_communs(paquet, anon, [g for g in groupes if g], total)

    # Noms d'onglets (« Dupont Jean ») : renommés partout, y compris dans les formules
    if "xl/workbook.xml" in paquet.contenu:
        classeur = paquet.lire("xl/workbook.xml")
        renommes = {}
        for f in classeur.iter(NS_X + "sheet"):
            ancien = f.get("name")
            nouveau = anon.anonymiser(ancien)[0]
            if nouveau != ancien:
                # Un onglet qui contient une donnée personnelle prend entièrement le nom de l'étiquette
                nouveau = re.search(r"\[([^\]]+)\]", nouveau).group(1)[:31]
                while nouveau in renommes.values():
                    nouveau = nouveau[:29] + "_" + str(len(renommes))
                renommes[ancien] = nouveau
                anon.onglets[nouveau] = ancien
                f.set("name", nouveau)
        if renommes:
            def remplacer_refs(texte):
                for ancien, nouveau in renommes.items():
                    texte = texte.replace(f"'{ancien.replace(chr(39), chr(39) * 2)}'!", f"'{nouveau}'!")
                    texte = re.sub(rf"(?<![\w'.]){re.escape(ancien)}!", f"'{nouveau}'!", texte)
                return texte
            for nom in feuilles + paquet.noms(r"xl/charts/chart[^/]*\.xml") + ["xl/workbook.xml"]:
                for e in paquet.lire(nom).iter():
                    if isinstance(e.tag, str) and e.tag.split("}")[-1] in ("f", "definedName") and e.text:
                        e.text = remplacer_refs(e.text)
            if "docProps/app.xml" in paquet.contenu:
                for e in paquet.lire("docProps/app.xml").iter():
                    if isinstance(e.tag, str) and e.tag.endswith("}lpstr") and e.text in renommes:
                        e.text = renommes[e.text]
            total += len(renommes)
    # Les résultats calculés seront recalculés par Excel à l'ouverture
    if "xl/calcChain.xml" in paquet.contenu and "xl/workbook.xml" in paquet.contenu:
        for calc in paquet.lire("xl/workbook.xml").iter(NS_X + "calcPr"):
            calc.set("fullCalcOnLoad", "1")
    total += _nettoyer_commun(paquet, anon)
    paquet.enregistrer(sortie)
    return total


# ------------------------------------------------------------------ OCR

OCR_FORCE = False
_TESS = None


def tesseract():
    global _TESS
    if _TESS is None:
        try:
            import pytesseract
        except ImportError:
            sys.exit("OCR indisponible : lancez  pip install pytesseract pillow")
        # Windows : trouve Tesseract dans son dossier d'installation, pas besoin du PATH
        import os
        import shutil
        # Un seul fil de calcul par Tesseract : les pages sont lues en parallèle (un Tesseract par cœur) ;
        # sans cette limite, les fils internes de chaque Tesseract se gênent et tout ralentit énormément
        os.environ["OMP_THREAD_LIMIT"] = "1"
        # Tesseract livré avec l'application (version installée) : prioritaire, aucun droit admin requis
        embarque = dossier_ressources() / "tesseract"
        exe_embarque = embarque / ("tesseract.exe" if sys.platform == "win32" else "tesseract")
        if exe_embarque.exists():
            pytesseract.pytesseract.tesseract_cmd = str(exe_embarque)
            if (embarque / "tessdata" / "fra.traineddata").exists():
                os.environ["TESSDATA_PREFIX"] = str(embarque / "tessdata")
        elif not shutil.which("tesseract"):
            for dossier in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
                exe = os.path.join(dossier, "Tesseract-OCR", "tesseract.exe")
                if os.path.exists(exe):
                    pytesseract.pytesseract.tesseract_cmd = exe
                    break
        # Français placé dans le dossier de l'outil (tessdata\fra.traineddata) : aucun droit admin requis
        local = dossier_appli() / "tessdata"
        if not exe_embarque.exists() and (local / "fra.traineddata").exists():
            os.environ["TESSDATA_PREFIX"] = str(local)
        try:
            langues = pytesseract.get_languages(config="")
        except pytesseract.TesseractNotFoundError:
            sys.exit("Tesseract n'est pas installé sur cet ordinateur (voir les instructions d'installation).")
        langue = "fra" if "fra" in langues else "eng"
        if langue != "fra":
            print("  ⚠ Langue française de Tesseract absente : OCR en anglais, accents moins fiables.")
            print("    Pour l'ajouter : relancez Installer.bat (sans droits administrateur).")
        _TESS = (pytesseract, langue)
    return _TESS


# Pages de formulaires (impôts, Cerfa, RIB…) : on fait une 2e lecture « texte épars »,
# plus lente mais qui retrouve les chiffres écrits dans des cases (SIRET, IBAN…)
FORMULAIRE = re.compile(r"cerfa|N°\s?\d{4}\s?-|formulaire|impots\.gouv|finances\s+publiques|"
                        r"\bsi[rl1]e[tn]\b|\biban\b|\bRIB\b|\bBIC\b|r[ée]f[ée]rences?\s+bancaires", re.IGNORECASE)


def _ocr(image, psm, prefixe, confiance=False):
    pt, langue = tesseract()
    d = pt.image_to_data(image, lang=langue, config=f"--psm {psm}", output_type=pt.Output.DICT)
    mots = []
    for i, mot in enumerate(d["text"]):
        if mot.strip():
            x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
            mots.append((x, y, x + w, y + h, mot, (prefixe, d["block_num"][i], d["par_num"][i], d["line_num"][i]))
                        + ((float(d["conf"][i]),) if confiance else ()))
    return mots


def mots_ocr(image, source=None):
    """Mots lus par OCR avec leur position : [(x0, y0, x1, y1, mot, ligne)]. Les erreurs typiques de l'OCR
    (virgule lue comme un point, lettres confondues, accent perdu, nombre lu comme des lettres…) sont corrigées
    avec le vocabulaire français et l'image (ocr_fr) ; `source` : image d'origine d'un scan agrandi pour l'OCR."""
    gris = image.convert("L")
    lus = _ocr(gris, 3, "a", confiance=True)
    try:
        import ocr_fr
        detail = [dict(x0=m[0], y0=m[1], x1=m[2], y1=m[3], texte=m[4], ligne=m[5], conf=m[6]) for m in lus]
        ocr_fr.corriger(detail, gris, source)
        mots = [(d["x0"], d["y0"], d["x1"], d["y1"], d["texte"], d["ligne"]) for d in detail]
    except Exception:  # noqa: BLE001 - la lecture brute reste utilisable
        mots = [m[:6] for m in lus]
    if FORMULAIRE.search(" ".join(m[4] for m in mots)):
        def chevauche(m, n):
            return not (m[2] <= n[0] or n[2] <= m[0] or m[3] <= n[1] or n[3] <= m[1])
        en_plus = [m for m in _ocr(gris, 11, "b") if not any(chevauche(m, n) for n in mots)]
        mots += en_plus
    return mots


def mots_pdf(page):
    """Mots d'une page PDF numérique avec leur position."""
    return [(x0, y0, x1, y1, mot, (b, l)) for x0, y0, x1, y1, mot, b, l, _ in page.get_text("words")]


def assembler(mots):
    """Reconstitue le texte à partir des mots, en notant où se trouve chaque mot."""
    morceaux, positions, pos, ligne_prec = [], [], 0, None
    for mot in mots:
        if ligne_prec is not None:
            morceaux.append(" " if mot[5] == ligne_prec else "\n")
            pos += 1
        positions.append((pos, pos + len(mot[4])))
        morceaux.append(mot[4])
        pos += len(mot[4])
        ligne_prec = mot[5]
    return "".join(morceaux), positions


# Codes affichés sur les bandes : P3 = 3e personne, S1 = 1re société… (même code = même personne partout)
CODES = {"PERSONNE": "P", "ORGANISATION": "S", "LIEU": "L", "ADRESSE": "A", "CP_VILLE": "V", "EMAIL": "E",
         "TELEPHONE": "T", "IBAN": "B", "CARTE": "CB", "SIRET": "N", "SIREN": "NS", "NIR": "SS",
         "DATE_NAISSANCE": "DN", "LIEU_NAISSANCE": "LN", "NATIONALITE": "NA", "TVA": "TV", "REFERENCE": "R",
         "MATRICULE": "M", "PIECE_IDENTITE": "ID", "REMUNERATION": "€", "NUMERO_FISCAL": "F",
         "TELEDECLARANT": "TD", "IMAGE": "IMG", "LOGO": "LG", "ZONE": "Z", "AUTRE": "X"}
NOMS_TYPES = {"PERSONNE": "personnes", "ORGANISATION": "sociétés / organisations", "LIEU": "lieux",
              "ADRESSE": "adresses", "CP_VILLE": "codes postaux et villes", "EMAIL": "e-mails",
              "TELEPHONE": "téléphones", "IBAN": "IBAN", "CARTE": "cartes bancaires", "SIRET": "SIRET",
              "SIREN": "SIREN", "NIR": "n° de sécurité sociale", "DATE_NAISSANCE": "dates de naissance",
              "LIEU_NAISSANCE": "lieux de naissance", "NATIONALITE": "nationalités", "TVA": "n° de TVA",
              "REFERENCE": "références", "MATRICULE": "matricules", "PIECE_IDENTITE": "pièces d'identité",
              "REMUNERATION": "rémunérations", "NUMERO_FISCAL": "n° fiscaux", "TELEDECLARANT": "n° télédéclarant",
              "IMAGE": "images", "LOGO": "logos, signatures, tampons", "ZONE": "zones masquées à la main",
              "AUTRE": "autres données masquées à la main"}
PALETTE = [(31, 119, 180), (214, 39, 40), (44, 140, 44), (148, 103, 189), (140, 86, 75), (227, 119, 194),
           (0, 128, 128), (255, 127, 14), (57, 59, 121), (132, 60, 57), (99, 121, 57), (123, 65, 115),
           (188, 140, 0), (0, 90, 160), (170, 0, 90), (70, 70, 70)]


def base_etiquette(etiquette):
    """[PERSONNE_1b] -> [PERSONNE_1] (même personne, autre écriture)."""
    return re.sub(r"_(\d+)[a-z]\]$", r"_\1]", etiquette or "")


def code_de(etiquette):
    m = re.fullmatch(r"\[(.+)_(\d+)\]", base_etiquette(etiquette))
    return f"{CODES.get(m.group(1), m.group(1)[:2])}{m.group(2)}" if m else ""


def couleur_de(etiquette, anon):
    """Même étiquette = même couleur dans tout le document (noir si l'option couleurs est désactivée)."""
    import zlib
    if not getattr(anon, "couleurs", True):
        return (0, 0, 0)
    return PALETTE[zlib.crc32(base_etiquette(etiquette).encode()) % len(PALETTE)]


def texte_clair(couleur):
    r, g, b = couleur
    return (0, 0, 0) if 0.299 * r + 0.587 * g + 0.114 * b > 160 else (255, 255, 255)


def zones_a_noircir(mots, anon):
    """Détecte les données dans les mots et renvoie les bandes à poser : (x0, y0, x1, y1, étiquette).
    Les mots d'une même donnée sur une même ligne forment une seule bande."""
    texte, positions = assembler(mots)
    zones = anon.detecter(texte)
    rects, secrets = [], []
    for d, f, type_ in zones:
        etiquette = anon._etiquette(type_, texte[d:f])  # garde la trace dans la table de correspondances
        anon.compter(type_)
        if hasattr(anon, "utilisees"):
            anon.utilisees.add(base_etiquette(etiquette))
        secrets.append(texte[d:f])
        par_ligne = {}
        for mot, (a, b) in zip(mots, positions):
            if a < f and b > d:
                x0, y0, x1, y1 = mot[:4]  # mot entier (plus sûr que de couper au milieu d'un mot)
                r = par_ligne.get(mot[5])
                par_ligne[mot[5]] = (x0, y0, x1, y1) if r is None else (
                    min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1))
        rects += [(*r, etiquette) for r in par_ligne.values()]
    return rects, secrets, len(zones)


def mots_images(page):
    """Texte des images incorporées dans une page numérique (photos, tampons, captures…), lu par OCR."""
    import pymupdf
    from PIL import Image
    mots, lues = [], 0
    surface = page.rect.get_area() or 1
    for n, info in enumerate(page.get_image_info()):
        zone = pymupdf.Rect(info["bbox"]) & page.rect
        if zone.is_empty or zone.get_area() / surface < 0.01 or zone.width < 40 or zone.height < 15:
            continue  # trop petite (puce, logo minuscule)
        pix = page.get_pixmap(dpi=300, clip=zone, alpha=False)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        k = zone.width / pix.width
        lues += 1
        for x0, y0, x1, y1, mot, ligne in mots_ocr(image):
            mots.append((zone.x0 + x0 * k, zone.y0 + y0 * k, zone.x0 + x1 * k, zone.y0 + y1 * k, mot,
                         ("img", n) + tuple(ligne)))
    return mots, lues


def bandes_images(page, anon):
    """Option « masquer entièrement les images » : une bande par image incorporée (hors pages scannées)."""
    import pymupdf
    bandes = []
    surface = page.rect.get_area() or 1
    for info in page.get_image_info():
        zone = pymupdf.Rect(info["bbox"]) & page.rect
        if not zone.is_empty and zone.get_area() / surface >= 0.002:
            anon.compter("IMAGE")
            bandes.append((zone.x0, zone.y0, zone.x1, zone.y1, "[IMAGE_1]"))
    return bandes


def bandes_logos(page, anon):
    """Logos, signatures, tampons : petites images d'une page numérique (les grandes images, photos ou
    graphiques, restent visibles). Les logos dessinés en vectoriel ne sont pas des images : non détectés."""
    import pymupdf
    bandes = []
    largeur, hauteur = page.rect.width or 1, page.rect.height or 1
    surface = largeur * hauteur
    for info in page.get_image_info():
        zone = pymupdf.Rect(info["bbox"]) & page.rect
        if zone.is_empty:
            continue
        part = zone.get_area() / surface
        if 0.0015 <= part <= 0.10 and zone.width <= 0.5 * largeur and zone.height <= 0.25 * hauteur:
            anon.compter("LOGO")
            bandes.append((zone.x0, zone.y0, zone.x1, zone.y1, "[LOGO_1]"))
    return bandes


def page_legende(out, anon):
    """Dernière page du PDF : signification des codes et des couleurs (sans aucune donnée réelle)."""
    ordre = list(CODES)
    utilisees = sorted(getattr(anon, "utilisees", set()),
                       key=lambda e: (ordre.index(e.strip("[]").rsplit("_", 1)[0])
                                      if e.strip("[]").rsplit("_", 1)[0] in ordre else 99,
                                      int(re.sub(r"\D", "", e.rsplit("_", 1)[1]) or 0)))
    if not utilisees or not getattr(anon, "couleurs", True):
        return
    page = out.new_page(width=595, height=842)
    page.insert_text((50, 60), "Légende du caviardage", fontsize=16, fontname="helv")
    page.insert_text((50, 82), "Chaque donnée masquée porte un code. Le même code (et la même couleur) "
                               "désigne la même personne ou la même donnée", fontsize=9)
    page.insert_text((50, 94), "dans tout le document. Les valeurs réelles ne figurent pas dans ce fichier.",
                     fontsize=9)
    y, x = 120, 50
    par_type = {}
    for e in utilisees:
        par_type.setdefault(e.strip("[]").rsplit("_", 1)[0], []).append(e)
    for type_, etiquettes in par_type.items():
        if y > 800:
            page, y = out.new_page(width=595, height=842), 60
        page.insert_text((50, y), f"Code {CODES.get(type_, type_[:2])} : {NOMS_TYPES.get(type_, type_.lower())}",
                         fontsize=10, fontname="hebo")
        y += 16
        x = 60
        for e in etiquettes:
            if x > 520:
                x, y = 60, y + 20
            if y > 810:
                page, y = out.new_page(width=595, height=842), 60
            c = couleur_de(e, anon)
            page.draw_rect((x, y - 11, x + 44, y + 4), color=None, fill=tuple(v / 255 for v in c))
            page.insert_text((x + 5, y), code_de(e), fontsize=9, fontname="hebo",
                             color=tuple(v / 255 for v in texte_clair(c)))
            x += 52
        y += 28


def tesseract_dispo():
    try:
        tesseract()
        return True
    except SystemExit:
        return False


def grande_image(page):
    """Plus grande image de la page et part de la page qu'elle couvre."""
    import pymupdf
    surface = page.rect.get_area() or 1
    meilleure, part = None, 0.0
    for info in page.get_image_info():
        zone = pymupdf.Rect(info["bbox"]) & page.rect
        if zone.get_area() / surface > part:
            meilleure, part = zone, zone.get_area() / surface
    return meilleure, part


def page_scannee(page):
    """Une page est traitée comme un scan si une image en couvre la majeure partie,
    même si du texte a été ajouté par-dessus (en-têtes de plateforme, couche OCR…)."""
    if OCR_FORCE or len(page.get_text().strip()) < 30:
        return True
    return grande_image(page)[1] >= 0.5


def mots_couche_texte(page, image):
    """Mots de la couche texte existante, ramenés aux coordonnées de l'image rendue."""
    k = image.width / page.rect.width
    return [(x0 * k, y0 * k, x1 * k, y1 * k, mot, ligne) for x0, y0, x1, y1, mot, ligne in mots_pdf(page)]


def couche_texte_utilisable(page):
    """Vrai si la couche texte couvre vraiment le contenu scanné (et pas juste un en-tête)."""
    zone, _ = grande_image(page)
    if zone is None:
        return False
    dedans = [m for m in mots_pdf(page) if zone.contains(((m[0] + m[2]) / 2, (m[1] + m[3]) / 2))]
    return len(dedans) >= 15


def rendu(page, dpi=300):
    from PIL import Image
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


_POLICES = {}


def _police(taille):
    from PIL import ImageFont
    if taille not in _POLICES:
        police = None
        for nom in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
            try:
                police = ImageFont.truetype(nom, taille)
                break
            except OSError:
                pass
        if police is None:
            try:
                police = ImageFont.load_default(size=taille)
            except TypeError:
                police = ImageFont.load_default()
        _POLICES[taille] = police
    return _POLICES[taille]


def noircir_image(image, rects, marge=4, anon=None):
    """Pose les bandes (colorées avec leur code, ou noires) sur une image de page."""
    from PIL import ImageDraw
    dessin = ImageDraw.Draw(image)
    for r in rects:
        x0, y0, x1, y1 = r[:4]
        etiquette = r[4] if len(r) > 4 else ""
        couleur = couleur_de(etiquette, anon) if anon is not None and etiquette else (0, 0, 0)
        boite = (x0 - marge, y0 - marge, x1 + marge, y1 + marge)
        dessin.rectangle(boite, fill=couleur)
        code = code_de(etiquette) if couleur != (0, 0, 0) else ""
        h, w = boite[3] - boite[1], boite[2] - boite[0]
        taille = int(min(h * 0.75, w / max(len(code), 1) / 0.62, 60))
        if code and taille >= 10:
            dessin.text(((boite[0] + boite[2]) / 2, (boite[1] + boite[3]) / 2), code, fill=texte_clair(couleur),
                        font=_police(taille), anchor="mm")
    return image


def ouvrir_pdf(chemin, reparer=False):
    try:
        import pymupdf
    except ImportError:
        sys.exit("Lancez  pip install pymupdf  pour traiter les PDF.")
    pymupdf.TOOLS.mupdf_display_errors(False)
    doc = pymupdf.open(str(chemin))
    if reparer:  # réécriture complète du PDF pour réparer sa table interne (xref)
        try:
            doc = pymupdf.open("pdf", doc.tobytes(garbage=3, clean=True))
        except Exception:
            pass
    return pymupdf, doc


def rendu_sur(page):
    try:
        return rendu(page)
    except Exception:
        return None


def mots_couche_texte_sur(page, image):
    try:
        return mots_couche_texte(page, image)
    except Exception:
        return []


def grande_image_sur(page):
    try:
        return grande_image(page)[0]
    except Exception:
        return None


def couche_texte_utilisable_sur(page):
    try:
        return couche_texte_utilisable(page)
    except Exception:
        return False


def dessiner_bandes(page, bandes, anon):
    """Bandes de couleur et leur code (P1, S2…) centré, dessinées en une seule fois sur la page."""
    if not bandes:
        return
    import pymupdf
    forme = page.new_shape()
    textes = []
    for zone, etiquette in bandes:
        couleur = couleur_de(etiquette, anon)
        forme.draw_rect(zone)
        forme.finish(color=None, fill=tuple(v / 255 for v in couleur), width=0)
        code = code_de(etiquette) if couleur != (0, 0, 0) else ""
        taille = min(zone.height * 0.72, 9, zone.width / max(len(code), 1) / 0.6)
        if code and taille >= 3.5:
            largeur = pymupdf.get_text_length(code, fontname="helv", fontsize=taille)
            textes.append((pymupdf.Point(zone.x0 + (zone.width - largeur) / 2,
                                         zone.y0 + (zone.height + taille * 0.7) / 2),
                           code, taille, tuple(v / 255 for v in texte_clair(couleur))))
    for point, code, taille, encre in textes:
        forme.insert_text(point, code, fontname="helv", fontsize=taille, color=encre)
    forme.commit()


def _lisible(texte, valeur, bas=None):
    """Vrai si la valeur se lit dans le texte (sans accents, sans tenir compte des espaces ni de la casse,
    écrite comme un nom propre). bas : le texte en minuscules, s'il est déjà calculé."""
    mots = sans_accents(valeur).split()
    if not mots or mots[0].lower() not in (bas if bas is not None else texte.lower()):  # absent de la page
        return False
    motif = r"\s+".join(re.escape(m) for m in mots)
    return any(not m.group()[:1].isalpha() or m.group()[:1].isupper()  # même règle que le masquage
               for m in re.finditer(rf"(?<!\w){motif}(?!\w)", texte, re.IGNORECASE))


def encore_lisible(page, valeurs):
    """Vrai si l'une des valeurs masquées se lit encore dans le texte de la page."""
    texte = sans_accents(page.get_text())
    bas = texte.lower()
    return any(_lisible(texte, x, bas) for x in {re.sub(r"\s+", " ", v).strip() for v in valeurs if len(v.strip()) >= 4})


def plages(numeros):
    """[3, 4, 5, 9] -> '3 à 5, 9'"""
    groupes, debut = [], None
    for i, n in enumerate(numeros):
        if debut is None:
            debut = n
        if i == len(numeros) - 1 or numeros[i + 1] != n + 1:
            groupes.append(f"{debut}" if debut == n else f"{debut} à {n}")
            debut = None
    return ", ".join(groupes)


# -------------------------------------------------------- caviardage

def caviarder_pdf(chemin, anon, sortie):
    """PDF caviardé ; si le PDF est endommagé, traitement de secours page par page en images."""
    try:
        return _caviarder_pdf(chemin, anon, sortie)
    except Exception as e:
        print(f"  ℹ PDF endommagé ({str(e)[:80]}) : traitement de secours, chaque page est convertie en image.")
    try:
        return _caviarder_pdf(chemin, anon, sortie, secours=True)
    except Exception as e:
        raise ValueError(f"PDF trop endommagé pour être traité ({str(e)[:80]}). Ouvrez-le, imprimez-le "
                         "avec l'imprimante « Microsoft Print to PDF », puis déposez cette copie.")


def _caviarder_pdf(chemin, anon, sortie, secours=False):
    """PDF caviardé : le texte sous les bandes est réellement supprimé."""
    analyse = analyser_pdf(chemin, anon, secours)
    try:
        return ecrire_pdf_caviarde(analyse, bandes_pdf(analyse, anon), anon, sortie)
    finally:
        analyse.fermer()


class AnalysePDF:
    """Lecture d'un PDF : mots de chaque page (texte du PDF ou OCR), pages scannées, problèmes de lecture.
    Les mots sont en coordonnées de la page (points) pour toutes les pages, scannées comprises."""

    def __init__(self, chemin, pymupdf, src, secours):
        self.chemin, self.pymupdf, self.src, self.secours = Path(chemin), pymupdf, src, secours
        self.source, self.genre = self.chemin, "PDF"  # document d'origine (un Word… pour un aperçu)
        self.scans, self.mots = set(), {}
        self.non_lues, self.par_couche, self.images_lues = [], [], 0

    def fermer(self):
        try:
            self.src.close()
        except Exception:
            pass


class _Taille:
    """Largeur d'une image déjà lue par OCR (l'image elle-même est libérée)."""
    def __init__(self, width):
        self.width = width


def processus_ocr():
    """Nombre de pages lues en même temps par l'OCR (un Tesseract par cœur, sans saturer la machine)."""
    import os
    return max(1, min(8, os.cpu_count() or 2))


def ocr_pages(src, numeros):
    """Lit les pages scannées `numeros` par OCR, plusieurs à la fois ; renvoie, dans l'ordre des pages, un
    itérateur de (largeur de l'image en pixels ou None si illisible, mots). Le rendu des pages reste dans ce
    fil (PyMuPDF), seul l'OCR (Tesseract et corrections) est parallèle ; peu d'images en mémoire à la fois."""
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    tesseract()  # chargé une fois, avant les fils
    try:
        import ocr_fr
        ocr_fr.vocabulaire()
        ocr_fr.frequents()
    except Exception:  # noqa: BLE001
        pass
    n = processus_ocr()

    def lire(image):
        return image.width, mots_ocr(image)

    with ThreadPoolExecutor(n) as pool:
        attente, suivantes = deque(), iter(numeros)

        def remplir():
            while len(attente) < n + 1:
                numero = next(suivantes, None)
                if numero is None:
                    return
                image = rendu_sur(src[numero])
                attente.append(pool.submit(lire, image) if image is not None else None)

        remplir()
        while attente:
            futur = attente.popleft()
            remplir()
            yield (None, []) if futur is None else futur.result()


def analyser_pdf(chemin, anon, secours=False, progression=None):
    """1er passage : lecture de toutes les pages et repérage des noms, pour qu'un nom vu page 10 soit aussi
    masqué page 2 (et, dans la relecture, dans les autres documents). L'OCR n'est fait qu'une fois."""
    pymupdf, src = ouvrir_pdf(chemin, reparer=secours)
    a = AnalysePDF(chemin, pymupdf, src, secours)
    a.scans = {p.number for p in src} if secours else {p.number for p in src if page_scannee(p)}
    ocr = (bool(a.scans) or anon.lire_images) and tesseract_dispo()
    if a.scans and ocr:
        print(f"  … OCR de {len(a.scans)} page(s) scannée(s), patience (quelques secondes par page)")
    lus = ocr_pages(src, sorted(a.scans)) if a.scans and ocr else None
    for page in src:
        anon.page = page.number + 1
        if progression:
            progression(page.number, len(src), page.number in a.scans and ocr)
        if page.number in a.scans:
            if lus is not None:  # OCR fait en parallèle, plusieurs pages à la fois
                largeur, mots = next(lus)
                image = None if largeur is None else _Taille(largeur)
            else:
                image = rendu_sur(page)
            if image is None:
                mots = []
                a.non_lues.append(page.number + 1)
            elif lus is None:
                mots = mots_couche_texte_sur(page, image)  # repli sans Tesseract
                lisible = (bool(mots) if secours and grande_image_sur(page) is None
                           else couche_texte_utilisable_sur(page))
                (a.par_couche if lisible else a.non_lues).append(page.number + 1)
            k = page.rect.width / image.width if image is not None else 72 / 300  # pixels -> points
            mots = [(x0 * k, y0 * k, x1 * k, y1 * k, m, ligne) for x0, y0, x1, y1, m, ligne in mots]
        else:
            mots = mots_pdf(page)
            if ocr and anon.lire_images:  # texte contenu dans les images de la page (tampons, captures…)
                en_plus, n_img = mots_images(page)
                mots += en_plus
                a.images_lues += n_img
        a.mots[page.number] = mots
        texte, _ = assembler(mots)
        for d, f, type_ in anon.detecter(texte):
            anon._etiquette(type_, texte[d:f])
    anon.page = None
    return a


def zones_detaillees(mots, anon):
    """Comme zones_a_noircir, mais chaque bande garde la valeur masquée : (x0, y0, x1, y1, étiquette, valeur)."""
    texte, positions = assembler(mots)
    bandes = []
    for d, f, type_ in anon.detecter(texte):
        valeur = texte[d:f]
        etiquette = anon._etiquette(type_, valeur)
        par_ligne = {}
        for mot, (a, b) in zip(mots, positions):
            if a < f and b > d:
                x0, y0, x1, y1 = mot[:4]  # mot entier (plus sûr que de couper au milieu d'un mot)
                r = par_ligne.get(mot[5])
                par_ligne[mot[5]] = (x0, y0, x1, y1) if r is None else (
                    min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1))
        bandes += [(*r, etiquette, valeur) for r in par_ligne.values()]
    return bandes


def bandes_pdf(analyse, anon):
    """2e passage : bandes proposées pour chaque page, {n° de page: [(x0, y0, x1, y1, étiquette, valeur)]},
    avec tous les noms connus (de ce document et des autres documents analysés avec le même moteur)."""
    resultat = {}
    for page in analyse.src:
        anon.page = page.number + 1
        bandes = zones_detaillees(analyse.mots.get(page.number, []), anon)
        speciales = []
        if page.number not in analyse.scans:
            if anon.images_entieres:
                speciales = bandes_images(page, anon)
            elif getattr(anon, "logos", True):
                speciales = bandes_logos(page, anon)
        if speciales:  # le texte lu dans ces images est inutile : l'image entière est couverte
            bandes = [r for r in bandes if not any(i[0] <= (r[0] + r[2]) / 2 <= i[2] and
                                                   i[1] <= (r[1] + r[3]) / 2 <= i[3] for i in speciales)]
            bandes += [(*i[:4], i[4], "") for i in speciales]
        resultat[page.number] = bandes
    anon.page = None
    return resultat


def ecrire_pdf_caviarde(analyse, bandes, anon, sortie):
    """Écrit le PDF caviardé avec les bandes données ({page: [(x0, y0, x1, y1, étiquette, valeur)]}, en points).
    Pages numériques : vrai caviardage (texte et pixels supprimés). Pages scannées : image noircie.
    Renvoie le nombre de données masquées."""
    import io
    pymupdf, src = analyse.pymupdf, analyse.src
    sortie = Path(sortie)
    out = pymupdf.open()
    secrets, en_image, vues = [], [], set()
    for page in src:
        rects = [b[:5] for b in bandes.get(page.number, [])]
        trouves = [b[5] for b in bandes.get(page.number, []) if b[5]]
        for b in bandes.get(page.number, []):
            if (page.number, b[4], b[5]) not in vues:  # une donnée = une fois, même sur deux lignes
                vues.add((page.number, b[4], b[5]))
                anon.compter(base_etiquette(b[4]).strip("[]").rsplit("_", 1)[0])
            if hasattr(anon, "utilisees"):
                anon.utilisees.add(base_etiquette(b[4]))
        if page.number in analyse.scans:
            # Page scannée : on la transforme en image, on noircit, et on ne garde que l'image.
            # Toute couche de texte (cachée ou non) disparaît du fichier produit.
            image = rendu_sur(page)
            if image is None:  # page impossible à afficher : remplacée par une page blanche signalée
                nouvelle = out.new_page(width=page.rect.width or 595, height=page.rect.height or 842)
                nouvelle.insert_text((72, 72), "Page illisible dans le document d'origine", fontsize=12)
                continue
            k = image.width / page.rect.width  # points -> pixels
            image = noircir_image(image, [(x0 * k, y0 * k, x1 * k, y1 * k, e) for x0, y0, x1, y1, e in rects],
                                  anon=anon)
            image = image.resize((image.width * 2 // 3, image.height * 2 // 3))  # 200 dpi suffisent
            tampon = io.BytesIO()
            image.save(tampon, format="JPEG", quality=80)
            nouvelle = out.new_page(width=page.rect.width, height=page.rect.height)
            nouvelle.insert_image(nouvelle.rect, stream=tampon.getvalue())
        else:
            # Page numérique : vrai caviardage (texte et pixels d'image supprimés sous les bandes)
            # Les données sont d'abord retirées (sans dessin), puis toutes les bandes et leurs codes sont dessinés
            # d'un coup : bien plus rapide qu'un texte posé par chaque annotation de caviardage
            bandes_page = []
            for x0, y0, x1, y1, etiquette in rects:
                zone = pymupdf.Rect(x0, y0, x1, y1) + (0.3, 0, -0.3, 0)  # pas de débord sur les mots voisins
                page.add_redact_annot(zone, fill=False, cross_out=False)
                bandes_page.append((zone, etiquette))
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
            dessiner_bandes(page, bandes_page, anon)
            if encore_lisible(page, trouves):
                # Filet de sécurité : texte dupliqué, caché ou mal placé dans le PDF.
                # La page devient une image noircie : plus aucun texte ne peut en être extrait.
                k = 300 / 72
                image = noircir_image(rendu(page), [(x0 * k, y0 * k, x1 * k, y1 * k, e)
                                                    for x0, y0, x1, y1, e in rects], anon=anon)
                image = image.resize((image.width * 2 // 3, image.height * 2 // 3))
                tampon = io.BytesIO()
                image.save(tampon, format="JPEG", quality=85)
                nouvelle = out.new_page(width=page.rect.width, height=page.rect.height)
                nouvelle.insert_image(nouvelle.rect, stream=tampon.getvalue())
                en_image.append(page.number + 1)
            else:
                secrets += trouves
                out.insert_pdf(src, from_page=page.number, to_page=page.number)
    if analyse.images_lues:
        print(f"  ℹ Texte lu dans {analyse.images_lues} image(s) incorporée(s) (tampons, captures, photos…).")
    page_legende(out, anon)
    # Nettoyage : métadonnées (auteur…), pièces jointes, liens, formulaires, texte caché, commentaires
    out.scrub()
    for page in out:
        for annot in list(page.annots()):
            page.delete_annot(annot)

    if analyse.non_lues:
        sortie = sortie.with_name(f"{sortie.stem}_INCOMPLET{sortie.suffix}")
        print(f"  ⚠ NE PAS DIFFUSER : pages {plages(analyse.non_lues)} scannées et NON lues (Tesseract absent).")
        print("    Faites installer Tesseract (voir LISEZMOI.txt) puis relancez ce fichier.")
    if en_image:
        print(f"  ℹ Pages {plages(en_image)} : le caviardage normal laissait du texte lisible, "
              "elles ont été converties en images noircies.")
    if analyse.par_couche:
        print(f"  ⚠ Pages {plages(analyse.par_couche)} : scan lu grâce au texte déjà présent dans le PDF "
              "(sans Tesseract).")
        print("    Qualité variable : relisez-les attentivement.")
    anon.fichier_produit = sortie

    out.save(str(sortie), garbage=4, deflate=True, clean=True)
    out.close()

    # Contrôle : aucune donnée caviardée ne doit subsister dans le fichier produit
    _, verif = ouvrir_pdf(sortie)
    textes = [sans_accents(p.get_text()) for p in verif]
    textes_bas = [t.lower() for t in textes]
    verif.close()
    restes = {}
    for x in {re.sub(r"\s+", " ", x).strip() for x in secrets if len(x.strip()) >= 4}:
        pages = [i + 1 for i, t in enumerate(textes) if _lisible(t, x, textes_bas[i])]
        if pages:
            restes[x] = pages
    if restes:
        print(f"  ⚠ CONTRÔLE : {len(restes)} élément(s) encore lisible(s) dans le PDF, à vérifier :")
        for x, pages in list(restes.items())[:8]:
            print(f"     « {x} » page(s) {plages(pages)}")
    return len(vues)


def caviarder_image(chemin, anon, sortie):
    """Image caviardée (les métadonnées EXIF, GPS compris, ne sont pas recopiées)."""
    from PIL import Image, ImageSequence
    print("  … OCR de l'image, patience")
    total, pages = 0, []
    with Image.open(chemin) as img:
        for cadre in ImageSequence.Iterator(img):  # TIFF multipage
            image = cadre.convert("RGB")
            rects, _, n = zones_a_noircir(mots_ocr(image), anon)
            pages.append(noircir_image(image, rects, anon=anon))
            total += n
    if len(pages) > 1:
        pages[0].save(sortie, save_all=True, append_images=pages[1:])
    else:
        pages[0].save(sortie)
    return total


# ------------------------------------------------- texte anonymisé (--texte)

def traiter_pdf(chemin, anon, sortie):
    _, doc = ouvrir_pdf(chemin)
    nb_scans = sum(page_scannee(p) for p in doc)
    if nb_scans:
        print(f"  … OCR de {nb_scans} page(s) scannée(s), patience")
    pages = [assembler(mots_ocr(rendu(p)))[0] if page_scannee(p) else p.get_text() for p in doc]  # OCR requis
    doc.close()
    texte = "\n\n--- page suivante ---\n\n".join(pages)
    if not texte.strip():
        print(f"  ⚠ {chemin.name} : aucun texte trouvé, même par OCR.")
    resultat, n = anon.anonymiser(texte)
    sortie.write_text(resultat, encoding="utf-8")
    return n


def traiter_image(chemin, anon, sortie):
    from PIL import Image, ImageSequence
    print("  … OCR de l'image, patience")
    with Image.open(chemin) as img:
        texte = "\n\n--- page suivante ---\n\n".join(
            assembler(mots_ocr(c.convert("RGB")))[0] for c in ImageSequence.Iterator(img))
    resultat, n = anon.anonymiser(texte)
    sortie.write_text(resultat, encoding="utf-8")
    return n


IMAGES = (".png", ".jpg", ".jpeg", ".tif", ".tiff")

# extension -> (fonction, extension de sortie, suffixe) ; None = même extension que l'original
FORMATS = {".txt": (traiter_txt, None, "anonymise"), ".md": (traiter_txt, None, "anonymise"),
           ".csv": (traiter_txt, None, "anonymise"), ".docx": (traiter_docx, None, "anonymise"),
           ".doc": (traiter_ancien_format, ".docx", "anonymise"),
           ".pptx": (traiter_pptx, None, "anonymise"), ".pptm": (traiter_pptx, None, "anonymise"),
           ".ppt": (traiter_ancien_format, ".pptx", "anonymise"),
           ".xlsx": (traiter_xlsx, None, "anonymise"), ".xlsm": (traiter_xlsx, None, "anonymise"),
           ".xls": (traiter_ancien_format, ".xlsx", "anonymise"),
           ".pdf": (caviarder_pdf, None, "caviarde"),
           **{e: (caviarder_image, None, "caviarde") for e in IMAGES}}
FORMATS_TEXTE = {".pdf": (traiter_pdf, ".txt", "anonymise"),
                 **{e: (traiter_image, ".txt", "anonymise") for e in IMAGES}}


def resume(anon):
    """« Masqué : 12 personnes, 3 sociétés… » pour le fichier qui vient d'être traité."""
    if not anon.stats:
        return "Rien à masquer trouvé."
    morceaux = [f"{n} {NOMS_TYPES.get(t, t.lower())}" for t, n in sorted(anon.stats.items(), key=lambda x: -x[1])]
    return "Masqué : " + ", ".join(morceaux)


# --------------------------------------------------- clé de pseudonymes / remise en clair

NOM_CLE = "cle_pseudonymes_NE_PAS_PARTAGER.json"
DOSSIER_CLAIR = "Remis en clair"


def chemin_cle(original, dossier_resultats=None):
    """La clé est rangée dans le dossier des résultats (« Anonymisés ») : supprimer ce dossier
    efface tout d'un coup. Une clé d'une ancienne version, rangée avec les originaux, y est déplacée."""
    original = Path(original)
    dossier = Path(dossier_resultats) if dossier_resultats else original.parent / DOSSIER_RESULTATS
    cle = dossier / NOM_CLE
    ancienne = original.parent / NOM_CLE
    if not cle.exists() and ancienne.exists():
        try:
            dossier.mkdir(parents=True, exist_ok=True)
            ancienne.replace(cle)
        except OSError:
            return ancienne
    return cle


def lire_cle(chemin):
    chemin = Path(chemin)
    if not chemin.exists():
        return {"table": {}, "etiquettes": {}}
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    donnees.setdefault("table", {})
    donnees.setdefault("etiquettes", {})
    donnees.setdefault("alias", {})
    donnees.setdefault("onglets", {})
    donnees.setdefault("caviardes", {})
    return donnees


def ecrire_cle(chemin, anon, caviardes=None):
    """Écrit (complète) la clé. caviardes : {nom du PDF / de l'image produit: {"pages": n, "bandes": [...]}} —
    position et valeur de chaque bande, pour pouvoir remettre en clair aussi les PDF et les images."""
    ancienne = lire_cle(chemin)
    etiquettes = ancienne["etiquettes"]
    for etiquette, valeur in anon.originaux.items():
        etiquettes.setdefault(etiquette, {"valeur": valeur, "code": code_de(etiquette)})
    donnees = {
        "avertissement": "Ce fichier contient les VRAIES données. Ne jamais le partager ni l'envoyer.",
        "etiquettes": dict(sorted(etiquettes.items())),
        "table": anon.table,
        "alias": anon.alias,
        "onglets": {**ancienne.get("onglets", {}), **anon.onglets},
        "caviardes": {**ancienne.get("caviardes", {}), **(caviardes or {})},
    }
    temporaire = Path(chemin).with_suffix(".tmp")
    temporaire.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    temporaire.replace(chemin)


def est_cle(chemin):
    """Vrai si le fichier JSON est une clé de pseudonymes de l'outil (quel que soit son nom)."""
    try:
        donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(donnees, dict) and isinstance(donnees.get("etiquettes"), dict)


def chercher_cle(document):
    """Cherche la clé à côté du document, puis dans le dossier des originaux (parent de « Anonymisés »)."""
    document = Path(document).resolve()
    for dossier in (document.parent, document.parent.parent, document.parent.parent.parent):
        for candidat in (dossier / NOM_CLE, dossier / DOSSIER_RESULTATS / NOM_CLE):
            if candidat.exists():
                return candidat
    return None


def motif_etiquettes(etiquettes):
    """Reconnaît [PERSONNE_1], PERSONNE_1, [Personne 1] et les codes entre crochets [P1]."""
    codes = {}
    for k, v in etiquettes.items():
        c = v.get("code", "").upper()
        if c and (c not in codes or k == base_etiquette(k)):
            codes[c] = k
    motif = re.compile(r"\[\s*([A-Za-zÀ-ÿ_]+?)[ _](\d+[a-z]?)\s*\]"
                       r"|(?<![\w\[])([A-Z][A-Z_]*[A-Z])_(\d+[a-z]?)(?![\w\]])"
                       r"|\[([A-Z@€]{1,3}\d+)\]")
    return motif, codes


def remettre_dans_texte(texte, etiquettes, inconnues):
    """Renvoie les remplacements (début, fin, vraie valeur) à faire dans un texte."""
    motif, codes = motif_etiquettes(etiquettes)
    remplacements = []
    for m in motif.finditer(texte):
        if m.group(5):
            etiquette = codes.get(m.group(5).upper())
        else:
            type_, n = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            etiquette = f"[{sans_accents(type_).upper()}_{n}]"
        if etiquette and etiquette in etiquettes:
            remplacements.append((m.start(), m.end(), etiquettes[etiquette]["valeur"]))
        elif not m.group(5) and sans_accents(m.group(1) or m.group(3) or "").upper() in CODES:
            inconnues.add(m.group())  # étiquette bien formée mais absente de cette clé
    return remplacements


def empreinte(chemin):
    """SHA-256 du fichier : retrouve dans la clé un PDF exporté même s'il a été renommé."""
    import hashlib
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def _nom_sans_copie(nom):
    """« bail_caviarde (1).pdf », « bail_caviarde-2.pdf », « bail_caviarde - Copie.pdf » -> « bail_caviarde.pdf »."""
    p = Path(nom)
    tige = re.sub(r"(\s*\(\d+\)|-\d+|\s+-\s+copie(\s*\(\d+\))?|\s+copie)+$", "", p.stem, flags=re.I)
    return (tige.strip().lower(), p.suffix.lower())


def trouver_caviarde(caviardes, chemin):
    """Entrée de la clé pour ce PDF / cette image : par son nom, sinon par son empreinte (fichier renommé),
    sinon par son nom sans « (1) » ou « - Copie » ajouté par le téléchargement."""
    chemin = Path(chemin)
    if chemin.name in caviardes:
        return caviardes[chemin.name]
    avec_empreinte = [c for c in caviardes.values() if c.get("empreinte")]
    if avec_empreinte:
        try:
            e = empreinte(chemin)
        except OSError:
            e = None
        for c in avec_empreinte:
            if e and c["empreinte"] == e:
                return c
    cible = _nom_sans_copie(chemin.name)
    proches = [c for nom, c in caviardes.items() if _nom_sans_copie(nom) == cible]
    return proches[0] if len(proches) == 1 else None


def remettre_noms(chemin, cle=None, dossier_sortie=None):
    """Remplace les étiquettes par les vraies valeurs. Renvoie (fichier produit, nb de remplacements, inconnues)."""
    chemin = Path(chemin)
    cle = Path(cle) if cle else chercher_cle(chemin)
    if not cle or not Path(cle).exists():
        raise ValueError(f"{chemin.name} : clé de pseudonymes introuvable ({NOM_CLE}).")
    donnees = lire_cle(cle)
    etiquettes = donnees["etiquettes"]
    ext = chemin.suffix.lower()
    caviarde = trouver_caviarde(donnees.get("caviardes", {}), chemin)
    if ext in (".pdf",) + IMAGES and not caviarde:
        raise ValueError(f"{chemin.name} : ce PDF / cette image n'est pas dans la clé (caviardé avant la v30, ou "
                         "renommé) : les données y ont été réellement effacées, utilisez l'original.")
    base = chemin.parent.parent if chemin.parent.name == DOSSIER_RESULTATS else chemin.parent
    dossier = Path(dossier_sortie) if dossier_sortie else base / DOSSIER_CLAIR
    dossier.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"_(anonymise|caviarde)$", "", chemin.stem)
    r = remettre_dans_texte(stem, etiquettes, set())
    for d, f, v in reversed(r):
        stem = stem[:d] + INTERDITS_NOM.sub("", v) + stem[f:]
    inconnues, total = set(), 0
    temporaire = None
    if ext in ANCIENS_FORMATS:
        temporaire = convertir_ancien_format(chemin)
        chemin, ext = temporaire, temporaire.suffix
    sortie = dossier / f"{stem}_clair{ext}"
    try:
        if ext in (".txt", ".md", ".csv"):
            texte = chemin.read_text(encoding="utf-8", errors="replace")
            remplacements = remettre_dans_texte(texte, etiquettes, inconnues)
            for d, f, v in reversed(remplacements):
                texte = texte[:d] + v + texte[f:]
            total = len(remplacements)
            sortie.write_text(texte, encoding="utf-8")
        elif ext in (".docx", ".xlsx", ".xlsm", ".pptx", ".pptm"):
            total = remettre_office(chemin, etiquettes, inconnues, sortie, donnees.get("onglets", {}))
        elif ext == ".pdf":
            total = remettre_pdf(chemin, caviarde, sortie)
        elif ext in IMAGES:
            total = remettre_image(chemin, caviarde, sortie)
        else:
            raise ValueError(f"{chemin.name} : format non pris en charge pour la remise en clair")
    finally:
        if temporaire:
            import shutil
            shutil.rmtree(temporaire.parent, ignore_errors=True)
    return sortie, total, inconnues


def _taille_qui_tient(texte, largeur, hauteur, police="helv"):
    import pymupdf
    taille = max(4.0, hauteur * 0.78)
    while taille > 4 and pymupdf.get_text_length(texte, fontname=police, fontsize=taille) > largeur:
        taille -= 0.5
    return taille


def remettre_pdf(chemin, caviarde, sortie):
    """PDF caviardé -> valeurs réécrites à la place des bandes (positions gardées dans la clé à l'export)."""
    import pymupdf
    doc = pymupdf.open(str(chemin))
    pages = caviarde.get("pages") or len(doc)
    while len(doc) > pages:  # page de légende des codes ajoutée à la fin
        doc.delete_page(len(doc) - 1)
    n = 0
    for page_n, x0, y0, x1, y1, valeur in caviarde.get("bandes", []):
        if page_n >= len(doc):
            continue
        page = doc[page_n]
        r = pymupdf.Rect(x0, y0, x1, y1)
        page.draw_rect(r + (-0.6, -0.6, 0.6, 0.6), color=None, fill=(1, 1, 1), overlay=True)
        texte = " ".join(valeur.split())
        taille = _taille_qui_tient(texte, max(r.width, 1) * 1.15, r.height)
        page.insert_text((r.x0, r.y1 - (r.height - taille) / 2 - taille * 0.18), texte, fontsize=taille,
                         fontname="helv", color=(0, 0, 0))
        n += 1
    doc.save(str(sortie), garbage=3, deflate=True)
    doc.close()
    return n


def remettre_image(chemin, caviarde, sortie):
    """Image caviardée -> valeurs réécrites à la place des bandes (en pixels de l'image)."""
    from PIL import Image, ImageDraw
    n = 0
    with Image.open(chemin) as img:
        image = img.convert("RGB")
    dessin = ImageDraw.Draw(image)
    for _page, x0, y0, x1, y1, valeur in caviarde.get("bandes", []):
        dessin.rectangle((x0 - 2, y0 - 2, x1 + 2, y1 + 2), fill=(255, 255, 255))
        hauteur = max(8, int((y1 - y0) * 0.8))
        police = _police(hauteur)
        texte = " ".join(valeur.split())
        while hauteur > 8 and dessin.textlength(texte, font=police) > (x1 - x0) * 1.15:
            hauteur -= 1
            police = _police(hauteur)
        dessin.text((x0, y0 + (y1 - y0 - hauteur) / 2), texte, fill=(0, 0, 0), font=police)
        n += 1
    image.save(sortie)
    return n


def remettre_office(chemin, etiquettes, inconnues, sortie, onglets=None):
    """Word, Excel, PowerPoint : remplacement dans tous les textes, même si une étiquette
    a été découpée en plusieurs morceaux de mise en forme."""
    paquet = PaquetOffice(chemin)
    conteneurs = {"p", "si", "is", "comment", "text"}
    porteurs = {"t", "v"}
    total = 0
    for nom in paquet.noms(r"(word|ppt|xl)/.+\.xml|docProps/core\.xml"):
        racine = paquet.lire(nom)
        groupes, seuls = {}, []
        for e in racine.iter():
            if not isinstance(e.tag, str) or etree_qname(e).localname not in porteurs or not e.text:
                continue
            parent = e.getparent()
            while parent is not None and etree_qname(parent).localname not in conteneurs:
                parent = parent.getparent()
            if parent is None:
                seuls.append([e])
            else:
                groupes.setdefault(parent, []).append(e)
        for segments in list(groupes.values()) + seuls:
            texte = "".join(x.text or "" for x in segments)
            remplacements = remettre_dans_texte(texte, etiquettes, inconnues)
            if remplacements:
                remplacer_segments(segments, remplacements)
                total += len(remplacements)
        if nom == "docProps/core.xml":
            for e in racine:
                if e.text:
                    r = remettre_dans_texte(e.text, etiquettes, inconnues)
                    for d, f, v in reversed(r):
                        e.text = e.text[:d] + v + e.text[f:]
    # Excel : onglets renommés (« PERSONNE_5 ») et nombres (téléphones, n° saisis en chiffres)
    if "xl/workbook.xml" in paquet.contenu:
        renommes = {}
        for f in paquet.lire("xl/workbook.xml").iter(NS_X + "sheet"):
            nom = f.get("name")
            ancien = (onglets or {}).get(nom) or (etiquettes.get(f"[{nom}]") or {}).get("valeur")
            if ancien:
                ancien = re.sub(r"[\[\]:*?/\\]", "", ancien)[:31]
                renommes[nom] = ancien
                f.set("name", ancien)
                total += 1
        if renommes:
            def refs(texte):
                for nouveau, ancien in renommes.items():
                    cite = "'" + ancien.replace("'", "''") + "'!"
                    texte = re.sub(rf"'?{re.escape(nouveau)}'?!", lambda m: cite, texte)
                return texte
            for nom in paquet.noms(r"xl/(worksheets/sheet|charts/chart)[^/]*\.xml") + ["xl/workbook.xml"]:
                for e in paquet.lire(nom).iter():
                    if isinstance(e.tag, str) and etree_qname(e).localname in ("f", "definedName") and e.text:
                        e.text = refs(e.text)
            if "docProps/app.xml" in paquet.contenu:
                for e in paquet.lire("docProps/app.xml").iter():
                    if isinstance(e.tag, str) and e.tag.endswith("}lpstr") and e.text in renommes:
                        e.text = renommes[e.text]
        from lxml import etree
        for nom in paquet.noms(r"xl/worksheets/sheet[^/]*\.xml"):
            for c in paquet.lire(nom).iter(NS_X + "c"):
                if c.get("t") == "inlineStr":
                    texte = "".join(t.text or "" for t in c.iter(NS_X + "t")).strip()
                    if re.fullmatch(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?", texte):  # nombre d'origine
                        for x in list(c):
                            c.remove(x)
                        del c.attrib["t"]
                        etree.SubElement(c, NS_X + "v").text = texte
    paquet.enregistrer(sortie)
    return total


INTERDITS_NOM = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def nom_anonyme(stem, anon):
    """« Bail_Thomas_et_Lucas_21.12.2022 » -> « Bail_[P1]_et_[P2]_21.12.2022 ».
    Les noms trouvés dans le contenu du document (et la clé du dossier) sont reconnus en priorité,
    mot par mot : « PV AG Dupont Benali » -> « PV AG [P1] [P2] »."""
    espace = re.sub(r"[_+]", " ", stem)  # même longueur que le nom d'origine
    zones = []  # (début, fin, étiquette)

    def libre(d, f):
        return all(f <= a or d >= b for a, b, _ in zones)

    # 1. Mots appartenant à un nom ou une société déjà repérés dans le document ou le dossier
    connus, noms_famille = {}, {}
    for etiquette, valeur in anon.originaux.items():
        type_ = etiquette.strip("[]").rsplit("_", 1)[0]
        if type_ not in ("PERSONNE", "ORGANISATION"):
            continue
        mots = re.findall(r"[A-Za-zÀ-ÿ'’\-]{3,}", valeur)
        for i, mot in enumerate(mots):
            # Pour une personne, tous ses mots comptent (« Dupont » est aussi un mot du dictionnaire) ;
            # pour une société, seulement les mots qui ne sont pas du vocabulaire courant
            if faux_positif(mot) or (type_ == "ORGANISATION" and mot_du_dictionnaire(mot)):
                continue
            cle = sans_accents(mot).lower()
            if type_ == "PERSONNE" and i == len(mots) - 1 and len(mots) > 1:
                noms_famille.setdefault(cle, base_etiquette(etiquette))  # le nom de famille prime
            else:
                connus.setdefault(cle, base_etiquette(etiquette))
    connus.update(noms_famille)
    for m in re.finditer(r"[A-Za-zÀ-ÿ'’\-]{3,}", espace):
        etiquette = connus.get(sans_accents(m.group()).lower())
        if etiquette and libre(m.start(), m.end()):
            zones.append((m.start(), m.end(), etiquette))

    # 2. Détection habituelle sur le reste (noms jamais vus, numéros, e-mails…)
    alertes = dict(anon.alertes)
    def ajouter(d, f, type_, meme):
        """Ajoute le morceau [d, f[ (sans espaces ni ponctuation au bord)."""
        debut = d + len(espace[d:f]) - len(espace[d:f].lstrip(" -.,"))
        fin = f - (len(espace[d:f]) - len(espace[d:f].rstrip(" -.,")))
        if debut >= fin:
            return
        morceau = espace[debut:fin]
        if meme:
            # « Courrier » collé à « Dubois » : mot ordinaire, pas un prénom de cette personne -> laissé
            valeur = sans_accents(anon.originaux.get(meme, "")).lower()
            mots = re.findall(r"[A-Za-zÀ-ÿ'’\-]+", morceau)
            if all(sans_accents(m).lower() not in valeur.split() and (mot_du_dictionnaire(m) or faux_positif(m))
                   for m in mots):
                return
        zones.append((debut, fin, meme or anon._etiquette(type_, morceau)))

    for d, f, type_ in anon.detecter(espace):
        recouvre = sorted(z for z in zones if z[0] < f and z[1] > d)
        # « Claire DUBOIS » dont « DUBOIS » est connu : « Claire » est la même personne
        meme = recouvre[0][2] if recouvre and type_ in ("PERSONNE", "ORGANISATION") else None
        for a, b, _ in recouvre:
            if a > d:
                ajouter(d, a, type_, meme)
            d = max(d, b)
        if d < f:
            ajouter(d, f, type_, meme)
    anon.alertes = alertes  # le nom de fichier ne déclenche pas d'alerte
    if not zones:
        return stem

    # 3. Remplacement ; deux morceaux voisins de la même personne n'en font qu'un (« Claire DUBOIS » -> [P1])
    zones.sort()
    fusion = []
    for d, f, e in zones:
        if fusion and code_de(fusion[-1][2]) == code_de(e) and not stem[fusion[-1][1]:d].strip(" _-"):
            fusion[-1] = (fusion[-1][0], f, e)
        else:
            fusion.append((d, f, e))
    morceaux, pos = [], 0
    for d, f, e in fusion:
        morceaux += [stem[pos:d], f"[{code_de(e)}]"]
        pos = f
    morceaux.append(stem[pos:])
    return INTERDITS_NOM.sub("", "".join(morceaux)).strip(" .") or "document"


DOSSIER_RESULTATS = "Anonymisés"


def est_un_resultat(chemin):
    """Fichiers déjà produits par l'outil (pour ne pas les retraiter)."""
    chemin = Path(chemin)
    return (chemin.stem.endswith(("_anonymise", "_caviarde", "_INCOMPLET", "_clair"))
            or DOSSIER_RESULTATS in chemin.parts or DOSSIER_CLAIR in chemin.parts
            or chemin.name == NOM_CLE)


def renommer_produit(chemin, produit, anon):
    """Nom de fichier anonymisé APRÈS lecture du contenu : les noms du document y sont reconnus."""
    chemin, produit = Path(chemin), Path(produit)
    nouveau = nom_anonyme(chemin.stem, anon)
    if nouveau != chemin.stem:
        fin = produit.name[len(chemin.stem):]  # « _caviarde.pdf », « _caviarde_INCOMPLET.pdf »…
        cible = produit.with_name(nouveau + fin)
        deja = getattr(anon, "noms_produits", None)
        if deja is None:
            deja = anon.noms_produits = set()
        k = 2
        while cible.name.lower() in deja:  # deux originaux qui donneraient le même nom
            cible = produit.with_name(f"{nouveau} ({k}){fin}")
            k += 1
        produit.replace(cible)
        produit = cible
    anon.noms_produits = getattr(anon, "noms_produits", set()) | {produit.name.lower()}
    return produit


def traiter_fichier(chemin, anon, dossier_sortie=None, texte=False, cle=True, anonymiser_nom=True):
    """Traite un fichier. Renvoie (fichier produit, nombre d'éléments masqués, alertes).
    Avec cle=True, les étiquettes sont celles de la clé du dossier (même personne = même étiquette
    pour tous les documents du dossier), et la clé est complétée."""
    chemin = Path(chemin)
    ext = chemin.suffix.lower()
    formats = {**FORMATS, **FORMATS_TEXTE} if texte else FORMATS
    if ext not in formats:
        raise ValueError(f"{chemin.name} : format non pris en charge")
    fonction, ext_sortie, suffixe = formats[ext]
    # Par défaut : un sous-dossier « Anonymisés » à côté du document d'origine
    dossier = Path(dossier_sortie) if dossier_sortie else chemin.parent / DOSSIER_RESULTATS
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = dossier / f"{chemin.stem}_{suffixe}{ext_sortie or chemin.suffix}"
    anon.alertes, anon.page, anon.stats, anon.utilisees = {}, None, {}, set()
    anon.fichier_produit = None
    if cle:
        donnees = lire_cle(chemin_cle(chemin, dossier))
        anon.charger_table(donnees["table"], donnees.get("alias"), donnees.get("onglets"))
        anon.originaux = {k: v["valeur"] for k, v in donnees["etiquettes"].items()}
    n = fonction(chemin, anon, sortie)
    produit = anon.fichier_produit or sortie
    if anonymiser_nom and produit.exists():
        produit = renommer_produit(chemin, produit, anon)
    if cle:
        ecrire_cle(chemin_cle(chemin, dossier), anon)
    alertes = [f"{mot} (p. {plages(sorted(pages))})" if pages else mot for mot, pages in anon.alertes.items()]
    return produit, n, alertes


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Anonymise des documents localement (txt, md, csv, docx, pdf, images).")
    ap.add_argument("fichiers", nargs="+", type=Path)
    ap.add_argument("-d", "--dossier-sortie", type=Path, help="dossier de sortie (défaut : sous-dossier « Anonymisés » à côté de l'original)")
    ap.add_argument("--remettre", action="store_true",
                    help="remettre les vrais noms dans des documents anonymisés (Word, Excel, PowerPoint, texte)")
    ap.add_argument("--cle", type=Path, help=f"clé de pseudonymes à utiliser (défaut : {NOM_CLE} trouvée à côté)")
    ap.add_argument("--sans-cle", action="store_true", help="ne pas créer / utiliser de clé de pseudonymes")
    ap.add_argument("--garder-nom", action="store_true", help="garder le nom de fichier d'origine")
    ap.add_argument("--texte", action="store_true",
                    help="PDF et images : produire un texte anonymisé (.txt) au lieu d'un document caviardé")
    ap.add_argument("--sans-ia", action="store_true", help="règles seulement, sans détection des noms")
    ap.add_argument("--sans-org", action="store_true", help="ne pas masquer les noms d'organisations")
    ap.add_argument("--ocr", action="store_true", help="forcer l'OCR sur toutes les pages des PDF")
    ap.add_argument("--masquer-salaires", action="store_true", help="masquer aussi les salaires et primes")
    ap.add_argument("--masquer-lieux", action="store_true", help="masquer aussi les villes et lieux cités seuls")
    ap.add_argument("--images-entieres", action="store_true",
                    help="PDF : masquer entièrement les images (signatures, tampons, photos)")
    ap.add_argument("--noir", action="store_true", help="bandes noires classiques, sans couleurs ni codes")
    ap.add_argument("--garder-logos", action="store_true",
                    help="laisser visibles les logos, signatures et tampons (petites images)")
    args = ap.parse_args()

    global OCR_FORCE
    OCR_FORCE = args.ocr

    if args.remettre:
        for chemin in args.fichiers:
            try:
                sortie, n, inconnues = remettre_noms(chemin, args.cle, args.dossier_sortie)
            except ValueError as e:
                print(f"✗ {e}")
                continue
            print(f"✓ {chemin.name} → {sortie.name} ({n} étiquettes remplacées)")
            if inconnues:
                print(f"  ⚠ Étiquettes absentes de la clé : {', '.join(sorted(inconnues)[:10])}")
        return

    anon = Anonymiseur(utiliser_ia=not args.sans_ia, inclure_org=not args.sans_org,
                       masquer_salaires=args.masquer_salaires, inclure_lieux=args.masquer_lieux)
    anon.couleurs, anon.images_entieres = not args.noir, args.images_entieres
    anon.logos = not args.garder_logos

    for chemin in args.fichiers:
        try:
            sortie, n, alertes = traiter_fichier(chemin, anon, args.dossier_sortie, args.texte, not args.sans_cle,
                                                   not args.garder_nom)
        except ValueError as e:
            print(f"✗ {e}")
            continue
        print(f"✓ {chemin.name} → {sortie.name} ({n} éléments masqués)")
        print(f"  {resume(anon)}")
        if alertes:
            print(f"  ⚠ Données sensibles possibles, à relire à la main : {', '.join(sorted(alertes))}")

    if not args.sans_cle:
        print(f"Clé de pseudonymes : {NOM_CLE}, dans le dossier « {DOSSIER_RESULTATS} » "
              "(envoyez les fichiers, jamais le dossier entier).")


if __name__ == "__main__":
    main()
