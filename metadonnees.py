"""Nettoyage en profondeur des fichiers Office (Word, Excel, PowerPoint) : tout ce qui n'est pas le texte
visible mais peut trahir une personne.

  - aperçu de la 1re page (docProps/thumbnail.*), supprimé ;
  - propriétés du fichier : standard (auteur, catégorie, statut…), étendues (société, responsable,
    modèle avec chemin « C:\\Users\\jdupont\\… », titres des diapositives/onglets) et PERSONNALISÉES ;
  - auteurs partout (commentaires, révisions, personnes « people.xml », réservation en écriture Excel…) ;
  - textes de remplacement et noms des images (« Photo Jean Dupont.jpg ») ;
  - métadonnées des images incorporées (EXIF : GPS, appareil, auteur ; XMP ; IPTC), sans les réencoder ;
  - chemins de fichiers et noms d'utilisateur (liens, modèle attaché, publipostage, connexions de données) ;
  - Excel : caches des tableaux croisés (copie des données d'origine !), liaisons externes, listes
    de validation, connexions (identifiants) ;
  - PowerPoint : balises, noms de sections, diaporamas personnalisés ;
  - métadonnées SharePoint / OneDrive (customXml) ;
  - balayage final : chaque donnée déjà repérée dans le lot est remplacée partout où elle reste
    (texte ET attributs de toutes les parties XML), puis contrôle de ce qui reste lisible.

Ce module ne dépend que de lxml ; le moteur lui passe une fonction d'anonymisation de texte.
"""
import re
import struct
import unicodedata

NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"

# Attributs qui portent un nom de personne, quel que soit l'espace de noms
ATTR_AUTEUR = {"author": "Anonyme", "initials": "A", "userId": "Anonyme", "userName": "Anonyme",
               "providerId": "None", "lastModifiedBy": "Anonyme", "creator": "Anonyme",
               "createdBy": "Anonyme", "modifiedBy": "Anonyme", "reservationPassword": None}
# Attributs de texte libre (descriptions, titres, invites) : anonymisés comme du texte
ATTR_TEXTE = {"descr", "title", "alt", "prompt", "promptTitle", "error", "errorTitle", "tooltip",
              "description", "caption", "comment", "label", "screenTip"}
# Attributs techniques jamais touchés par le balayage final (identifiants, références, styles)
ATTR_TECHNIQUES = {"id", "Id", "embed", "link", "r", "ref", "sqref", "spid", "style", "styleId", "type",
                   "Type", "Target", "TargetMode", "PartName", "ContentType", "Extension", "uri", "Requires",
                   "Ignorable", "rsid", "rsidR", "rsidRDefault", "rsidP", "rsidRPr", "rsidDel", "rsidSect",
                   "rsidTr", "paraId", "textId", "durableId", "guid", "numFmtId", "fontId", "fillId",
                   "borderId", "xfId", "applyNumberFormat", "val", "name", "sheet"}
# Textes jamais touchés par le balayage final : formules et noms définis (références d'onglets)
TEXTES_TECHNIQUES = {"f", "definedName", "instrText"}
PROPRIETES_PERSONNES = re.compile(r"(?i)auteur|author|owner|propri[ée]taire|client|contact|e-?mail|courriel|"
                                  r"manager|responsable|r[ée]dacteur|r[ée]dig|valid|approb|approv|signataire|"
                                  r"user|utilisateur|creat|cr[ée][ée] par|modifi|editor|[ée]diteur|"
                                  r"destinataire|personne|person|name|nom|t[ée]l[ée]phone|phone|adresse|"
                                  r"address|dossier|matter|affaire")
ELEMENTS_SHAREPOINT_PERSONNES = {"DisplayName", "AccountId", "AccountType", "Email", "UserInfo", "LookupValue",
                                 "UserName", "Author", "Editor", "Owner"}
EXT_IMAGE_NOM = re.compile(r"(?i)\.(jpe?g|png|gif|bmp|tiff?|heic|webp|emf|wmf|svg|pdf|docx?|xlsx?|pptx?)\b")
CHEMIN_UTILISATEUR = re.compile(r"(?i)([\\/](?:Users|Utilisateurs|Documents and Settings|home|Benutzer)[\\/]+)"
                                r"([^\\/:*?\"<>|]+)")
