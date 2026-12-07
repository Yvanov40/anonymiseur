# Liasse

*(anciennement « Anonymiseur »)*

Lecteur de documents (PDF, Word, Excel, PowerPoint, images, texte) qui sait aussi les modifier, les organiser et
les **anonymiser**, **entièrement en local** : aucun fichier n'est envoyé sur Internet.

## Installer (Windows)

1. Ouvrez la page **Releases** de ce dépôt et téléchargez `Installer-Liasse-XX.exe`.
2. Double-cliquez dessus. Aucun droit administrateur ni Python n'est nécessaire : le modèle français
   et l'OCR (Tesseract) sont inclus.
3. Au premier lancement, Windows peut afficher « Windows a protégé votre ordinateur » (l'installateur
   n'est pas signé) : cliquez sur **Informations complémentaires**, puis **Exécuter quand même**.

Liasse apparaît ensuite dans le menu Démarrer (et sur le Bureau si vous l'avez choisi).


## Une seule fenêtre : déposer, relire, exporter

Tout est sur une seule page, la même pour lire et pour anonymiser : à gauche, la colonne des **Fonctions**
en groupes dépliables (**Fichier**, **Pages**, **Document**, **🕶 Anonymiser**), au centre le document, à
droite **tous les documents ouverts** et leurs pages. Ouvrez ou déposez des PDF, Word, Excel, PowerPoint,
images ou textes (n'importe où sur la fenêtre, avec Fichier › Ouvrir ou Ctrl+V) : ils s'ouvrent dans le
lecteur (convertis en PDF pour l'affichage si besoin).

Déplier **Anonymiser** analyse les documents ouverts ensemble : le centre montre le caviardage proposé et la
**table de correspondance** commune s'ajoute à côté de la liste (même personne = même code dans tous les
documents). Le groupe donne aussi Exporter, les options de détection, la copie et le dossier des résultats et
« Remettre les vrais noms ». Le replier revient à la lecture. On corrige à la souris avant d'exporter :

- clic sur une bande : la retirer ici, ou retirer cette donnée partout ;
- glisser sur du texte : le masquer **partout** (tous les documents, même code) ou seulement ici ; ou le
  rattacher à une **donnée déjà dans la table** (« Masquer partout comme une donnée existante » : « Polo » prend
  le code de « Paul VERNIER », avec sa propre variante pour être remis exactement à l'identique) ;
- glisser sur une zone sans texte : masquer la zone (logo, signature, tampon, photo) ;
- table : interrupteur pour masquer / laisser visible partout, clic sur une ligne pour voir où elle est ;
- « Voir le texte sous les bandes » pour vérifier ce qui est masqué.

**Word, Excel, PowerPoint** : affichés sous forme d'aperçu du texte (paragraphes, tableaux, onglets,
diapositives) avec la même table ; à l'export, le document est anonymisé dans son format d'origine (mise en
forme conservée, étiquettes [P1]…) en appliquant les corrections : textes ajoutés à la main masqués partout,
données laissées visibles exclues. (Pas de zone dessinée ni de retrait « à un seul endroit » dans un Office.)

**Ajouter des documents en cours de relecture** : Fichier › Ouvrir ou glisser-déposer n’importe où
sur la fenêtre, « Anonymiser » déplié. Les nouveaux documents sont analysés et comparés
automatiquement : un nom trouvé dans un nouveau document est aussi masqué dans ceux déjà ouverts, avec le
même code. Les corrections déjà faites sont gardées (données laissées visibles, textes masqués « partout »
rejoués sur les nouveaux documents, zones dessinées).

« Exporter les documents » demande **le dossier d'export** (le dernier choisi est proposé), y produit les
documents (vrai caviardage pour les PDF) et y complète la clé de pseudonymes. On peut continuer à corriger et
exporter de nouveau.

**Remettre les vrais noms** : sélectionnez (ou déposez sur la fenêtre) les documents anonymisés **avec** la clé
`.json`, ensemble, depuis n'importe quel dossier. Word, Excel, PowerPoint, textes, et désormais aussi les PDF et
images caviardés depuis la v30 (la clé garde la place de chaque bande) : les valeurs sont réécrites à
l'emplacement des bandes et la page de légende est retirée.

## Lecteur PDF (onglet)

Onglet **Lecteur PDF** : ouvrir (ou glisser) **plusieurs PDF** ; à gauche, chaque PDF est un dossier
repliable avec ses pages (case **Tout replier**, ✕ pour fermer), ou ses **signets** (sommaire : ajouter,
renommer, supprimer, clic pour y aller). Recherche, imprimer, enregistrer, ☰ **Menu** (Fichier, Édition,
Document, Affichage, Aller à).

**Lecteur PDF par défaut** : à l'installation, case « Proposer Liasse pour ouvrir les PDF » (cochée) ; ensuite
Document > ★ *Lecteur PDF par défaut* (Windows : choisir « Liasse » puis
« Toujours » dans la fenêtre de Windows ; Mac : fait directement). Un PDF ouvert depuis l'Explorateur ou le
Finder s'ouvre **dans la fenêtre déjà ouverte** (une seule fenêtre), à la page où on l'avait laissé ;
« Imprimer » du clic droit de Windows passe par la boîte d'impression habituelle.

- **Lire** : page n / N et boutons ⏮ ◀ ▶ ⏭, Page préc./suiv., Début/Fin, ← →, zoom (+ −, Ctrl + molette),
  **Affichage** : ajuster à la largeur, page entière, taille réelle, **deux pages côte à côte**, **mode nuit**
  (fond noir, couleurs gardées), **présentation plein écran** (F5). Liens cliquables (Retour arrière pour
  revenir), fichiers **récents** (▾ à côté d'Ouvrir), PDF **protégés par mot de passe** (demandé à l'ouverture,
  gardé à l'enregistrement).
- **Sélectionner et copier** : glisser sur le texte (double-clic : un mot, triple-clic : la ligne, Maj+clic :
  étendre, Ctrl+A : toute la page), Ctrl+C ; clic droit sur la sélection : copier, surligner, souligner,
  barrer, chercher.
- **Annoter** (palette d'outils à gauche des pages, pastille de couleur et d'épaisseur en bas) : 🖍 surligner,
  souligner, barrer, 💬 note, T texte, ✏ dessin à main levée, cadre, cercle, flèche, ▣ **tampons** (Approuvé,
  Payé, Reçu le *date*…), ✍ **signature** (dessinée une fois à la souris, au pavé ou au stylet, gardée pour les
  documents suivants) ou image (logo, paraphe scanné). Avec l'outil Lire, **glisser** un commentaire, un tampon
  ou une signature le déplace ; un clic propose de le modifier, l'agrandir, le réduire ou le supprimer.
- **Annuler / Rétablir** (Ctrl+Z / Ctrl+Y) toutes les modifications, même la modification de texte.
- **Document** : propriétés (titre, auteur…), **copie plus légère** (images recompressées), **copie protégée par
  mot de passe** (AES 256, impression et copie autorisées ou non), export des pages en images PNG / JPEG.
- **Formulaires PDF** ordinaires : cases, boutons radio, listes de choix et zones de texte se remplissent d'un clic.

- **Organiser** : glisser une vignette pour déplacer la page (vers un autre PDF : la page y est copiée) ;
  clic droit sur une vignette : pivoter ↺ ↻, monter / descendre, page blanche, supprimer, insérer un PDF après.
  Boutons : pivoter, supprimer, page blanche, extraire des pages, insérer un PDF après la page affichée.
- **Commentaires** : outils 💬 Note, 🖍 Surligner (glisser sur le texte), T Ajouter du texte ; clic sur un
  commentaire pour le modifier ou le supprimer. Ce sont des annotations PDF standard (visibles partout).
- **✂ Fractionner** : cliquer à la hauteur voulue pour **couper la page en deux** pages, ou **ouvrir un espace**
  de 2, 5 ou 10 cm (la page s'allonge) pour écrire au milieu. Aussi au clic droit sur une page.
- **OCR : rendre cherchable** ajoute le texte lu sous les pages scannées (sélection, copie et recherche).
  L'OCR lit l'image d'origine du scan, agrandie en douceur jusqu'à 300 points par pouce : les fax et scans en
  basse résolution sont bien mieux lus. La lecture est ensuite **relue en français** (`ocr_fr.py`) avec le
  vocabulaire du modèle français (700 000 formes, noms propres compris) et l'image elle-même : virgule lue comme
  un point (pas de point avant une minuscule ou un code postal), « ; » lu « : » (la virgule du bas descend sous
  la ligne), lettres confondues (localion → location, Pau] → Paul), accent perdu (porte → porté, s'il est sur
  l'image), « où » sans accent sur l'image → « ou », majuscule de même forme qu'une minuscule (Sera → sera),
  « Il » mal lu (ll, 11), nombre lu comme des lettres et relu seul en noir et blanc (SSD → 850), « 1er »,
  décimales (254.80 euros → 254,80). Un nom propre n'est jamais remplacé par un mot courant (l'anonymisation
  doit le reconnaître). Sur 75 scans d'essai (fax 100 dpi, JPEG très compressé, flou, 7 points, page penchée…) :
  99,96 % des mots justes, ponctuation comprise.
- **☑ Formulaire, comme dans Excel** : dessinez une case (ou cliquez) et choisissez **case à cocher** (= VRAI /
  FAUX), **cellule** (texte ou nombre) ou **cellule formule**. Chaque case a un nom (C1, C2…, renommable : les
  formules suivent) utilisable dans des formules à la française : `=SI(C1=0;SOMME(C2;C3);0)`, `=C2*C3`,
  `=SOMME(C1:C4)`, `=SI(ET(C1;C4>100);"Oui";"Non")`, `=ARRONDI(C2/3;1)&" €"`. Fonctions : SI, SOMME, PRODUIT,
  MOYENNE, MIN, MAX, ET, OU, NON, ABS, ARRONDI, ESTVIDE, CONCAT (noms anglais acceptés). Le calcul se fait dans
  Liasse **et** dans Acrobat ou tout lecteur qui calcule les formulaires (la formule y est traduite).
  En mode Lire : clic sur une case pour la cocher, sur une cellule pour la remplir.

**Modifier le texte** (police d'origine conservée) : survolez une ligne et cliquez.
- Page numérique : le texte est réécrit avec la police **intégrée au PDF**, même taille et même couleur ; si elle
  ne contient pas un caractère (polices « sous-ensemble »), la même police installée sur l'ordinateur est
  utilisée (Calibri, Arial, Times… ou leur équivalent libre), sinon une police standard de même style.
- Page scannée : **seuls les mots changés sont retouchés** — le début de la ligne n'est pas touché, les mots
  suivants sont recopiés tels quels (décalés si le texte s'allonge), la ligne d'écriture est suivie même si le
  scan est de travers, l'effacement reprend le grain du papier voisin, et un scan noir et blanc reste noir et
  blanc. Les mots changés sont écrits **avec les lettres mêmes de la page** : chaque lettre du scan est découpée (OCR lettre par lettre, silhouette vérifiée) et
  recopiée avec son encre, son grain et ses défauts — un document en mauvais état reste en mauvais état. Les
  lettres absentes de la page sont dessinées dans la police de l'ordinateur **la plus ressemblante** (taille des
  minuscules et des majuscules mesurée sur la page, bord adouci comme l'encre scannée).

## Personnaliser et mettre à jour

Bouton **⚙ Personnaliser** (en haut à droite) : mode clair, sombre ou comme le système ; 8 couleurs ou une
couleur au choix ; police moderne ou élégante (Garamond) ; taille du texte ; angles droits ou arrondis ;
ombres. Les changements s'appliquent tout de suite et sont gardés (`%APPDATA%\Anonymiseur\apparence.json`).

**Mises à jour intégrées** : au démarrage, Liasse demande à la page Releases s'il existe une version
plus récente (seule cette question est posée : aucun document ni aucune donnée n'est envoyé ; désactivable
dans Personnaliser). Si oui, une bannière propose « Télécharger et installer » : le fichier est téléchargé,
son empreinte SHA-256 vérifiée, puis installé par-dessus (Windows : l'application se ferme et se rouvre ;
Mac : l'image disque s'ouvre, glisser l'application dans Applications).

## Ce qui est nettoyé en plus du texte visible (Word, Excel, PowerPoint)

Propriétés du fichier (standard, étendues et **personnalisées**), aperçu de la 1re page, auteurs des
commentaires et révisions, personnes (`people.xml`), réservation en écriture Excel, textes de remplacement
et noms des images, **métadonnées EXIF/XMP des images** (GPS, appareil, auteur), **texte écrit dans les
images** (lu par OCR et caviardé), chemins contenant le nom d'utilisateur (modèle, liens, publipostage,
connexions de données), caches des tableaux croisés dynamiques, liaisons externes, listes de validation,
balises PowerPoint, métadonnées SharePoint/OneDrive. Pour finir, chaque donnée repérée est recherchée et
remplacée **partout** dans le fichier (texte et attributs), et un contrôle signale ce qui resterait.
**Logos, signatures, tampons** : masqués par défaut (option « Garder les logos… visibles » pour les
laisser). Word/Excel/PowerPoint : images des en-têtes, pieds de page et masques de diapositives, et petites
images du corps (moins de ≈ 7,5 × 5 cm), remplacées par un aplat gris de même taille. PDF : petites images
couvertes d'une bande « LG ». Les grandes images (photos, graphiques) restent ; les logos vectoriels (EMF,
dessins PDF) et ceux inclus dans une page scannée ne sont pas détectés.
Les PDF sont déjà nettoyés (métadonnées, XMP, pièces jointes, formulaires, annotations, texte caché).

## Fabrication

Chaque modification poussée sur `main` déclenche la fabrication sur un serveur Windows de GitHub
(`.github/workflows/installateur-windows.yml`) :

1. installation des bibliothèques, du modèle spaCy `fr_core_news_md` et de Tesseract + français ;
2. emballage avec PyInstaller (`fabriquer.py`) ;
3. **autotest** de l'application fabriquée sur des documents fictifs (`autotest.py`) — la publication
   est bloquée si un nom reste lisible, si un montant disparaît ou si la remise en clair échoue ;
4. installateur Inno Setup (`installateur.iss`), publié sur la page Releases sous le numéro de
   version de `version.py`.

Les branches `claude/**` sont fabriquées et testées de la même façon, sans publication.

## Fichiers

| Fichier | Rôle |
|---|---|
| `anonymiser.py` | Moteur (détection, caviardage, clé de pseudonymes, remise en clair) |
| `theme.py` | Apparence personnalisable : palette, cartes arrondies avec ombre, boutons, interrupteurs |
| `maj.py` | Mises à jour intégrées (vérification, téléchargement vérifié, installation) |
| `comptable.py` | Vocabulaire du plan comptable général (bilans, liasses) : jamais pris pour des noms |
| `edition_pdf.py` | Lecteur PDF : modification du texte (police d'origine), OCR, pages |
| `lecteur_pdf.py` | Onglet « Lecteur PDF » (navigation, sélection, annotations, signatures, signets…) |
| `ecriture_scan.py` | Écriture sur un scan avec les lettres mêmes de la page (police, encre, usure mesurées) |
| `ocr_fr.py` | Relecture de l'OCR en français (ponctuation, lettres confondues, accents, nombres) |
| `mots_frequents.txt.gz` | Mots français courants (liste du modèle français de Tesseract, tessdata, licence Apache 2.0) |
| `systeme_pdf.py` | Lecteur PDF par défaut : une seule fenêtre, association des PDF, impression |
| `formulaires.py` | Formules façon Excel des formulaires PDF (calcul et traduction en JavaScript PDF) |
| `relecture.py` | Relecture de plusieurs PDF : bandes, table commune, ajouts à la main, export |
| `lecteur.py` | Fenêtre de relecture (pages, bandes en direct, table de correspondance) |
| `metadonnees.py` | Nettoyage des métadonnées et zones cachées des fichiers Office, balayage final |
| `interface.py` | Fenêtre avec glisser-déposer |
| `lancer.py` | Point d'entrée de l'application installée |
| `autotest.py` | Contrôle automatique (`Anonymiseur.exe --autotest journal.txt`) |

⚠️ Ne jamais ajouter de document réel ni de fichier `cle_pseudonymes_*.json` dans ce dépôt.
