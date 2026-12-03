"""Vocabulaire comptable (plan comptable général, bilans, comptes de résultat, liasses fiscales).

Ces mots ne sont jamais des noms de personnes ou de sociétés : ils sont ajoutés aux « faux positifs »
de l'anonymiseur pour que les bilans ne soient pas grisés à tort (« Dettes fournisseurs », « Amort. »,
« Report à nouveau », « 411000 Clients »…).
"""

# Intitulés des comptes du plan comptable général (classes 1 à 7, comptes principaux)
COMPTES = """
capital|capital social|capital souscrit non appelé|capital souscrit appelé non versé|capital souscrit appelé versé
primes liées au capital social|primes d'émission|primes de fusion|primes d'apport|primes de conversion
écarts de réévaluation|écart d'équivalence|réserves|réserve légale|réserves statutaires|réserves contractuelles
réserves réglementées|autres réserves|report à nouveau|résultat de l'exercice|bénéfice|perte
subventions d'investissement|provisions réglementées|amortissements dérogatoires|provision spéciale de réévaluation
provisions pour risques|provisions pour charges|provisions pour litiges|provisions pour garanties données aux clients
provisions pour pertes de change|provisions pour impôts|provisions pour pensions et obligations similaires
emprunts et dettes assimilées|emprunts obligataires|emprunts obligataires convertibles|autres emprunts obligataires
emprunts auprès des établissements de crédit|dépôts et cautionnements reçus|participation des salariés aux résultats
emprunts et dettes financières divers|dettes rattachées à des participations|comptes de liaison des établissements
immobilisations incorporelles|frais d'établissement|frais de recherche et de développement
concessions et droits similaires|brevets|licences|marques|procédés|logiciels|droits et valeurs similaires
droit au bail|fonds commercial|autres immobilisations incorporelles|immobilisations corporelles|terrains
agencements et aménagements de terrains|constructions|bâtiments|installations générales|agencements|aménagements
installations techniques|matériel et outillage industriels|matériel de transport|matériel de bureau
matériel informatique|mobilier|emballages récupérables|autres immobilisations corporelles|immobilisations en cours
avances et acomptes versés sur immobilisations|participations|titres de participation|créances rattachées à des participations
autres titres immobilisés|titres immobilisés de l'activité de portefeuille|prêts|autres immobilisations financières
dépôts et cautionnements versés|amortissements des immobilisations|dépréciations des immobilisations
stocks et en-cours|matières premières|fournitures|autres approvisionnements|matières consommables
en-cours de production de biens|en-cours de production de services|produits intermédiaires|produits finis
produits résiduels|stocks de marchandises|marchandises|dépréciations des stocks et en-cours
fournisseurs et comptes rattachés|fournisseurs|fournisseurs d'immobilisations|effets à payer|fournisseurs factures non parvenues
fournisseurs débiteurs|avances et acomptes versés sur commandes|rabais remises ristournes à obtenir
clients et comptes rattachés|clients|clients douteux|clients litigieux|effets à recevoir|clients factures à établir
clients créditeurs|avances et acomptes reçus sur commandes|personnel et comptes rattachés|personnel
rémunérations dues|dépôts du personnel|oppositions|comités d'entreprise|participation des salariés
sécurité sociale et autres organismes sociaux|organismes sociaux|urssaf|caisses de retraite|mutuelle|prévoyance
état et autres collectivités publiques|état|impôts sur les bénéfices|taxes sur le chiffre d'affaires
tva collectée|tva déductible|tva déductible sur immobilisations|tva déductible sur autres biens et services
tva à décaisser|crédit de tva|tva à régulariser|taxes sur le chiffre d'affaires à régulariser
autres impôts taxes et versements assimilés|groupe et associés|associés comptes courants|comptes courants d'associés
associés capital appelé non versé|associés dividendes à payer|débiteurs divers|créditeurs divers|créances diverses
dettes diverses|charges à payer|produits à recevoir|charges constatées d'avance|produits constatés d'avance
compte d'attente|charges à répartir sur plusieurs exercices|primes de remboursement des obligations
écarts de conversion actif|écarts de conversion passif|dépréciations des comptes de tiers
valeurs mobilières de placement|actions propres|autres actions|obligations|bons du trésor|intérêts courus
banques|banque|établissements financiers|caisse|chèques postaux|virements internes|disponibilités|trésorerie
concours bancaires courants|découverts bancaires|crédits de trésorerie|régies d'avances et accréditifs
achats|achats stockés|achats de matières premières|achats de marchandises|variation des stocks|variation de stock
achats d'études et prestations de services|achats non stockés de matières et fournitures|fournitures non stockables
eau|énergie|électricité|carburants|fournitures d'entretien et de petit équipement|fournitures administratives
achats de marchandises|frais accessoires d'achat|rabais remises et ristournes obtenus sur achats
services extérieurs|sous-traitance générale|redevances de crédit-bail|crédit-bail mobilier|crédit-bail immobilier
locations|locations immobilières|locations mobilières|charges locatives et de copropriété|entretien et réparations
primes d'assurances|assurances|études et recherches|documentation|séminaires|conférences|divers
autres services extérieurs|personnel extérieur à l'entreprise|personnel intérimaire|rémunérations d'intermédiaires et honoraires
honoraires|commissions et courtages|frais d'actes et de contentieux|publicité|publications|relations publiques
annonces et insertions|cadeaux à la clientèle|catalogues et imprimés|transports de biens|transports collectifs du personnel
déplacements|missions et réceptions|voyages et déplacements|frais postaux|frais de télécommunications|téléphone
services bancaires et assimilés|frais sur titres|frais sur effets|cotisations|impôts taxes et versements assimilés
taxe sur les salaires|taxe d'apprentissage|participation des employeurs à la formation professionnelle continue
cotisation foncière des entreprises|cotisation sur la valeur ajoutée des entreprises|cfe|cvae|taxes foncières
taxe sur les véhicules de société|droits d'enregistrement et de timbre|charges de personnel|rémunérations du personnel
salaires|appointements|salaires et appointements|congés payés|primes et gratifications|indemnités et avantages divers
rémunération du travail de l'exploitant|charges sociales|cotisations à l'urssaf|cotisations aux mutuelles
cotisations aux caisses de retraites|cotisations aux assedic|charges sociales sur congés à payer|autres charges sociales
médecine du travail|pharmacie|autres charges de personnel|autres charges de gestion courante|redevances pour concessions
jetons de présence|pertes sur créances irrécouvrables|quote-part de résultat sur opérations faites en commun
charges financières|charges d'intérêts|intérêts des emprunts et dettes|intérêts bancaires|escomptes accordés
pertes de change|charges nettes sur cessions de valeurs mobilières de placement|charges exceptionnelles
charges exceptionnelles sur opérations de gestion|charges exceptionnelles sur opérations en capital
valeurs comptables des éléments d'actif cédés|dotations aux amortissements dépréciations et provisions
dotations aux amortissements|dotations aux provisions|dotations aux dépréciations|participation des salariés
impôts sur les bénéfices|ventes de produits finis|ventes de produits intermédiaires|ventes de produits résiduels
travaux|études|prestations de services|ventes de marchandises|produits des activités annexes|production vendue
rabais remises et ristournes accordés|production stockée|production immobilisée|subventions d'exploitation
autres produits de gestion courante|produits financiers|produits de participations|revenus des titres de participation
revenus des valeurs mobilières de placement|intérêts des comptes courants|escomptes obtenus|gains de change
produits nets sur cessions de valeurs mobilières de placement|produits exceptionnels|produits des cessions d'éléments d'actif
quote-part des subventions d'investissement virée au résultat de l'exercice|reprises sur amortissements dépréciations et provisions
reprises sur provisions|transferts de charges|transferts de charges d'exploitation|engagements hors bilan
"""