ONEDRIVE = re.compile(r"(?i)(OneDrive|SharePoint|Dropbox|Google Drive)\s*[-–]\s*[^\\/]+")
IDENTIFIANTS_CONNEXION = re.compile(r"(?i)\b(user id|uid|user|username|password|pwd|initial catalog|"
                                    r"data source|server|database)\s*=\s*[^;\"]*")


def localname(nom):
    return nom.rsplit("}", 1)[-1] if isinstance(nom, str) else ""


def nettoyer_chemin(texte):
    """« C:\\Users\\jdupont\\OneDrive - Cabinet X\\Modèles\\lettre.dotx » -> sans utilisateur ni société."""
    if not texte:
        return texte
    texte = CHEMIN_UTILISATEUR.sub(r"\1Anonyme", texte)
    texte = ONEDRIVE.sub(r"\1", texte)
    return texte


def sans_accents(texte):
    return "".join(unicodedata.normalize("NFD", c)[0] for c in texte)


# ------------------------------------------------------------------ images

def nettoyer_image(donnees):
    """Retire EXIF / XMP / IPTC / commentaires d'une image JPEG ou PNG sans la réencoder
    (aucune perte de qualité). Renvoie les octets nettoyés (ou les mêmes si format inconnu)."""
    try:
        if donnees[:2] == b"\xff\xd8":
            return _jpeg_sans_meta(donnees)
        if donnees[:8] == b"\x89PNG\r\n\x1a\n":
            return _png_sans_meta(donnees)
    except (IndexError, struct.error, ValueError):
        pass
    return donnees


def _jpeg_sans_meta(d):
    sortie, i = bytearray(d[:2]), 2
    while i + 4 <= len(d):
        if d[i] != 0xFF:
            break
        marqueur = d[i + 1]
        if marqueur == 0xDA:  # début des données de l'image : tout le reste est copié
            sortie += d[i:]
            return bytes(sortie)
        if marqueur in (0x01,) or 0xD0 <= marqueur <= 0xD7:
            sortie += d[i:i + 2]
            i += 2
            continue
        longueur = struct.unpack(">H", d[i + 2:i + 4])[0]
        segment = d[i:i + 2 + longueur]
        # APP1 (EXIF, XMP), APP13 (IPTC / Photoshop), COM (commentaire) : retirés.
        # APP0 (JFIF), APP2 (profil couleur ICC), APP14 (Adobe, couleurs) : gardés.
        if not (marqueur in (0xE1, 0xED, 0xFE) or 0xE3 <= marqueur <= 0xEC or marqueur == 0xEF):
            sortie += segment
        i += 2 + longueur
    return d  # structure inattendue : on ne touche à rien