# Libellés des bilans, comptes de résultat, liasses fiscales et soldes intermédiaires de gestion
ETATS = """
bilan|bilan actif|bilan passif|actif|passif|actif immobilisé|actif circulant|capitaux propres|autres fonds propres
fonds propres|dettes|créances|total|total général|total i|total ii|total iii|sous-total|compte de résultat
compte de résultat de l'exercice|produits d'exploitation|charges d'exploitation|résultat d'exploitation
résultat financier|résultat courant avant impôts|résultat exceptionnel|résultat net|bénéfice ou perte
chiffre d'affaires|chiffre d'affaires net|chiffres d'affaires nets|montant net du chiffre d'affaires
marge commerciale|production de l'exercice|valeur ajoutée|excédent brut d'exploitation|insuffisance brute d'exploitation
capacité d'autofinancement|soldes intermédiaires de gestion|annexe|immobilisations|amortissements|dépréciations
provisions|état des immobilisations|état des amortissements|état des provisions|état des échéances des créances et des dettes
exercice|exercice clos|exercice précédent|exercice n|exercice n-1|brut|net|amortissements et dépréciations
valeur brute|valeur nette|valeurs nettes comptables|montant brut|montant net|à un an au plus|à plus d'un an
à plus de cinq ans|dont à moins d'un an|dont à plus d'un an|degré d'exigibilité|liasse fiscale|régime réel normal
régime simplifié|formulaire obligatoire|néant|écarts de réévaluation|écarts d'équivalence|dettes fiscales et sociales
dettes fournisseurs et comptes rattachés|dettes sur immobilisations et comptes rattachés|autres dettes
emprunts et dettes auprès des établissements de crédit|emprunts et dettes financières divers|instruments de trésorerie
comptes de régularisation|charges à répartir|primes de remboursement|écarts de conversion|reprises
achats consommés|consommations en provenance des tiers|impôts taxes|charges de personnel|frais de personnel
salaires et traitements|autres achats et charges externes|autres charges|autres produits|différences positives de change
différences négatives de change|intérêts et produits assimilés|intérêts et charges assimilées|produits financiers de participations
produits des autres valeurs mobilières et créances de l'actif immobilisé|autres intérêts et produits assimilés
reprises sur dépréciations et provisions|dotations financières|dotations exceptionnelles|charges nettes
quote-part de résultat|effectif moyen|effectif salarié|rémunérations|résultat comptable|résultat fiscal
déficits reportables|réintégrations|déductions|crédit d'impôt|acomptes|solde|soldes|débit|crédit|débiteur|créditeur
grand livre|balance|balance générale|journal|écritures|écriture|pièce|libellé|compte|comptes|numéro de compte
plan comptable|plan comptable général|classe|cumul|cumuls|variation|variations|montant|montants|report|à reporter
reporté|en euros|en milliers d'euros|exprimé en euros|période|du|au|mois|trimestre|semestre|annuel|budget|réalisé
prévisionnel|écart|écarts|taux|base|assiette|ht|ttc|tva|is|ir|cfe|cvae|caf|ebe|sig|bfr|fr|tn
"""

# Abréviations courantes des tableaux comptables
ABREVIATIONS = """
amort|amort.|amt|amts|dépréc|déprec|deprec|prov|prov.|exerc|ex.|n-1|n-2|immob|mt|mtt|qté|qte|var|var.
cpt|cpte|cptes|réf|lib|lib.|tot|tot.|s/total|ss-total|sous-tot|dot|dot.|rep|rep.|bnc|bic|ca|rcai|rex|rfin|rexc
"""


def _lignes(texte):
    return [x.strip() for x in texte.replace("\n", "|").split("|") if x.strip()]


LIBELLES = set(_lignes(COMPTES)) | set(_lignes(ETATS)) | set(_lignes(ABREVIATIONS))

# Mots qui peuvent aussi être des noms de famille : jamais ajoutés au vocabulaire (sécurité)
_PRUDENCE = {"martin", "bernard", "petit", "durand", "leroy", "moreau", "simon", "laurent", "michel", "garcia",
             "david", "bertrand", "roux", "vincent", "fournier", "morel", "girard", "andre", "mercier", "dupont",
             "lambert", "bonnet", "francois", "martinez", "legrand", "garnier", "faure", "rousseau", "blanc",
             "guerin", "muller", "henry", "roussel", "nicolas", "perrin", "morin", "mathieu", "clement", "gauthier",
             "dumont", "lopez", "fontaine", "chevalier", "robin", "masson", "sanchez", "gerard", "nguyen", "boyer",
             "denis", "lemaire", "duval", "joly", "gautier", "roger", "roche", "roy", "noel", "meyer", "lucas",
             "meunier", "jean", "perez", "marchand", "dufour", "blanchard", "marie", "barbier", "brun", "dumas",
             "brunet", "schmitt", "leroux", "colin", "fernandez", "pierre", "renard", "arnaud", "rolland", "caron",
             "aubert", "giraud", "leclerc", "vidal", "bourgeois", "renaud", "lemoine", "picard", "gaillard",
             "philippe", "leclercq", "lacroix", "fabre", "dupuis", "olivier", "rodriguez", "da", "silva", "hubert",
             "louis", "charles", "guillot", "riviere", "le", "gall", "guillaume", "adam", "rey", "moulin",
             "gonzalez", "berger", "lecomte", "menard", "fleury", "deschamps", "carpentier", "julien", "benoit",
             "paris", "maillard", "marchal", "aubry", "vasseur", "le", "roux", "renault", "jacquet", "collet",
             "prevost", "poirier", "charpentier", "royer", "huet", "baron", "dupuy", "pons", "paul", "laine",
             "carre", "breton", "remy", "schneider", "perrot", "guyot", "barre", "marty", "cousin",
             "poste", "france"}

MOTS = set()
for _libelle in LIBELLES:
    for _mot in _libelle.replace("'", " ").replace("’", " ").replace("-", " ").replace(".", " ").split():
        if len(_mot) >= 3 and _mot not in _PRUDENCE:
            MOTS.add(_mot)

VOCABULAIRE = {x for x in LIBELLES if x not in _PRUDENCE} | MOTS