def _png_sans_meta(d):
    sortie, i = bytearray(d[:8]), 8
    while i + 12 <= len(d):
        longueur = struct.unpack(">I", d[i:i + 4])[0]
        type_ = d[i + 4:i + 8]
        bloc = d[i:i + 12 + longueur]
        if type_ not in (b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"):
            sortie += bloc
        i += 12 + longueur
        if type_ == b"IEND":
            return bytes(sortie)
    return d


# ------------------------------------------------------------------ paquet Office

class Nettoyeur:
    def __init__(self, paquet, anonymiser_texte, connus):
        """paquet : PaquetOffice (contenu, infos, lire, noms, xml) ;
        anonymiser_texte : texte -> texte anonymisé ; connus : [(valeur, étiquette)] déjà repérés."""
        self.p = paquet
        self.anon = anonymiser_texte
        self.connus = connus
        self.total = 0

    def texte(self, valeur):
        if not valeur or not valeur.strip():
            return valeur
        nouveau = self.anon(valeur)
        if nouveau != valeur:
            self.total += 1
        return nouveau

    def xml(self, nom):
        try:
            return self.p.lire(nom)
        except Exception:  # noqa: BLE001 — partie non XML ou mal formée (certains VML)
            return None

    def parties_xml(self):
        return [n for n in self.p.contenu if re.search(r"\.(xml|rels|vml)$", n, re.IGNORECASE)]

    def supprimer(self, nom):
        """Retire une partie du paquet, sa déclaration de type et les relations qui la visent."""
        self.p.contenu.pop(nom, None)
        self.p.xml.pop(nom, None)
        self.p.infos = [i for i in self.p.infos if i.filename != nom]
        types = self.xml("[Content_Types].xml")
        if types is not None:
            for e in list(types):
                if e.get("PartName", "").lstrip("/") == nom:
                    types.remove(e)
        for rels in self.p.noms(r"(.*/)?_rels/[^/]*\.rels"):
            racine = self.xml(rels)
            if racine is None:
                continue
            for rel in list(racine):
                cible = rel.get("Target", "")
                if rel.get("TargetMode") != "External" and cible.lstrip("/").endswith(nom.split("/")[-1]) \
                        and nom.split("/")[-1].startswith("thumbnail"):
                    racine.remove(rel)

    # ---------------------------------------------------------------- étapes

    def tout(self):
        self.apercu()
        self.proprietes()
        self.custom_xml()
        self.attributs()
        self.relations()
        self.word()
        self.excel()
        self.powerpoint()
        self.images()
        self.balayage_final()
        return self.total

    def apercu(self):
        for nom in self.p.noms(r"docProps/thumbnail\.\w+"):
            self.supprimer(nom)
            self.total += 1

    def proprietes(self):
        core = self.xml("docProps/core.xml") if "docProps/core.xml" in self.p.contenu else None
        if core is not None:
            for e in core:
                n = localname(e.tag)
                if n in ("creator", "lastModifiedBy", "keywords", "description", "category", "contentStatus",
                         "identifier", "language", "version") and e.text:
                    e.text = ""
                    self.total += 1
                elif n in ("title", "subject") and e.text:
                    e.text = self.texte(e.text)
        app = self.xml("docProps/app.xml") if "docProps/app.xml" in self.p.contenu else None
        if app is not None:
            for e in app.iter():
                n = localname(e.tag)
                if n in ("Company", "Manager", "HyperlinkBase") and e.text:
                    e.text = ""
                    self.total += 1
                elif n == "Template" and e.text:
                    e.text = re.split(r"[\\/]", nettoyer_chemin(e.text))[-1]
                elif n == "lpstr" and e.text:  # titres des diapositives, onglets, parties
                    e.text = self.texte(e.text)
        custom = self.xml("docProps/custom.xml") if "docProps/custom.xml" in self.p.contenu else None
        if custom is not None:
            for prop in custom:
                nom = prop.get("name") or ""
                for valeur in prop.iter():
                    if valeur is prop or not valeur.text:
                        continue
                    if PROPRIETES_PERSONNES.search(nom) or "@" in valeur.text:
                        valeur.text = ""
                        self.total += 1
                    else:
                        valeur.text = nettoyer_chemin(self.texte(valeur.text))

    def custom_xml(self):
        """Métadonnées SharePoint / OneDrive / formulaires (customXml/item*.xml)."""
        for nom in self.p.noms(r"customXml/item\d*\.xml"):
            racine = self.xml(nom)
            if racine is None:
                continue
            for e in racine.iter():
                if not isinstance(e.tag, str):
                    continue
                if localname(e.tag) in ELEMENTS_SHAREPOINT_PERSONNES and e.text and e.text.strip():
                    e.text = "Anonyme"
                    self.total += 1
                elif e.text and e.text.strip():
                    e.text = nettoyer_chemin(self.texte(e.text))

    def attributs(self):
        """Auteurs, textes de remplacement et noms d'objets, dans toutes les parties XML."""
        for nom in self.parties_xml():
            racine = self.xml(nom)
            if racine is None:
                continue
            for e in racine.iter():
                if not isinstance(e.tag, str):
                    continue
                balise = localname(e.tag)
                for attr, valeur in list(e.attrib.items()):
                    n = localname(attr)
                    if n in ATTR_AUTEUR and valeur:
                        remplacement = ATTR_AUTEUR[n]
                        if remplacement is None:
                            del e.attrib[attr]
                        elif valeur != remplacement:
                            e.set(attr, remplacement)
                            self.total += 1
                    elif n in ATTR_TEXTE and valeur:
                        e.set(attr, nettoyer_chemin(self.texte(valeur)))
                    elif n == "name" and balise in ("cNvPr", "docPr") and valeur:
                        # Nom d'image : souvent le nom du fichier d'origine (« Photo Jean Dupont.jpg »).
                        # Les noms de formes ordinaires (« Footer Placeholder 5 ») sont laissés ;
                        # le balayage final y remplace les noms déjà repérés.
                        if EXT_IMAGE_NOM.search(valeur):
                            e.set(attr, "Image")
                            self.total += 1
                if balise == "imagedata":  # VML : titre = nom du fichier d'origine
                    for attr in list(e.attrib):
                        if localname(attr) == "title":
                            e.set(attr, "Image")

    def relations(self):
        for nom in self.p.noms(r"(.*/)?_rels/[^/]*\.rels"):
            racine = self.xml(nom)
            if racine is None:
                continue
            for rel in racine:
                if rel.get("TargetMode") == "External" and rel.get("Target"):
                    rel.set("Target", nettoyer_chemin(self.texte(rel.get("Target"))))

    def word(self):
        if "word/settings.xml" in self.p.contenu:
            racine = self.xml("word/settings.xml")
            for e in racine.iter():
                n = localname(e.tag)
                if n == "docVar":
                    for attr in e.attrib:
                        if localname(attr) == "val":
                            e.set(attr, nettoyer_chemin(self.texte(e.get(attr))))
                elif n in ("connectString", "query", "dataSource", "udl", "src"):
                    for attr in e.attrib:
                        if localname(attr) == "val":
                            e.set(attr, IDENTIFIANTS_CONNEXION.sub(r"\1=", nettoyer_chemin(e.get(attr))))
        # Glossaire (blocs de construction / QuickParts) : textes anonymisés
        from_t = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
        for nom in self.p.noms(r"word/glossary/[^/]+\.xml"):
            racine = self.xml(nom)
            if racine is not None:
                for t in racine.iter(from_t):
                    if t.text:
                        t.text = self.texte(t.text)

    def excel(self):
        if "xl/workbook.xml" in self.p.contenu:
            for e in self.xml("xl/workbook.xml").iter():
                n = localname(e.tag)
                if n == "absPath" and e.get("url"):
                    e.set("url", nettoyer_chemin(e.get("url")))
                elif n == "fileSharing" and e.get("userName"):
                    e.set("userName", "Anonyme")
                elif n == "definedName" and e.get("comment"):
                    e.set("comment", self.texte(e.get("comment")))
        if "xl/connections.xml" in self.p.contenu:
            for e in self.xml("xl/connections.xml").iter():
                for attr in ("connection", "command", "sourceFile", "odcFile", "url", "name", "description"):
                    if e.get(attr):
                        v = IDENTIFIANTS_CONNEXION.sub(r"\1=", nettoyer_chemin(e.get(attr)))
                        e.set(attr, self.texte(v) if attr in ("name", "description") else v)
        # Tableaux croisés dynamiques : le cache contient une COPIE des données d'origine
        for nom in self.p.noms(r"xl/pivotCache/pivotCache(Definition|Records)\d*\.xml"):
            racine = self.xml(nom)
            if racine is None:
                continue
            for e in racine.iter():
                n = localname(e.tag)
                if n == "s" and e.get("v"):
                    e.set("v", self.texte(e.get("v")))
                elif n == "pivotCacheDefinition":
                    e.set("refreshOnLoad", "1")  # Excel recalcule le tableau à l'ouverture
                elif n == "cacheField" and e.get("caption"):
                    e.set("caption", self.texte(e.get("caption")))
        for nom in self.p.noms(r"xl/pivotTables/pivotTable\d*\.xml"):
            racine = self.xml(nom)
            for e in racine.iter() if racine is not None else []:
                if localname(e.tag) == "item" and e.get("n"):
                    e.set("n", self.texte(e.get("n")))
        # Liaisons vers d'autres classeurs : valeurs mises en cache
        for nom in self.p.noms(r"xl/externalLinks/externalLink\d*\.xml"):
            racine = self.xml(nom)
            for e in racine.iter() if racine is not None else []:
                if localname(e.tag) == "v" and e.text and not re.fullmatch(r"[\d.,E+\-]+", e.text):
                    e.text = self.texte(e.text)
        # Listes de validation saisies en dur (« "Dupont,Martin" »)
        for nom in self.p.noms(r"xl/worksheets/sheet[^/]*\.xml"):
            racine = self.xml(nom)
            for e in racine.iter() if racine is not None else []:
                if localname(e.tag) == "formula1" and e.text and e.text.startswith('"'):
                    e.text = '"' + ",".join(self.texte(x) for x in e.text.strip('"').split(",")) + '"'
        # Historique d'un classeur partagé : noms des utilisateurs
        for nom in self.p.noms(r"xl/revisions/[^/]+\.xml|xl/usernames\.xml"):
            racine = self.xml(nom)
            for e in racine.iter() if racine is not None else []:
                if e.get("name") and localname(e.tag) == "userInfo":
                    e.set("name", "Anonyme")

    def powerpoint(self):
        for nom in self.p.noms(r"ppt/tags/[^/]+\.xml"):
            racine = self.xml(nom)
            for e in racine.iter() if racine is not None else []:
                if localname(e.tag) == "tag" and e.get("val"):
                    e.set("val", nettoyer_chemin(self.texte(e.get("val"))))
        if "ppt/presentation.xml" in self.p.contenu:
            for e in self.xml("ppt/presentation.xml").iter():
                if localname(e.tag) in ("section", "custShow") and e.get("name"):
                    e.set("name", self.texte(e.get("name")))

    def images(self):
        for nom in self.p.noms(r"(.*/)?media/[^/]+\.(jpe?g|png)|docProps/[^/]+\.(jpe?g|png)"):
            avant = self.p.contenu[nom]
            apres = nettoyer_image(avant)
            if apres != avant:
                self.p.contenu[nom] = apres
                self.total += 1

    def balayage_final(self):
        """Chaque donnée déjà repérée est remplacée partout où elle subsiste (texte et attributs)."""
        if not self.connus:
            return
        motifs = []
        for valeur, etiquette in sorted(self.connus, key=lambda x: -len(x[0])):
            mots = sans_accents(valeur).split()
            if mots:
                motifs.append((re.compile(r"(?<!\w)" + r"\s+".join(re.escape(m) for m in mots) + r"(?!\w)",
                                          re.IGNORECASE), etiquette, "@" in valeur))
        if not motifs:
            return
        rapide = re.compile("|".join(m.pattern for m, _, _ in motifs), re.IGNORECASE)

        def remplacer(texte):
            if not texte or not rapide.search(sans_accents(texte)):
                return texte
            for motif, etiquette, adresse_mail in motifs:
                plat = sans_accents(texte)  # même longueur que le texte d'origine
                morceaux, pos = [], 0
                for m in motif.finditer(plat):
                    vu = texte[m.start():m.end()]
                    if vu[:1].isalpha() and not vu[:1].isupper() and not adresse_mail:
                        continue  # écrit en minuscules : un mot ordinaire, pas le nom repéré
                    morceaux += [texte[pos:m.start()], etiquette]
                    pos = m.end()
                if morceaux:
                    self.total += 1
                    texte = "".join(morceaux) + texte[pos:]
            return texte

        for nom in self.parties_xml():
            if nom == "[Content_Types].xml":
                continue
            racine = self.xml(nom)
            if racine is None:
                continue
            for e in racine.iter():
                if not isinstance(e.tag, str):
                    continue
                if e.text and e.text.strip() and localname(e.tag) not in TEXTES_TECHNIQUES:
                    e.text = remplacer(e.text)
                if e.tail and e.tail.strip():
                    e.tail = remplacer(e.tail)
                for attr, valeur in list(e.attrib.items()):
                    if localname(attr) not in ATTR_TECHNIQUES and valeur and len(valeur) >= 3:
                        nouveau = remplacer(valeur)
                        if nouveau != valeur:
                            e.set(attr, nouveau)

    def restes(self):
        """Données repérées encore présentes quelque part dans le fichier (contrôle final)."""
        trouves = {}
        textes = {}
        for nom, octets in self.p.contenu.items():
            if nom in self.p.xml:
                from lxml import etree
                octets = etree.tostring(self.p.xml[nom], encoding="UTF-8")
            if re.search(r"\.(xml|rels|vml|txt)$", nom, re.IGNORECASE):
                textes[nom] = sans_accents(octets.decode("utf-8", "ignore"))
        for valeur, _ in self.connus:
            if len(valeur) < 4:
                continue
            motif = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(m) for m in sans_accents(valeur).split())
                               + r"(?!\w)")  # sensible à la casse : forme écrite comme un nom
            parties = [n for n, t in textes.items() if motif.search(t)]
            if parties:
                trouves[valeur] = parties
        return trouves


def nettoyer_paquet(paquet, anonymiser_texte, connus):
    """Nettoie un PaquetOffice en place ; renvoie (nombre d'éléments nettoyés, données encore lisibles)."""
    n = Nettoyeur(paquet, anonymiser_texte, connus)
    total = n.tout()
    return total, n.restes()


# ------------------------------------------------------------------ logos

EMU_LOGO_LARGEUR = 2_700_000   # ≈ 7,5 cm : au-delà, c'est une vraie illustration (photo, graphique)
EMU_LOGO_HAUTEUR = 1_800_000   # ≈ 5 cm
PARTIES_EN_TETE = re.compile(r"word/(header|footer)\d*\.xml|ppt/(slideMasters|slideLayouts)/[^/]+\.xml|"
                             r"xl/drawings/vmlDrawing[^/]*\.vml")


def _cible(nom_partie, cible):
    """Chemin, dans le paquet, d'une cible de relation relative à une partie."""
    import posixpath
    if cible.startswith("/"):
        return cible.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(nom_partie), cible))


def _relations(paquet, nom_partie):
    import posixpath
    from lxml import etree
    rels = posixpath.join(posixpath.dirname(nom_partie), "_rels", posixpath.basename(nom_partie) + ".rels")
    if rels not in paquet.contenu:
        return {}
    racine = etree.fromstring(paquet.contenu[rels])
    return {r.get("Id"): _cible(nom_partie, r.get("Target", "")) for r in racine
            if r.get("TargetMode") != "External"}


def images_logos(paquet):
    """Images qui sont vraisemblablement des logos, signatures ou tampons :
    - toutes celles des en-têtes / pieds de page (Word, Excel) et des masques de diapositives ;
    - dans le corps, les PETITES images (moins de ≈ 7,5 × 5 cm à l'affichage)."""
    from lxml import etree
    trouvees = set()
    for nom in list(paquet.contenu):
        rels = None
        if PARTIES_EN_TETE.fullmatch(nom):
            rels = _relations(paquet, nom)
            trouvees.update(c for c in rels.values() if "/media/" in c)
            continue
        if not re.fullmatch(r"word/document\.xml|ppt/slides/slide\d+\.xml|xl/drawings/drawing\d+\.xml", nom):
            continue
        rels = _relations(paquet, nom)
        try:
            racine = etree.fromstring(paquet.contenu[nom]) if nom not in paquet.xml else paquet.xml[nom]
        except etree.XMLSyntaxError:
            continue
        for e in racine.iter():
            if not isinstance(e.tag, str) or localname(e.tag) not in ("inline", "anchor", "pic", "oneCellAnchor",
                                                                     "twoCellAnchor", "absoluteAnchor"):
                continue
            tailles = [(int(x.get("cx", 0)), int(x.get("cy", 0))) for x in e.iter()
                       if isinstance(x.tag, str) and localname(x.tag) in ("extent", "ext") and x.get("cx")]
            blips = [v for x in e.iter() if isinstance(x.tag, str) and localname(x.tag) == "blip"
                     for k, v in x.attrib.items() if localname(k) == "embed"]
            if not tailles or not blips:
                continue
            cx, cy = tailles[0]
            if 0 < cx <= EMU_LOGO_LARGEUR and 0 < cy <= EMU_LOGO_HAUTEUR:
                trouvees.update(rels[b] for b in blips if b in rels)
    return {n for n in trouvees if n in paquet.contenu}


def aplat(donnees, nom):
    """Image de même taille et même format, entièrement grise (la mise en page ne bouge pas)."""
    import io
    if nom.lower().endswith(".svg"):
        return (b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="40" viewBox="0 0 100 40">'
                b'<rect width="100" height="40" fill="#505050"/></svg>')
    from PIL import Image
    with Image.open(io.BytesIO(donnees)) as img:
        format_ = img.format or "PNG"
        taille = img.size
    nouvelle = Image.new("RGB", taille, (80, 80, 80))
    tampon = io.BytesIO()
    nouvelle.save(tampon, format=format_ if format_ in ("PNG", "JPEG", "GIF", "BMP", "TIFF") else "PNG")
    return tampon.getvalue()


def biffer_logos(paquet):
    """Remplace les logos / signatures / tampons par un aplat gris. Renvoie le nombre d'images biffées."""
    n = 0
    paquet.logos_biffes = set()
    for nom in sorted(images_logos(paquet)):
        if re.search(r"\.(emf|wmf)$", nom, re.IGNORECASE):
            print(f"  ⚠ Logo vectoriel {nom.rsplit('/', 1)[-1]} (EMF/WMF) non masqué : vérifiez-le.")
            continue
        try:
            paquet.contenu[nom] = aplat(paquet.contenu[nom], nom)
            paquet.logos_biffes.add(nom)
            n += 1
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ Image {nom.rsplit('/', 1)[-1]} non masquée ({e}) : vérifiez-la.")
    return n
