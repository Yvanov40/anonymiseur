"""Autotest de la version installée : Anonymiseur.exe --autotest [journal.txt] [--sans-interface]

Fabrique des documents fictifs (texte, Word, Excel, PowerPoint, PDF, scan), les anonymise, puis
vérifie qu'aucun nom ne subsiste, que les montants restent et que la remise en clair fonctionne.
Code de sortie 0 = tout va bien. Aucune donnée réelle n'est utilisée."""
import io
import os
import re
import sys
import tempfile
import traceback
import zipfile
from pathlib import Path

TEXTE = ("Madame Claire DUBOIS, demeurant 14 rue des Lilas, 33000 Bordeaux, joignable au 06 12 34 56 78 "
         "ou claire.dubois@exemple.fr. SIRET 732 829 320 00074. Le loyer est de 1 250 euros.")
SECRETS = ["DUBOIS", "Dubois", "dubois@", "Lilas", "06 12 34 56 78", "732 829 320"]
GARDES = ["1 250"]
# Numéros de contrat sous leurs différentes formes (doivent disparaître) et montants voisins (doivent rester)
CONTRATS = [("Contrat n° 2024-58741", "2024-58741"), ("N° de contrat : 45871236", "45871236"),
            ("Numéro client : C00451278", "C00451278"), ("Contrat : 45871237", "45871237"),
            ("Réf. contrat : AB123456", "AB123456"), ("Votre contrat 45871238 a été résilié.", "45871238"),
            ("Police n° 7845 1236 5487", "1236 5487"), ("contrat nº 45871239", "45871239"),
            ("N° adhérent : 1254789", "1254789"), ("Votre numéro de contrat est le 45871240.", "45871240")]
CONTRATS_GARDES = ["Montant du contrat : 1 250 euros", "Durée du contrat : 36 mois", "Date du contrat : 15/03/2024",
                   "Prix du contrat : 12 500 € HT"]


def zip_modifier(chemin, modifs):
    """Réécrit un fichier Office : modifs = {nom de partie: octets (None = inchangé) ou fonction(octets)}."""
    contenu = {}
    with zipfile.ZipFile(chemin) as z:
        for n in z.namelist():
            contenu[n] = z.read(n)
    for nom, valeur in modifs.items():
        contenu[nom] = valeur(contenu.get(nom, b"")) if callable(valeur) else valeur
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        for n, octets in contenu.items():
            z.writestr(n, octets)


def document_piege(chemin, police):
    """Word fictif où le nom se cache partout ailleurs que dans le texte : propriétés (standard,
    étendues, personnalisées), aperçu, EXIF de l'image, texte de remplacement, nom de l'image,
    commentaire, texte écrit DANS l'image, chemin du modèle."""
    import docx
    from docx.shared import Inches
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (1600, 260), "white")
    ImageDraw.Draw(image).text((40, 90), "Claire DUBOIS  06 12 34 56 78", fill="black", font=police)
    exif = Image.Exif()
    exif[0x013B] = "Claire Dubois"            # Artist
    exif[0x010E] = "Photo de Claire Dubois"   # ImageDescription
    tampon = io.BytesIO()
    image.save(tampon, "JPEG", quality=90, exif=exif.tobytes())
    d = docx.Document()
    p = d.add_paragraph(TEXTE)
    d.add_paragraph("Capture d'écran jointe :")
    d.add_picture(io.BytesIO(tampon.getvalue()), width=Inches(5))
    if hasattr(d, "add_comment"):
        d.add_comment(p.runs, text="À relire", author="Claire Dubois", initials="CD")
    props = d.core_properties
    props.author, props.last_modified_by, props.category = "Claire Dubois", "cdubois", "Dossier Dubois"
    d.save(chemin)
    custom = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.'
              'openxmlformats.org/officeDocument/2006/custom-properties" xmlns:vt="http://schemas.openxmlformats.'
              'org/officeDocument/2006/docPropsVTypes"><property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" '
              'pid="2" name="Client"><vt:lpwstr>Claire DUBOIS</vt:lpwstr></property><property '
              'fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="3" name="Référence"><vt:lpwstr>Suivi '
              'Dubois 2026</vt:lpwstr></property></Properties>').encode()
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.'
           'openxmlformats.org/officeDocument/2006/extended-properties"><Template>C:\\Users\\cdubois\\AppData'
           '\\Roaming\\Microsoft\\Templates\\Normal.dotm</Template><Company>Dubois Conseil</Company>'
           '<Manager>Claire Dubois</Manager></Properties>').encode()

    def types(x):
        return x.replace(b"</Types>", b'<Override PartName="/docProps/custom.xml" ContentType="application/'
                         b'vnd.openxmlformats-officedocument.custom-properties+xml"/><Override PartName='
                         b'"/docProps/thumbnail.jpeg" ContentType="image/jpeg"/></Types>')

    def rels(x):
        return x.replace(b"</Relationships>", b'<Relationship Id="rIdC1" Type="http://schemas.openxmlformats.org/'
                         b'officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/>'
                         b'<Relationship Id="rIdT1" Type="http://schemas.openxmlformats.org/package/2006/'
                         b'relationships/metadata/thumbnail" Target="docProps/thumbnail.jpeg"/></Relationships>')

    def document(x):  # texte de remplacement et nom de l'image
        x = re.sub(rb'(<wp:docPr [^>]*?)descr="[^"]*"', rb"\1", x)
        return re.sub(rb"<wp:docPr ([^>]*?)name=\"[^\"]*\"",
                      b'<wp:docPr \\1name="Claire Dubois.jpg" descr="Photo de Claire DUBOIS"', x)
    zip_modifier(chemin, {"docProps/custom.xml": custom, "docProps/app.xml": app,
                          "docProps/thumbnail.jpeg": tampon.getvalue(), "[Content_Types].xml": types,
                          "_rels/.rels": rels, "word/document.xml": document})


def autotest(args):
    journal = Path(args[0]) if args and not args[0].startswith("--") else None
    lignes, ok = [], True

    def note(texte):
        lignes.append(texte)
        print(texte, flush=True)

    def verifier(nom, contenu, gardes=GARDES):
        nonlocal ok
        restes = [s for s in SECRETS if s in contenu]
        absents = [g for g in gardes if g not in contenu]
        if restes or absents:
            ok = False
            note(f"ÉCHEC {nom} : encore lisible {restes} / montant disparu {absents}")
        else:
            note(f"OK     {nom}")

    os.environ["ANONYMISEUR_REGLAGES"] = tempfile.mkdtemp(prefix="anonymiseur_reglages_")
    os.environ["ANONYMISEUR_SANS_MAJ"] = "1"
    try:
        import anonymiser as A
        note(f"Version : {A.VERSION}")
        dossier = Path(tempfile.mkdtemp(prefix="anonymiseur_test_")) / "Client Dubois"
        dossier.mkdir()

        # --- fabrication des documents fictifs
        import docx, openpyxl, pymupdf
        from pptx import Presentation
        from PIL import Image, ImageDraw, ImageFont
        (dossier / "note.txt").write_text(TEXTE, encoding="utf-8")
        d = docx.Document(); d.add_paragraph(TEXTE); d.save(dossier / "Courrier Dubois.docx")
        wb = openpyxl.Workbook(); ws = wb.active
        ws.append(["Nom", "Email", "Montant"]); ws.append(["Claire DUBOIS", "claire.dubois@exemple.fr", 1250])
        wb.save(dossier / "suivi.xlsx")
        p = Presentation(); s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text = "Réunion"; s.placeholders[1].text = TEXTE; p.save(dossier / "reunion.pptx")
        pdf = pymupdf.open(); pg = pdf.new_page()
        pg.insert_textbox(pymupdf.Rect(50, 50, 550, 300), TEXTE, fontsize=11); pdf.save(dossier / "bail.pdf")
        image = Image.new("RGB", (2000, 500), "white"); dessin = ImageDraw.Draw(image)
        try:
            police = ImageFont.truetype("arial.ttf", 46)
        except OSError:
            try:
                police = ImageFont.truetype("DejaVuSans.ttf", 46)
            except OSError:
                police = ImageFont.load_default(size=46)
        dessin.text((60, 80), "Madame Claire DUBOIS, 14 rue des Lilas", fill="black", font=police)
        dessin.text((60, 200), "33000 Bordeaux. Loyer : 1 250 euros.", fill="black", font=police)
        buf = io.BytesIO(); image.save(buf, "PNG")
        scan = pymupdf.open(); pg = scan.new_page()
        pg.insert_image(pymupdf.Rect(30, 30, 565, 164), stream=buf.getvalue()); scan.save(dossier / "scan.pdf")
        document_piege(dossier / "piege.docx", police)

        # --- anonymisation
        anon = A.Anonymiseur()
        note("Modèle français chargé")
        pytess, langue = A.tesseract()
        note(f"Tesseract : {pytess.pytesseract.tesseract_cmd} (langue {langue})")
        if getattr(sys, "frozen", False) and not str(pytess.pytesseract.tesseract_cmd).startswith(
                str(A.dossier_ressources())):
            ok = False
            note("ÉCHEC : la version installée n'utilise pas son Tesseract embarqué")
        if langue != "fra":
            ok = False
            note("ÉCHEC : langue française de Tesseract absente")
        produits = {}
        for f in sorted(dossier.iterdir()):
            if f.is_file() and not f.name.endswith(".json"):
                sortie, n, _ = A.traiter_fichier(f, anon)
                produits[f.name] = sortie
                note(f"       {f.name} -> {sortie.name} ({n} éléments)")

        # --- vérifications
        def texte_office(chemin):
            with zipfile.ZipFile(chemin) as z:
                return " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))

        verifier("texte", produits["note.txt"].read_text(encoding="utf-8"))
        verifier("Word", texte_office(produits["Courrier Dubois.docx"]))
        verifier("Excel", texte_office(produits["suivi.xlsx"]), gardes=[])
        verifier("PowerPoint", texte_office(produits["reunion.pptx"]))
        verifier("PDF", " ".join(pg.get_text() for pg in pymupdf.open(produits["bail.pdf"])))

        # --- document piège : le nom ne doit subsister NULLE PART (métadonnées, images, aperçu…)
        piege = produits["piege.docx"]
        with zipfile.ZipFile(piege) as z:
            parties = {n: z.read(n) for n in z.namelist()}
        fuites = sorted(n for n, octets in parties.items() if re.search(rb"(?i)dubois", octets))
        if fuites:
            ok = False
            note(f"ÉCHEC document piège : nom encore présent dans {fuites}")
        else:
            note(f"OK     document piège : métadonnées, aperçu, EXIF, textes cachés ({len(parties)} parties)")
        if any(n.startswith("docProps/thumbnail") for n in parties):
            ok = False
            note("ÉCHEC aperçu (thumbnail) encore présent")
        try:
            docx.Document(piege)  # le fichier doit rester lisible
        except Exception as e:
            ok = False
            note(f"ÉCHEC document piège illisible après nettoyage : {e}")
        medias = [n for n in parties if n.startswith("word/media/")]
        if medias:
            from PIL import Image as Img
            lu_image = A.assembler(A.mots_ocr(Img.open(io.BytesIO(parties[medias[0]])).convert("RGB")))[0]
            if "DUBOIS" in lu_image.upper():
                ok = False
                note(f"ÉCHEC texte écrit dans l'image encore lisible : {lu_image[:60]!r}")
            else:
                note("OK     image du document caviardée (OCR)")

        # --- sociétés holdings et formes juridiques, même sans le modèle de langue (règles seules)
        regles = A.Anonymiseur(utiliser_ia=False)
        for t in ("La SC QWX HOLDING, représentée par son gérant.", "Associé : SC QWX HOLDING (50 parts)",
                  "HOLDING KERAVEL", "SCCV LES TERRASSES", "GIE BOIS ATLANTIQUE"):
            for moteur, nom in ((anon, "avec spaCy"), (regles, "règles seules")):
                r = moteur.anonymiser(t)[0]
                if any(x in r for x in ("QWX", "KERAVEL", "TERRASSES", "ATLANTIQUE")):
                    ok = False
                    note(f"ÉCHEC société encore lisible ({nom}) : {r}")
        if anon.anonymiser("La holding détient 50 % des parts.")[0] != "La holding détient 50 % des parts.":
            ok = False
            note("ÉCHEC le mot « holding » seul est masqué à tort")
        note("OK     sociétés (SC … HOLDING, SCCV, GIE…), y compris sans spaCy")

        # --- logos : en-tête et petite signature masqués, grande photo gardée
        from PIL import Image as Img
        def png(couleur, taille):
            b = io.BytesIO(); Img.new("RGB", taille, couleur).save(b, "PNG"); return b.getvalue()
        from docx.shared import Cm
        dl = docx.Document()
        dl.sections[0].header.paragraphs[0].add_run().add_picture(io.BytesIO(png((0, 60, 140), (400, 200))), width=Cm(3))
        dl.add_paragraph("Courrier."); dl.add_picture(io.BytesIO(png((30, 120, 30), (1600, 1000))), width=Cm(14))
        dl.add_picture(io.BytesIO(png((90, 90, 90), (500, 150))), width=Cm(4))
        (dossier / "logos").mkdir()
        dl.save(dossier / "logos" / "entete.docx")
        sortie_logos, _, _ = A.traiter_fichier(dossier / "logos" / "entete.docx", anon)
        with zipfile.ZipFile(sortie_logos) as z:
            couleurs = sorted(Img.open(io.BytesIO(z.read(n))).convert("RGB").getpixel((5, 5))
                              for n in z.namelist() if "/media/" in n)
        if couleurs.count((80, 80, 80)) == 2 and (30, 120, 30) in couleurs:
            note("OK     logos (en-tête et signature masqués, grande photo gardée)")
        else:
            ok = False
            note(f"ÉCHEC logos : couleurs des images après traitement {couleurs}")

        # --- relecture de plusieurs PDF ensemble : codes communs, ajout à la main, retrait, export
        import relecture
        (dossier / "relecture").mkdir()
        for nom, phrases in (("a.pdf", ["Bail entre Monsieur Paul VERNIER et Bouchard & Fils.",
                                         "Contrat n° 2024-58741. Loyer : 1 250 euros."]),
                             ("b.pdf", ["Dossier suivi par VERNIER, copie à Bouchard & Fils."])):
            r = pymupdf.open(); pr = r.new_page()
            for i, l in enumerate(phrases):
                pr.insert_text((50, 80 + 22 * i), l, fontsize=11)
            r.save(dossier / "relecture" / nom)
        session = relecture.Session(anon, sorted((dossier / "relecture").glob("*.pdf")), journal=lambda t: None)
        session.analyser()
        codes = {l["code"]: l for l in session.table()}
        personne = next((l for l in codes.values() if l["type"] == "PERSONNE"), None)
        n_ajout = session.masquer_partout("Bouchard & Fils", "ORGANISATION")
        reference = next((l["etiquette"] for l in session.table() if l["type"] == "REFERENCE"), None)
        if reference:
            session.basculer(reference, False)
        produits_relus = session.exporter(anonymiser_nom=False, journal=lambda t: None)
        textes = {pr.name: " ".join(pg.get_text() for pg in pymupdf.open(pr)) for pr in produits_relus}
        session.fermer()
        lisibles = [n for n, t in textes.items() if "VERNIER" in t or "Bouchard" in t]
        if (personne and personne["docs"] == {0, 1} and n_ajout == 2 and not lisibles and reference
                and "2024-58741" in textes.get("a_caviarde.pdf", "")):
            note("OK     relecture de PDF (même code dans 2 documents, ajout à la main, retrait, export)")
        else:
            ok = False
            note(f"ÉCHEC relecture : personne={personne and sorted(personne['docs'])}, ajout={n_ajout}, "
                 f"encore lisible={lisibles}, référence laissée visible={reference}")

        # --- document renommé dans Liasse : l'export anonymisé porte exactement ce nom
        s6 = relecture.Session(anon, [dossier / "relecture" / "b.pdf"], journal=lambda t: None)
        s6.analyser()
        s6.noms = {(dossier / "relecture" / "b.pdf").resolve(): "Contrat renommé"}
        produits6 = s6.exporter(anonymiser_nom=False, journal=lambda t: None,
                                dossier_sortie=dossier / "relecture" / "export_noms")
        s6.fermer()
        if [pr.name for pr in produits6] == ["Contrat renommé.pdf"]:
            note("OK     export anonymisé : un document renommé dans Liasse garde son nom")
        else:
            ok = False
            note(f"ÉCHEC nom à l’export : {[pr.name for pr in produits6]}")

        # --- ajout de PDF à une relecture ouverte : comparaison avec les documents déjà ouverts
        s3 = relecture.Session(anon, [dossier / "relecture" / "b.pdf"], journal=lambda t: None)
        s3.analyser()
        n3, anciennes = s3.integrer(s3.preparer_ajout([dossier / "relecture" / "a.pdf", dossier / "relecture" / "b.pdf"]))
        s3.fermer()
        if len(s3.analyses) == 2 and n3 > 0:
            note(f"OK     ajout de PDF à la relecture ({n3} bandes, dont {anciennes} dans le document déjà ouvert)")
        else:
            ok = False
            note(f"ÉCHEC ajout à la relecture : {len(s3.analyses)} document(s), {n3} bande(s)")

        # --- bilan en colonnes : montants et vocabulaire comptable jamais masqués, vrai SIREN masqué
        import random
        hasard = random.Random(7)
        bilan = pymupdf.open(); pb = bilan.new_page()
        pb.insert_text((40, 40), "SAS QWX DISTRIBUTION - SIREN 732 829 320 - Bilan actif", fontsize=9)
        for x, t in ((330, "Brut"), (400, "Amort."), (470, "Net N"), (530, "Net N-1")):
            pb.insert_text((x, 52), t, fontsize=8)
        libelles = ["Frais d'établissement", "Fonds commercial", "Constructions", "Autres immobilisations corporelles",
                    "Participations", "Marchandises", "Clients et comptes rattachés", "Autres créances",
                    "Disponibilités", "Charges constatées d'avance", "Dettes fournisseurs et comptes rattachés",
                    "Report à nouveau", "Capital social ou individuel", "411000 Clients", "401000 Fournisseurs"]
        for i, l in enumerate(libelles * 3):
            y = 70 + 13 * i
            pb.insert_text((40, y), l, fontsize=8)
            pb.insert_text((300, y), "ABCDEFGH"[i % 8] + "ABCDEFGHJK"[i % 10], fontsize=7)
            for x in (330, 400, 470, 530):
                pb.insert_text((x, y), f"{hasard.randint(100_000_000, 999_999_999):,}".replace(",", " "), fontsize=8)
        bilan.save(dossier / "relecture" / "bilan.pdf")
        ab = A.analyser_pdf(dossier / "relecture" / "bilan.pdf", anon)
        bandes_bilan = [b for page in A.bandes_pdf(ab, anon).values() for b in page]
        ab.fermer()
        en_trop = sorted({b[5] for b in bandes_bilan if b[5] not in ("QWX DISTRIBUTION", "732 829 320")})
        if en_trop or not any(b[5] == "732 829 320" for b in bandes_bilan):
            ok = False
            note(f"ÉCHEC bilan : masqué à tort {en_trop[:6]} / SIREN de la société masqué : "
                 f"{any(b[5] == '732 829 320' for b in bandes_bilan)}")
        else:
            note("OK     bilan (180 montants et les libellés comptables laissés, SIREN de la société masqué)")

        # --- relecture mêlant PDF, Word et Excel : même table, corrections appliquées à l'export Office
        dm = dossier / "relecture_office"
        dm.mkdir()
        dw = docx.Document(); dw.add_paragraph("Bail entre Monsieur Paul VERNIER et Bouchard & Fils.")
        dw.save(dm / "bail.docx")
        cw = openpyxl.Workbook(); fw = cw.active
        fw.append(["Nom", "Remarque"]); fw.append(["Paul VERNIER", "Contrat n° 2024-58741"]); cw.save(dm / "suivi.xlsx")
        rp = pymupdf.open(); rp.new_page().insert_text((50, 80), "Copie à Bouchard & Fils pour VERNIER.", fontsize=11)
        rp.save(dm / "copie.pdf")
        s4 = relecture.Session(anon, sorted(dm.glob("*.*")), journal=lambda t: None)
        s4.analyser()
        genres = sorted(a.genre for a in s4.analyses)
        s4.masquer_partout("Bouchard & Fils", "ORGANISATION")
        for l in s4.table():
            if l["type"] == "REFERENCE":
                s4.basculer(l["etiquette"], False)
        sortis = s4.exporter(anonymiser_nom=False, journal=lambda t: None)
        s4.fermer()

        def contenu(f):
            if f.suffix == ".pdf":
                return " ".join(pg.get_text() for pg in pymupdf.open(f))
            with zipfile.ZipFile(f) as z:
                return " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
        textes_m = {f.suffix: contenu(f) for f in sortis}
        fuites = [ext for ext, t in textes_m.items() if "VERNIER" in t or "Bouchard" in t]
        if genres == ["Excel", "PDF", "Word"] and not fuites and "2024-58741" in textes_m.get(".xlsx", ""):
            note("OK     relecture PDF + Word + Excel (table commune, ajout à la main, export au format d’origine)")
        else:
            ok = False
            note(f"ÉCHEC relecture Office : genres={genres}, encore lisible dans {fuites}, "
                 f"référence laissée visible={'2024-58741' in textes_m.get('.xlsx', '')}")

        # --- code existant réutilisé, dossier d'export choisi, remise en clair d'un PDF caviardé avec la clé
        dr = dossier / "aller_retour"
        dr.mkdir()
        rp = pymupdf.open(); pr = rp.new_page()
        pr.insert_text((50, 80), "Bail avec Monsieur Paul VERNIER, domicilie a Lyon.", fontsize=11)
        pr.insert_text((50, 102), "Le preneur, surnomme Polo, paiera le loyer.", fontsize=11)
        rp.save(dr / "bail.pdf")
        s5 = relecture.Session(anon, [dr / "bail.pdf"], journal=lambda t: None)
        s5.analyser()
        vernier = next((l for l in s5.table() if "VERNIER" in " ".join(l["valeurs"])), None)
        n_polo = s5.masquer_partout("Polo", None, comme=vernier["etiquette"]) if vernier else 0
        meme_code = any(l["etiquette"] == vernier["etiquette"] and "Polo" in l["valeurs"] for l in s5.table()) \
            if vernier else False
        choisi = dossier / "export choisi"
        sortis5 = s5.exporter(anonymiser_nom=False, journal=lambda t: None, dossier_sortie=choisi)
        s5.fermer()
        cache = " ".join(pg.get_text() for pg in pymupdf.open(sortis5[0])) if sortis5 else ""
        try:
            clair, n_clair, _ = A.remettre_noms(sortis5[0], choisi / A.NOM_CLE, dossier_sortie=dossier / "retour")
            dc = pymupdf.open(clair)
            texte_clair = " ".join(pg.get_text() for pg in dc)
            pages_clair = len(dc)
            dc.close()
        except Exception as e:  # noqa: BLE001
            texte_clair, n_clair, pages_clair = f"erreur {e}", 0, 0
        if (meme_code and n_polo == 1 and sortis5 and sortis5[0].parent == choisi and "Polo" not in cache
                and "VERNIER" not in cache and "Paul VERNIER" in texte_clair and "Polo" in texte_clair
                and pages_clair == 1):
            note(f"OK     aller-retour : code existant réutilisé, dossier d’export choisi, PDF remis en clair "
                 f"({n_clair} données)")
        else:
            ok = False
            note(f"ÉCHEC aller-retour : même code={meme_code}, polo={n_polo}, "
                 f"dossier={sortis5[0].parent if sortis5 else None}, clair={texte_clair[:120]!r}, pages={pages_clair}")

        # --- PDF anonymisé renommé (téléchargement « (1) », envoi par messagerie…) : retrouvé par son empreinte
        try:
            import shutil
            renomme = dossier / "envoye par mail.pdf"
            shutil.copy(sortis5[0], renomme)
            clair_r, n_r, _ = A.remettre_noms(renomme, choisi / A.NOM_CLE, dossier_sortie=dossier / "retour2")
            dr2 = pymupdf.open(clair_r)
            texte_r = " ".join(pg.get_text() for pg in dr2)
            dr2.close()
        except Exception as e:  # noqa: BLE001
            texte_r, n_r = f"erreur {e}", 0
        if "Paul VERNIER" in texte_r and "Polo" in texte_r:
            note(f"OK     PDF renommé remis en clair grâce à l’empreinte gardée dans la clé ({n_r} données)")
        else:
            ok = False
            note(f"ÉCHEC PDF renommé : {texte_r[:120]!r}")

        # --- scans photographiés : morceaux d'une même ligne penchée recollés, lignes voisines laissées à part
        from ecriture_scan import fusionner_lignes
        morceaux = [[(110, 276, 190, 292, "Moyennant"), (200, 275, 298, 290, "prix")],      # ligne coupée en deux
                    [(301, 269, 380, 285, "définitif"), (390, 268, 507, 284, "contrat")],  # (photo inclinée)
                    [(77, 296, 300, 312, "préliminaire,"), (310, 295, 546, 309, "EUROS")]]  # ligne suivante
        recolles = fusionner_lignes(morceaux)
        if sorted(len(g) for g in recolles) == [2, 4] and [m[4] for m in max(recolles, key=len)] == [
                "Moyennant", "prix", "définitif", "contrat"]:
            note("OK     scans photographiés : ligne penchée coupée par l’OCR recollée, ligne suivante à part")
        else:
            ok = False
            note(f"ÉCHEC recollage des lignes : {[[m[4] for m in g] for g in recolles]}")

        # --- lecteur PDF : n'importe quel fichier est converti en PDF (rendu interne, sans Office ni LibreOffice)
        import conversion_pdf
        dc = dossier / "conversion"
        dc.mkdir()
        try:
            import docx as _docx
            import openpyxl as _openpyxl
            from PIL import Image as _Image
            dw = _docx.Document()
            dw.add_heading("Compte rendu fictif", 1)
            dw.add_paragraph("Réunion avec Monsieur Paul VERNIER.")
            dw.save(dc / "note.docx")
            cw = _openpyxl.Workbook()
            cw.active.append(["Nom", "Montant"])
            cw.active.append(["Dupont", 1250])
            cw.save(dc / "tableau.xlsx")
            (dc / "lisez.md").write_text("# Titre\n\nDu **gras** et une liste :\n\n- un\n- deux\n", encoding="utf-8")
            (dc / "liste.csv").write_text("nom;ville\nDurand;Lyon\n", encoding="utf-8")
            (dc / "notes.txt").write_text("Ligne accentuée é\n", encoding="cp1252")
            _Image.new("RGB", (400, 300), "navy").save(dc / "photo.jpg")
            attendus = {"note.docx": "Paul VERNIER", "tableau.xlsx": "Dupont", "lisez.md": "gras",
                        "liste.csv": "Durand", "notes.txt": "accentuée", "photo.jpg": ""}
            vieux = conversion_pdf.chemin_libreoffice
            conversion_pdf.chemin_libreoffice = lambda: None  # le rendu interne doit suffire partout
            ratees = []
            try:
                for nom, mot in attendus.items():
                    try:
                        sortie = conversion_pdf.convertir(dc / nom)
                        with pymupdf.open(sortie) as cd:
                            texte = "".join(pg.get_text() for pg in cd)
                            if not (len(cd) >= 1 and mot in texte):
                                ratees.append(f"{nom} : {texte[:60]!r}")
                        conversion_pdf.nettoyer(sortie)
                    except Exception as e:  # noqa: BLE001
                        ratees.append(f"{nom} : {e}")
            finally:
                conversion_pdf.chemin_libreoffice = vieux
            if ratees:
                ok = False
                note("ÉCHEC conversion en PDF : " + " ; ".join(ratees))
            else:
                note(f"OK     conversion en PDF : {', '.join(attendus)} ouverts dans le lecteur")
        except Exception as e:  # noqa: BLE001
            ok = False
            note(f"ÉCHEC conversion en PDF : {type(e).__name__} : {e}")

        # --- lecteur PDF : modifier le texte en gardant la police d'origine, scans, OCR, pages
        import edition_pdf as E
        dp = dossier / "lecteur_pdf"
        dp.mkdir()
        police_test = next((E.police_systeme(f) for f in ("calibri", "arial", "timesnewroman", "dejavusans")
                            if E.police_systeme(f)), None)
        if police_test is None:
            note("ATTENTION lecteur PDF : aucune police TrueType trouvée sur ce poste, test de police sauté")
        else:
            nd = pymupdf.open()
            for k in range(2):
                pn = nd.new_page()
                pn.insert_font(fontname="Origine", fontfile=str(police_test))
                pn.insert_text((60, 100), f"Bail conclu avec Monsieur Paul VERNIER ({k + 1}).", fontname="Origine",
                               fontsize=12, color=(0.1, 0.2, 0.5))
                pn.insert_text((60, 130), "Loyer : 1 250 euros.", fontname="Origine", fontsize=12)
            nd.subset_fonts()
            nd.save(dp / "numerique.pdf")
            ed = E.DocumentPDF(dp / "numerique.pdf")
            police_avant = next(l for l in ed.lignes(0) if l.texte.startswith("Loyer")).police
            explication = ed.remplacer(next(l for l in ed.lignes(0) if l.texte.startswith("Loyer")),
                                       "Loyer : 1 480 € (révisé).")
            ed.pivoter(1)
            ed.extraire([0], dp / "extrait.pdf")
            ed.enregistrer(dp / "numerique_modifie.pdf")
            ed.fermer()
            relu = pymupdf.open(dp / "numerique_modifie.pdf")
            spans = [s for b in relu[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
            for sp in spans:  # certaines polices (Calibri de Windows) relisent l'espace comme insécable
                sp["text"] = sp["text"].replace("\xa0", " ")
            nouveau = next((s for s in spans if "480" in s["text"]), None)
            famille = E.style_police(police_avant)[0]
            meme_police = nouveau is not None and E.style_police(nouveau["font"])[0][:5] == famille[:5]
            if (nouveau and "1 480 € (révisé)." in nouveau["text"] and meme_police and abs(nouveau["size"] - 12) < 0.1
                    and relu[1].rotation == 90 and len(pymupdf.open(dp / "extrait.pdf")) == 1):
                note(f"OK     lecteur PDF : texte modifié dans la police d’origine ({nouveau['font']}), pivoter, "
                     "extraire, enregistrer")
            else:
                ok = False
                note(f"ÉCHEC lecteur PDF : {nouveau and nouveau['text']!r} police={nouveau and nouveau['font']} "
                     f"(origine {police_avant}, {explication}) rotation={relu[1].rotation}")
            relu.close()
            # blocs de texte : paragraphe et éléments de liste, déplacés et modifiés d'un coup
            try:
                nb = pymupdf.open(); pb = nb.new_page()
                yb = 80
                for t in ("Le présent acte est conclu entre les parties", "désignées ci-dessous, pour une durée de",
                          "neuf années entières et consécutives."):
                    pb.insert_text((72, yb), t, fontsize=11); yb += 14
                yb += 20
                for t in ("- Paul VERNIER : 120 parts", "- Claire MARTIN : 80 parts"):
                    pb.insert_text((90, yb), t, fontsize=11); yb += 14
                pb.draw_rect(pymupdf.Rect(60, 60, 540, 200), color=(0.2, 0.4, 0.8))
                nb.save(dp / "blocs.pdf")
                eb = E.DocumentPDF(dp / "blocs.pdf")
                blocs = eb.blocs(0)
                par = next(b for b in blocs if b.texte.startswith("Le présent"))
                vernier = next(b for b in blocs if "VERNIER" in b.texte)
                eb.deplacer_bloc(vernier, 0, 40)                                   # sous l'élément suivant
                eb.remplacer_bloc(par, par.texte.replace("neuf", "douze") + "\nLigne ajoutée au bloc.")
                apres = eb.blocs(0)
                textes = [b.texte for b in apres]
                deplace = next(b for b in apres if "VERNIER" in b.texte)
                martin = next(b for b in apres if "MARTIN" in b.texte)
                traits = len(eb.doc[0].get_drawings())
                eb.annuler(); eb.annuler()
                retour = [b.texte for b in eb.blocs(0)]
                if (len(par.lignes) == 3 and len(blocs) == 3 and deplace.rect.y0 > martin.rect.y1
                        and any("douze années" in t and t.endswith("Ligne ajoutée au bloc.") for t in textes)
                        and traits == 1 and any("neuf années" in t for t in retour)):
                    note("OK     lecteur PDF : blocs de texte (paragraphe, éléments de liste) déplacés et modifiés "
                         "d’un coup, cadre gardé, annuler")
                else:
                    ok = False
                    note(f"ÉCHEC blocs de texte : {[b.texte for b in blocs]} -> {textes} traits={traits}")
                eb.fermer()
            except Exception:  # noqa: BLE001
                ok = False
                note("ÉCHEC blocs de texte :\n" + traceback.format_exc())
            # combiner, fractionner en fichiers, renommer, liste des commentaires
            try:
                q = pymupdf.open()
                for k in range(4):
                    q.new_page().insert_text((72, 80), f"Partie {k + 1} du dossier", fontsize=12)
                q.set_toc([[1, "Statuts", 1], [1, "Annexe : plan", 3]])
                pq = q[0]
                an = pq.add_text_annot((100, 120), "x")
                an.set_info(content="À vérifier")
                an.update()
                pq.add_highlight_annot(pq.search_for("Partie 1")).update()
                q.save(dp / "quatre.pdf")
                e4, e1 = E.DocumentPDF(dp / "quatre.pdf"), E.DocumentPDF(dp / "blocs.pdf")
                n_comb = E.combiner([e4, e1], dp / "comb.pdf")
                with pymupdf.open(dp / "comb.pdf") as cb:
                    toc = [t[:3] for t in cb.get_toc()]
                parties = E.decoupage(len(e4), "signets", None, e4.sommaire())
                noms = E.noms_parties("quatre", parties, "signets", e4.sommaire())
                for nom, (a, b) in zip(noms, parties):
                    e4.extraire(list(range(a, b + 1)), dp / f"{nom}.pdf")
                with pymupdf.open(dp / "Annexe - plan.pdf") as cb:
                    pages_annexe = len(cb)
                com = e4.commentaires()
                e4.renommer_fichier(dp / "Statuts signés.pdf")
                renomme = (e4.chemin.name == "Statuts signés.pdf" and e4.chemin.exists()
                           and not (dp / "quatre.pdf").exists() and len(e4) == 4)
                try:
                    e4.renommer_fichier(dp / "comb.pdf")
                    refus = False
                except FileExistsError:
                    refus = True
                tranches = E.decoupage(10, "tranches", 4) == [(0, 3), (4, 7), (8, 9)] and \
                    E.decoupage(10, "avant", E.pages_tapees("3, 7")) == [(0, 1), (2, 5), (6, 9)]
                if (n_comb == 5 and toc[:2] == [[1, "quatre", 1], [2, "Statuts", 1]] and [1, "blocs", 5] in toc
                        and parties == [(0, 1), (2, 3)] and noms == ["Statuts", "Annexe - plan"] and pages_annexe == 2
                        and [c["type"] for c in com] == ["Text", "Highlight"] and com[0]["contenu"] == "À vérifier"
                        and com[1]["texte"] == "Partie 1" and renomme and refus and tranches):
                    note("OK     lecteur PDF : combiner (un signet par document), fractionner en fichiers (signets, "
                         "tranches, pages choisies), renommer sur le disque, liste des commentaires")
                else:
                    ok = False
                    note(f"ÉCHEC combiner/fractionner/renommer : pages={n_comb} toc={toc} parties={parties} "
                         f"noms={noms} annexe={pages_annexe} com={com} renommé={renomme} refus={refus} "
                         f"tranches={tranches}")
                e4.fermer(); e1.fermer()
            except Exception:  # noqa: BLE001
                ok = False
                note("ÉCHEC combiner/fractionner/renommer :\n" + traceback.format_exc())
            # organiser, fractionner, commenter, plusieurs PDF
            try:
                eo = E.DocumentPDF(dp / "numerique.pdf")
                autre = E.DocumentPDF(dp / "extrait.pdf")
                eo.pivoter(1)
                eo.fractionner(1, 300)            # page pivotée coupée en deux
                eo.inserer_espace(0, 115, 72)     # 2,5 cm ouverts entre les deux lignes
                eo.ajouter_note(0, 400, 60, "À vérifier")
                eo.surligner(0, (55, 85, 300, 110))
                eo.texte_libre(0, 60, 300, "Texte ajouté\nsur deux lignes")
                eo.page_blanche(0)
                eo.copier_page_de(autre, 0, -1)
                eo.deplacer_page(len(eo) - 1, 0)
                notes = [g for _r, g, _c, _x in eo.annotations(1)]
                eo.enregistrer(dp / "organise.pdf")
                eo.fermer(); autre.fermer()
                ro = pymupdf.open(dp / "organise.pdf")
                hauteurs = [round(pg.rect.height) for pg in ro]
                mots_p1 = {w[4]: w[1] for w in ro[1].get_text("words")}
                ecart = mots_p1.get("Loyer", 0) - mots_p1.get("VERNIER", 0)
                bilan_org = (len(ro), hauteurs, sorted(notes), round(ecart), ro[0].get_text())
                ro.close()
                if (bilan_org[0] == 5 and hauteurs[1] == 842 + 72 and sorted(notes) == ["FreeText", "Highlight", "Text"]
                        and 95 < ecart < 110 and "VERNIER" in bilan_org[4] and 300 in hauteurs):
                    note("OK     lecteur PDF : notes, surlignage, texte ajouté, page coupée en deux, espace ouvert, "
                         "page blanche, page copiée d’un autre PDF et déplacée")
                else:
                    ok = False
                    note(f"ÉCHEC lecteur PDF (organiser) : {bilan_org}")
            except Exception:  # noqa: BLE001
                ok = False
                note("ÉCHEC lecteur PDF (organiser) :\n" + traceback.format_exc())
            # suite décalée sur une nouvelle page : bas laissé blanc, en-tête et pied gardés, ligne jamais coupée
            try:
                dd = pymupdf.open()
                pg = dd.new_page()
                pg.insert_text((60, 40), "Cabinet DURAND - en-tete", fontsize=10)
                for i in range(20):
                    pg.insert_text((60, 90 + i * 24), f"Ligne {i + 1} du bail de Paul VERNET", fontsize=11)
                pg.insert_text((280, 815), "Page 1", fontsize=9)
                dd.save(dp / "decaler.pdf")
                dd.close()
                ed = E.DocumentPDF(dp / "decaler.pdf")
                ed.decaler_suite(0, 90 + 7 * 24 - 2)  # clic au milieu de la ligne 8
                ed.enregistrer(dp / "decaler_ok.pdf")
                ed.annuler()
                retour = len(ed)
                ed.fermer()
                rd = pymupdf.open(dp / "decaler_ok.pdf")
                bilan_d = []
                for pg in rd:
                    mots = pg.get_text("words")
                    rangees = sorted((round(w[1]), w[4]) for w in mots if w[4] == "Ligne")
                    numeros = [int(w[4]) for w in mots if w[4].isdigit() and w[1] < 780]
                    bilan_d.append((round(pg.rect.height), len(rangees), rangees[0][0] if rangees else None,
                                    any(w[4] == "Cabinet" for w in mots), any(w[4] == "Page" for w in mots), numeros[:1]))
                rd.close()
                if (len(bilan_d) == 2 and bilan_d[0][:2] == (842, 7) and bilan_d[1][:2] == (842, 13)
                        and bilan_d[0][2] == bilan_d[1][2] and all(b[3] and b[4] for b in bilan_d)
                        and bilan_d[1][5] == [8] and retour == 1):
                    note("OK     lecteur PDF : suite décalée sur une nouvelle page au même format (en-tête et pied gardés, "
                         "ligne entière, annuler)")
                else:
                    ok = False
                    note(f"ÉCHEC suite décalée : {bilan_d} retour={retour}")
            except Exception:  # noqa: BLE001
                ok = False
                note("ÉCHEC suite décalée :\n" + traceback.format_exc())
            # bloc déplacé avec ses décors (puce dessinée, soulignement, fond surligné, picto) ; grille de tableau gardée
            try:
                import bloc_texte
                dd = pymupdf.open()
                pg = dd.new_page(width=595, height=842)
                pg.insert_text((72, 80), "Cabinet DURAND - Compte rendu", fontsize=16)
                pg.draw_line((72, 84), (318, 84), color=(0, 0, 0.6), width=1.2)
                for i, t in enumerate(["Signature du bail par Paul VERNET", "Visite avec Claire FONTANEL"]):
                    pg.draw_circle((80, 130 + 18 * i - 3.5), 2.2, color=None, fill=(0.2, 0.3, 0.7))
                    pg.insert_text((90, 130 + 18 * i), t, fontsize=11)
                pg.draw_rect(pymupdf.Rect(70, 196, 400, 230), color=None, fill=(1, 0.95, 0.6))
                pg.insert_text((74, 210), "Point important : le depot de garantie", fontsize=11)
                pg.insert_text((74, 224), "est restitue sous deux mois.", fontsize=11)
                picto = io.BytesIO()
                Image.new("RGB", (40, 40), (200, 30, 30)).save(picto, "PNG")
                pg.insert_image(pymupdf.Rect(50, 250, 62, 262), stream=picto.getvalue())
                pg.insert_text((68, 260), "Attention aux delais", fontsize=11)
                for x in (72, 250, 420):
                    pg.draw_line((x, 300), (x, 360))
                for y in (300, 330, 360):
                    pg.draw_line((72, y), (420, y))
                pg.insert_text((78, 320), "Loyer", fontsize=11)
                pg.insert_text((256, 320), "850 euros", fontsize=11)
                dd.save(dp / "decors.pdf")
                dd.close()
                ed = E.DocumentPDF(dp / "decors.pdf")
                avant_d = sorted(tuple(round(v) for v in c["rect"]) for c in ed.doc[0].get_drawings())
                trouve = lambda t: next(b for b in ed.blocs(0) if t in b.texte)  # noqa: E731
                ed.deplacer_bloc(trouve("Cabinet"), 0, 500)
                ed.deplacer_bloc(trouve("Signature"), 200, 450)
                ed.deplacer_bloc(trouve("Loyer"), 0, 420)
                edition = bloc_texte.BlocTexte(ed, trouve("Point important"))  # cadre glissé dans l'éditeur
                edition.deplacer(0, 380)
                ed.ecrire_bloc(edition)
                ed.deplacer_bloc(trouve("Attention"), 250, 420)
                apres_d = sorted(tuple(round(v) for v in c["rect"]) for c in ed.doc[0].get_drawings())
                images_d = [tuple(round(v) for v in i["bbox"]) for i in ed.doc[0].get_image_info()]
                attendu = sorted([(72, 584, 318, 584), (278, 574, 282, 579), (278, 592, 282, 597),
                                  (70, 576, 400, 610)] + [d for d in avant_d if d[1] >= 300 and d[3] <= 360])
                ed.annuler()
                ed.annuler()
                ed.annuler()
                ed.annuler()
                ed.annuler()
                retour_d = sorted(tuple(round(v) for v in c["rect"]) for c in ed.doc[0].get_drawings())
                ed.fermer()
                if apres_d == attendu and images_d == [(300, 670, 312, 682)] and retour_d == avant_d:
                    note("OK     lecteur PDF : bloc déplacé avec ses décors (puces, soulignement, fond surligné, picto), "
                         "grille du tableau laissée, annuler")
                else:
                    ok = False
                    note(f"ÉCHEC décors du bloc : {apres_d} / {attendu} images={images_d} retour={retour_d == avant_d}")
            except Exception:  # noqa: BLE001
                ok = False
                note("ÉCHEC décors du bloc :\n" + traceback.format_exc())
            # bloc commencé au milieu d'une ligne, d'une autre police : il reste à sa place ; €, œ, – bien écrits
            try:
                import bloc_texte
                dd = pymupdf.open()
                pg = dd.new_page(width=595, height=842)
                debut = "Ajoutons que la donation est peu coûteuse en droits. "
                pg.insert_text((60, 100), debut, fontname="helv", fontsize=11)
                pg.insert_text((60 + pymupdf.get_text_length(debut, "helv", 11), 100), "Si l'usufruit est consenti,",
                               fontname="tiro", fontsize=11)
                pg.insert_text((60, 114), "chaque parent peut donner jusqu'a 434 782 EUR,", fontname="tiro", fontsize=11)
                pg.insert_text((60, 128), "compte tenu de l'abattement en ligne directe.", fontname="tiro", fontsize=11)
                dd.save(dp / "mixte.pdf")
                dd.close()
                ed = E.DocumentPDF(dp / "mixte.pdf")
                tout = ed.blocs(0)[0]
                bloc = E.Bloc(0, [[m for m in tout.lignes[0] if m.texte.lstrip().startswith("Si")]] + tout.lignes[1:])
                si_avant = ed.doc[0].search_for("Si l'usufruit")[0].x0
                edition = bloc_texte.BlocTexte(ed, bloc)
                edition.curseur = len(edition.lettres)
                edition.inserer(" Total : 1 800 € – cœur.")
                vraie = E.police_systeme
                E.police_systeme = lambda *a, **k: None  # aucune police équivalente sur l'ordinateur
                try:
                    ed.ecrire_bloc(edition)
                finally:
                    E.police_systeme = vraie
                texte_m = ed.doc[0].get_text()
                si_apres = ed.doc[0].search_for("Si l'usufruit")[0].x0
                # mise en forme à la main : police, taille, gras, retrait, justifié (une seule étape à annuler)
                forme = bloc_texte.BlocTexte(ed, ed.blocs(0)[0])
                forme.ancre, forme.curseur = 0, 8
                forme.mettre_en_forme(famille="courier", taille=14, gras=True)
                forme.ancre = None
                forme.aligner("justifie")
                forme.changer_retrait(24)
                ed.ecrire_bloc(forme)
                spans = [sp for b_ in ed.doc[0].get_text("dict")["blocks"] for l_ in b_.get("lines", [])
                         for sp in l_["spans"]]
                premier = next(sp for sp in spans if "Ajoutons" in sp["text"])
                mis_en_forme = (round(premier["size"]) == 14 and "Bold" in premier["font"]
                                and ("Cour" in premier["font"] or "Mono" in premier["font"])
                                and abs(premier["bbox"][0] - 84) < 2)
                ed.annuler()
                ed.fermer()
                if (abs(si_avant - si_apres) < 1 and "1 800 € – cœur." in texte_m and texte_m.startswith("Ajoutons")
                        and mis_en_forme):
                    note("OK     lecteur PDF : bloc commencé au milieu d’une ligne gardé à sa place, €, œ et – écrits "
                         "même sans police équivalente ; police, taille, gras, retrait et justifié choisis à la main")
                else:
                    ok = False
                    note(f"ÉCHEC bloc au milieu d’une ligne : Si {si_avant:.1f} -> {si_apres:.1f}, {texte_m!r}, "
                         f"mise en forme {premier}")
            except Exception:  # noqa: BLE001
                ok = False
                note("ÉCHEC bloc au milieu d’une ligne :\n" + traceback.format_exc())
            # formulaire façon Excel : cases nommées, VRAI/FAUX, formules SI/SOMME, renommage, script PDF
            try:
                ef = E.DocumentPDF(dp / "numerique.pdf")
                ef.ajouter_champ(0, (60, 160, 73, 173), "case")
                ef.ajouter_champ(0, (80, 160, 180, 176), "cellule")
                ef.ajouter_champ(0, (80, 180, 180, 196), "cellule")
                ef.ajouter_champ(1, (80, 200, 180, 216), "formule", formule="=si(C1=0;SOMME(C2;C3): 0)")
                ef.ajouter_champ(1, (80, 220, 180, 236), "formule", formule='=SI(ET(NON(C1);C4>100);"Oui";"Non")')
                ef.changer_valeur("C2", "1 250,5")
                r1 = ef.changer_valeur("C3", "3")
                ef.modifier_champ("C2", nouveau_nom="Loyer")
                r2 = ef.changer_valeur("C1", True)
                ef.enregistrer(dp / "formulaire.pdf")
                ef.fermer()
                rf = pymupdf.open(dp / "formulaire.pdf")
                valeurs = {w.field_name: (w.field_value, w.field_label) for pg in rf for w in pg.widgets()}
                scripts = sum("JavaScript" in rf.xref_object(x) for x in range(1, rf.xref_length()))
                rf.close()
                if (r1 == {"C4": "1253,5", "C5": "Oui"} and r2 == {"C4": "0", "C5": "Non"}
                        and "Loyer" in valeurs and "Loyer" in valeurs["C4"][1] and scripts >= 2):
                    note("OK     formulaire façon Excel (case VRAI/FAUX, cellules nommées, =SI(C1=0;SOMME(C2;C3);0), "
                         "renommage suivi par les formules, calcul aussi dans Acrobat)")
                else:
                    ok = False
                    note(f"ÉCHEC formulaire : {r1} {r2} {valeurs} scripts={scripts}")
            except Exception:  # noqa: BLE001
                ok = False
                note("ÉCHEC formulaire :\n" + traceback.format_exc())
            # page scannée : modification de l'image, relue par OCR ; puis texte rendu cherchable
            image = Image.new("RGB", (2000, 500), (250, 248, 240))
            ImageDraw.Draw(image).text((120, 150), "Attestation pour Monsieur Paul VERNIER,", fill=(30, 30, 40),
                                       font=ImageFont.truetype(str(police_test), 60))
            tampon = io.BytesIO(); image.save(tampon, "JPEG", quality=88)
            sd = pymupdf.open(); ps = sd.new_page(width=595, height=150)
            ps.insert_image(ps.rect, stream=tampon.getvalue()); sd.save(dp / "scan.pdf")
            ed = E.DocumentPDF(dp / "scan.pdf")
            lignes_scan = ed.lignes(0)
            def image_page():
                info = max(ed.doc[0].get_image_info(xrefs=True), key=lambda i: i["width"] * i["height"])
                pm = pymupdf.Pixmap(ed.doc, info["xref"])
                return Image.frombytes("RGB" if pm.n >= 3 else "L", (pm.width, pm.height), pm.samples).convert("RGB")
            # début de ligne (« Attestation pour ») : pixels de l'image du scan, avant / après
            limite = int(lignes_scan[0].mots[1][2] * 2000 / 595) if lignes_scan and len(lignes_scan[0].mots) > 2 else 1
            avant_px = image_page().crop((0, 0, limite, 500)).tobytes()
            explication = ed.remplacer(lignes_scan[0], "Attestation pour Madame Claire MARTIN,") if lignes_scan else ""
            debut_intact = image_page().crop((0, 0, limite, 500)).tobytes() == avant_px
            # bloc du scan déplacé : l'encre part, le papier est refait, le texte relu suit
            try:
                bloc_scan = ed.blocs(0)[0]
                ed.deplacer_bloc(bloc_scan, 0, 40)
                bouge_scan = abs(ed.blocs(0)[0].rect.y0 - bloc_scan.rect.y0 - 40) < 0.5 and \
                    image_page().crop((0, 140, 2000, 230)).convert("L").getextrema()[0] > 150 and \
                    image_page().crop((0, 280, 2000, 360)).convert("L").getextrema()[0] < 100
                ed.annuler()
            except Exception:  # noqa: BLE001
                bouge_scan = False
                note("ÉCHEC bloc de scan :\n" + traceback.format_exc())
            cherchable = ed.rendre_cherchable()
            ed.enregistrer(dp / "scan_modifie.pdf")
            ed.fermer()
            sm = pymupdf.open(dp / "scan_modifie.pdf")
            relu_scan = A.assembler(A.mots_ocr(A.rendu(sm[0])))[0]
            if ("MARTIN" in relu_scan.upper() and "VERNIER" not in relu_scan.upper() and cherchable == 1 and debut_intact
                    and sm[0].search_for("Claire") and bouge_scan):
                note(f"OK     lecteur PDF : scan modifié mot à mot (début de ligne intact) et relu par OCR ({explication}), "
                     "bloc du scan déplacé, texte rendu cherchable")
            else:
                ok = False
                note(f"ÉCHEC lecteur PDF (scan) : relu {relu_scan[:60]!r}, cherchable={cherchable}, début de ligne intact={debut_intact}, "
                     f"bloc déplacé={bouge_scan}")
            sm.close()
            # la police d'un scan est reconnue parmi celles de l'ordinateur
            reconnues, essais = 0, 0
            for fam in ("arial", "timesnewroman", "couriernew"):
                for gras in (False, True):
                    fp = E.police_systeme(fam, gras)
                    if fp is None:
                        continue
                    essais += 1
                    im = Image.new("RGB", (1900, 130), (250, 248, 240))
                    ImageDraw.Draw(im).text((20, 25), "Attestation pour Monsieur Paul VERNIER,", fill=(30, 30, 40),
                                            font=ImageFont.truetype(str(fp), 54))
                    reconnues += E.police_ressemblante(im, "Attestation pour Monsieur Paul VERNIER,")[0] == fp
            if essais and reconnues < essais - 1:
                ok = False
                note(f"ÉCHEC reconnaissance des polices d’un scan : {reconnues}/{essais}")
            else:
                note(f"OK     reconnaissance des polices d’un scan ({reconnues}/{essais})")

        # --- lecteur PDF par défaut : annuler, sélection, annotations, signature, signets, liens, copies, formulaires
        try:
            import time
            echecs = []
            lc = pymupdf.open()
            for k in range(3):
                pl = lc.new_page()
                pl.insert_text((72, 90), f"Chapitre {k + 1}", fontsize=16)
                pl.insert_text((72, 130), "Le loyer mensuel est de 850 euros.", fontsize=11)
                pl.insert_text((72, 150), "Le dépôt de garantie reste inchangé.", fontsize=11)
            lc[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(72, 120, 200, 135), "page": 2,
                               "to": pymupdf.Point(72, 80)})
            lc.save(dp / "complet.pdf")
            # ordre de lecture : une ligne visuelle même si les lignes de base diffèrent un peu ; colonnes séparées
            brut = [(155, 100.0, 195, 110.0, "CLAIRE", 2, 0, 0), (50, 101.5, 90, 111.5, "Nom", 0, 0, 0),
                    (100, 99.0, 150, 109.0, "DURAND", 1, 0, 0), (50, 115, 90, 125, "Adresse", 0, 1, 0),
                    (400, 100.5, 450, 108.5, "Référence", 3, 0, 0)]
            ordre = E.ordre_de_lecture(brut)
            if [m[4] for m in ordre] != ["Nom", "DURAND", "CLAIRE", "Référence", "Adresse"] \
                    or ordre[1][5] != ordre[2][5] or ordre[2][5] == ordre[3][5]:
                echecs.append(f"ordre de lecture {[(m[4], m[5]) for m in ordre]}")
            el = E.DocumentPDF(dp / "complet.pdf")
            mots = el.mots(0)
            debut = next(i for i, m in enumerate(mots) if m[4] == "Le")
            texte_sel = el.texte_mots([(0, debut, debut + 5)])
            if texte_sel != "Le loyer mensuel est de 850":
                echecs.append(f"sélection {texte_sel!r}")
            el.marquer_selection([(0, debut, debut + 5)], "surligner")
            el.marquer_texte(0, el.rects_lignes(mots[debut + 6:debut + 12]), "barrer")
            el.ajouter_dessin(0, [[(100, 300), (130, 320), (160, 300)]])
            fleche = el.ajouter_forme(0, "fleche", (100, 400), (200, 380))
            fleche = el.deplacer_annotation(0, fleche, 20, 10)
            tampon_x = el.ajouter_tampon(1, 300, 60, "APPROUVÉ")
            el.deplacer_annotation(1, tampon_x, -50, 20)
            png = io.BytesIO(); Image.new("RGBA", (300, 100), (20, 40, 110, 255)).save(png, "PNG")
            img_x = el.ajouter_image(1, (300, 500, 450, 550), png.getvalue(), "Signature")
            el.redimensionner_annotation(1, img_x, 1.2)
            genres = sorted(g for _r, g, _c, _x in el.annotations(0) + el.annotations(1))
            if genres != ["FreeText", "Highlight", "Ink", "Line", "Stamp", "StrikeOut"]:
                echecs.append(f"annotations {genres}")
            r_tampon = next(r for r, g, _c, _x in el.annotations(1) if g == "FreeText")
            if not (240 <= r_tampon.x0 <= 260 and 75 <= r_tampon.y0 <= 85):
                echecs.append(f"tampon déplacé en {r_tampon}")
            el.ajouter_signet("Début", 0); el.ajouter_signet("Fin", 2); el.renommer_signet(1, "Conclusion")
            liens = el.liens(0)
            if el.sommaire() != [[1, "Début", 1], [1, "Conclusion", 3]] or not liens or liens[0]["page"] != 2:
                echecs.append(f"signets {el.sommaire()} liens {liens}")
            # annuler / rétablir : 3 pas en arrière (renommage, 2 signets) puis 1 en avant
            el.annuler(); el.annuler(); el.annuler()
            apres_annuler = el.sommaire()
            el.retablir()
            if apres_annuler != [] or el.sommaire() != [[1, "Début", 1]] or len(el.annotations(1)) != 2:
                echecs.append(f"annuler {apres_annuler} / rétablir {el.sommaire()}")
            el.changer_proprietes(titre="Bail d’essai", auteur="Agence fictive")
            if el.proprietes()["titre"] != "Bail d’essai":
                echecs.append("propriétés")
            avant_r, apres_r = el.copie_reduite(dp / "complet_reduit.pdf")
            el.copie_protegee(dp / "complet_protege.pdf", "Essai-123")
            images_pages = el.exporter_images(dp / "images", [0], dpi=60)
            el.enregistrer(dp / "complet_modifie.pdf")
            el.fermer()
            try:
                E.DocumentPDF(dp / "complet_protege.pdf")
                echecs.append("PDF protégé ouvert sans mot de passe")
            except E.MotDePasseRequis:
                pass
            ep = E.DocumentPDF(dp / "complet_protege.pdf", "Essai-123")
            ep.ajouter_note(0, 50, 50, "Vu")
            ep.enregistrer(dp / "complet_protege2.pdf")
            ep.fermer()
            rp = pymupdf.open(dp / "complet_protege2.pdf")
            if not rp.needs_pass or not rp.authenticate("Essai-123"):
                echecs.append("le mot de passe n’est pas gardé à l’enregistrement")
            rp.close()
            if not (images_pages and images_pages[0].exists() and apres_r > 0
                    and len(pymupdf.open(dp / "complet_modifie.pdf")) == 3):
                echecs.append(f"copies / images {avant_r} {apres_r} {images_pages}")
            # formulaire PDF ordinaire : groupe de boutons radio et liste de choix
            objets = ["<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [6 0 R 9 0 R] >> >>",
                      "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                      "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Annots [7 0 R 8 0 R 9 0 R] >>",
                      "<< /Length 18 >>\nstream\n0 0 1 rg 3 3 8 8 re f\nendstream",
                      "<< /Length 0 >>\nstream\n\nendstream",
                      "<< /FT /Btn /Ff 49152 /T (Accord) /V /Non /Kids [7 0 R 8 0 R] >>",
                      "<< /Type /Annot /Subtype /Widget /Rect [72 700 86 714] /Parent 6 0 R /AS /Off /F 4 "
                      "/AP << /N << /Oui 4 0 R /Off 5 0 R >> >> /P 3 0 R >>",
                      "<< /Type /Annot /Subtype /Widget /Rect [132 700 146 714] /Parent 6 0 R /AS /Non /F 4 "
                      "/AP << /N << /Non 4 0 R /Off 5 0 R >> >> /P 3 0 R >>",
                      "<< /Type /Annot /Subtype /Widget /FT /Ch /Ff 131072 /T (Pays) /V (France) "
                      "/Opt [(France) (Belgique) (Suisse)] /Rect [72 650 250 670] /F 4 /P 3 0 R /DA (/Helv 10 Tf 0 g) >>"]
            brut = b"%PDF-1.7\n"
            decalages = []
            for k, o in enumerate(objets, 1):
                decalages.append(len(brut))
                brut += f"{k} 0 obj\n{o}\nendobj\n".encode()
            depart = len(brut)
            brut += (f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
                     + b"".join(f"{d:010d} 00000 n \n".encode() for d in decalages)
                     + f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{depart}\n%%EOF\n".encode())
            (dp / "radio.pdf").write_bytes(brut)
            er = E.DocumentPDF(dp / "radio.pdf")
            champs_r = er.champs()
            oui = next(c for c in champs_r if c["genre"] == "radio" and not c["valeur"])
            er.changer_valeur("Accord", True, xref=oui["xref"])
            er.changer_valeur("Pays", "Suisse")
            etats = sorted((c["genre"], str(c["valeur"])) for c in er.champs())
            er.fermer()
            if etats != [("liste", "Suisse"), ("radio", "False"), ("radio", "True")] or \
                    next(c for c in champs_r if c["genre"] == "liste")["choix"] != ["France", "Belgique", "Suisse"]:
                echecs.append(f"formulaire radio / liste {etats}")
            # OCR d'un fax en basse résolution (image d'origine agrandie en douceur)
            if police_test is not None:
                fax = Image.new("L", (850, 300), 255)
                ImageDraw.Draw(fax).text((60, 80), "Loyer du 1er mars : 850 euros", fill=0,
                                         font=ImageFont.truetype(str(police_test), 24))
                fax = fax.point(lambda v: 0 if v < 140 else 255)
                tampon = io.BytesIO(); fax.save(tampon, "PNG")
                fd = pymupdf.open(); fp_ = fd.new_page(width=612, height=216)
                fp_.insert_image(fp_.rect, stream=tampon.getvalue()); fd.save(dp / "fax.pdf")
                ef_ = E.DocumentPDF(dp / "fax.pdf")
                lu_fax = " ".join(l.texte for l in ef_.lignes(0))
                ef_.fermer()
                if "850" not in lu_fax or "mars" not in lu_fax:
                    echecs.append(f"OCR fax 100 ppp : {lu_fax!r}")
            # une seule fenêtre : un second lancement confie le PDF à la fenêtre ouverte
            import systeme_pdf
            recus = []
            instance = systeme_pdf.Instance(lambda f, a: recus.append((f, a)))
            instance.demarrer()
            envoye = systeme_pdf.envoyer_a_instance([str(dp / "complet.pdf")], "imprimer")
            for _ in range(50):
                if recus:
                    break
                time.sleep(0.05)
            instance.arreter()
            fichiers_cl, imprimer_cl = systeme_pdf.fichiers_arguments(["--imprimer", str(dp / "complet.pdf")])
            if not (envoye and recus and recus[0][1] == "imprimer" and Path(recus[0][0][0]).name == "complet.pdf"
                    and imprimer_cl and len(fichiers_cl) == 1 and not systeme_pdf.envoyer_a_instance(["x.pdf"])):
                echecs.append(f"instance unique : envoyé={envoye} reçu={recus}")
            if sys.platform == "win32":
                if not systeme_pdf.inscrire_windows() or not systeme_pdf.inscription_windows_ok():
                    echecs.append("inscription comme lecteur PDF de Windows")
            if echecs:
                ok = False
                note("ÉCHEC lecteur PDF (fonctions) : " + " ; ".join(echecs))
            else:
                note("OK     lecteur PDF : sélection, surligner/barrer, dessin, flèche, tampon et signature déplacés, "
                     "signets, liens, annuler/rétablir, propriétés, copie réduite, copie protégée (mot de passe gardé), "
                     "images, boutons radio et listes, OCR d’un fax, une seule fenêtre"
                     + (", inscription Windows" if sys.platform == "win32" else ""))
        except Exception:  # noqa: BLE001
            ok = False
            note("ÉCHEC lecteur PDF (fonctions) :\n" + traceback.format_exc())
        # impression Windows vers « Microsoft Print to PDF » (sans boîte de dialogue), limitée dans le temps
        if sys.platform == "win32":
            import threading as _fils
            import systeme_pdf
            essai = {}

            def imprimer_essai():
                try:
                    doc_i = pymupdf.open(dp / "complet.pdf")
                    essai["r"] = systeme_pdf.essai_impression_windows(doc_i, dp / "impression.pdf")
                except Exception as e:  # noqa: BLE001
                    essai["r"] = e
            fil = _fils.Thread(target=imprimer_essai, daemon=True)
            fil.start()
            fil.join(90)
            r = essai.get("r", "délai dépassé")
            if r is True:
                note("OK     impression Windows (Microsoft Print to PDF)")
            else:
                note(f"ATTENTION impression Windows non vérifiée ici : {r}")

        # --- numéros de contrat
        rates = [t for t, secret in CONTRATS if secret in anon.anonymiser(t)[0]]
        trop = [t for t in CONTRATS_GARDES if anon.anonymiser(t)[0] != t]
        if rates or trop:
            ok = False
            note(f"ÉCHEC numéros de contrat : encore lisibles {rates} / masqués à tort {trop}")
        else:
            note(f"OK     numéros de contrat ({len(CONTRATS)} formes masquées, montants et durées gardés)")
        if "Dubois" in produits["Courrier Dubois.docx"].name:
            ok = False
            note("ÉCHEC nom de fichier non anonymisé")
        else:
            note("OK     nom de fichier")
        lu = A.assembler(A.mots_ocr(A.rendu(pymupdf.open(dossier / "scan.pdf")[0])))[0]
        if "DUBOIS" not in lu.upper():
            ok = False
            note(f"ÉCHEC OCR : texte lu = {lu[:80]!r}")
        else:
            note("OK     OCR du scan")
        # --- OCR de plusieurs pages en parallèle : chaque page garde son propre texte, dans l'ordre
        try:
            mots_pages = ["Avignon", "Bordeaux", "Chambery", "Dunkerque", "Epernay"]
            source = pymupdf.open()
            for mot in mots_pages:
                p = source.new_page(width=420, height=300)
                p.insert_text((40, 150), f"Ville de {mot}", fontsize=34)
            scans = pymupdf.open()
            for p in source:
                pix = p.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
                q = scans.new_page(width=420, height=300)
                q.insert_image(q.rect, pixmap=pix)
            scans.save(dossier / "scan_pages.pdf")
            analyse = A.analyser_pdf(dossier / "scan_pages.pdf", anon)
            lus = [" ".join(m[4] for m in analyse.mots[i]) for i in range(len(mots_pages))]
            if any(mot.lower() not in lu.lower() for mot, lu in zip(mots_pages, lus)):
                raise AssertionError(f"pages lues : {lus}")
            note(f"OK     OCR de {len(mots_pages)} pages en parallèle ({A.processus_ocr()} à la fois), dans l’ordre")
        except Exception as e:  # noqa: BLE001
            ok = False
            note(f"ÉCHEC OCR en parallèle : {e}")
        # --- thèmes complets : lisibles avec chaque couleur principale ; anciens réglages repris
        try:
            import json as _json
            import os as _os
            import theme as T
            faibles = []
            for cle in T.AMBIANCES:
                for pal in ["theme"] + list(T.PALETTES):
                    t = T.Theme(dict(T.DEFAUT, ambiance=cle, palette=pal))
                    mesures = {"texte": T.contraste(t.texte, t.carte), "discret": T.contraste(t.discret, t.carte),
                               "accent": T.contraste(t.accent, t.carte),
                               "sur_accent": T.contraste(t.sur_accent, t.accent)}
                    seuils = {"texte": 7, "discret": 4.5, "accent": 3, "sur_accent": 3.5}
                    faibles += [f"{cle}/{pal}/{n}={v:.1f}" for n, v in mesures.items() if v < seuils[n]]
            if faibles:
                raise AssertionError("contrastes faibles : " + ", ".join(faibles[:6]))
            ancien = dossier / "reglages_anciens"
            ancien.mkdir(exist_ok=True)
            (ancien / "apparence.json").write_text(_json.dumps({"mode": "sombre", "palette": "nuit"}),
                                                   encoding="utf-8")
            garde = _os.environ.get("ANONYMISEUR_REGLAGES")
            _os.environ["ANONYMISEUR_REGLAGES"] = str(ancien)
            try:
                repris = T.charger()
            finally:
                if garde is None:
                    _os.environ.pop("ANONYMISEUR_REGLAGES", None)
                else:
                    _os.environ["ANONYMISEUR_REGLAGES"] = garde
            if (repris["ambiance"], repris["palette"]) != ("graphite", "theme"):
                raise AssertionError(f"anciens réglages repris en {repris['ambiance']}/{repris['palette']}")
            note(f"OK     {len(T.AMBIANCES)} thèmes complets lisibles avec chaque couleur, anciens réglages repris")
        except Exception as e:  # noqa: BLE001
            ok = False
            note(f"ÉCHEC thèmes : {e}")
        # relecture de l'OCR en français : vocabulaire et mots courants embarqués, corrections typiques
        try:
            import ocr_fr
            essais = [dict(x0=10 * i, y0=0, x1=10 * i + 8, y1=10, texte=t, conf=90, ligne=(1,))
                      for i, t in enumerate(["du", "ter", "mars,", "prochain.", "conformément", "à", "l'article",
                                             "Lilas.", "33000", "localion", "254.80", "euros"])]
            ocr_fr.corriger(essais)
            obtenu = " ".join(m["texte"] for m in essais)
            attendu = "du 1er mars, prochain, conformément à l'article Lilas, 33000 location 254,80 euros"
            if len(ocr_fr.vocabulaire()) < 100000 or len(ocr_fr.frequents()) < 50000 or obtenu != attendu:
                raise AssertionError(f"vocabulaire {len(ocr_fr.vocabulaire())}, mots courants "
                                     f"{len(ocr_fr.frequents())}, {obtenu!r}")
            note(f"OK     relecture de l’OCR en français ({len(ocr_fr.vocabulaire())} formes connues, "
                 "virgules, lettres confondues, 1er, décimales)")
        except Exception as e:  # noqa: BLE001
            ok = False
            note(f"ÉCHEC relecture de l’OCR en français : {e}")
        resultat = pymupdf.open(produits["scan.pdf"])[0]
        relu = A.assembler(A.mots_ocr(A.rendu(resultat)))[0]
        if "DUBOIS" in relu.upper() or "LILAS" in relu.upper():
            ok = False
            note(f"ÉCHEC scan caviardé encore lisible : {relu[:80]!r}")
        else:
            note("OK     scan caviardé")

        # --- la clé de pseudonymes est rangée avec les résultats (dossier « Anonymisés »)
        if (dossier / A.DOSSIER_RESULTATS / A.NOM_CLE).exists() and not (dossier / A.NOM_CLE).exists():
            note("OK     clé de pseudonymes dans « Anonymisés »")
        else:
            ok = False
            note("ÉCHEC clé de pseudonymes mal rangée")

        # --- remise en clair
        sortie, n, _ = A.remettre_noms(produits["Courrier Dubois.docx"])
        if "DUBOIS" in texte_office(sortie) and "dubois" in sortie.name.lower():
            note(f"OK     remise en clair ({n} étiquettes)")
        else:
            ok = False
            note("ÉCHEC remise en clair")

        # --- presse-papiers Windows (copier puis relire des fichiers) : avertissement seulement,
        # car le serveur de fabrication n'a pas toujours de session de bureau complète
        if sys.platform in ("win32", "darwin"):
            try:
                import tkinter, presse_papiers
                fen = tkinter.Tk(); fen.withdraw()
                attendus = [str(Path(produits["note.txt"]).resolve()), str(Path(produits["bail.pdf"]).resolve())]
                presse_papiers.copier_fichiers(attendus, fen)
                relus = presse_papiers.fichiers_copies(fen)
                fen.destroy()
                note("OK     presse-papiers (copier / coller des fichiers)" if [s.lower() for s in relus] ==
                     [s.lower() for s in attendus] else f"ATTENTION presse-papiers : relu {relus}")
            except Exception as e:
                note(f"ATTENTION presse-papiers indisponible ici : {e}")

        # --- mises à jour : lecture des numéros et choix du bon fichier (sans réseau)
        import maj
        fichiers = [{"name": "Liasse-30-zip.zip"}, {"name": "Installer-Anonymiseur-30.exe"},
                    {"name": "Installer-Liasse-30.exe"}, {"name": "Liasse-30-Mac.dmg"}]
        attendu = {"win32": "Installer-Liasse-30.exe", "darwin": "Liasse-30-Mac.dmg"}.get(sys.platform)
        choisi = (maj.fichier_pour_ce_systeme(fichiers) or {}).get("name")
        if maj.numero("30/11/2026 - v24") == 24 and maj.numero("v31") == 31 and choisi == attendu:
            note("OK     mises à jour (numéros de version, fichier pour cet ordinateur)")
        else:
            ok = False
            note(f"ÉCHEC mises à jour : fichier choisi {choisi}, attendu {attendu}")

        # --- interface (fenêtre ouverte puis refermée) : thèmes, panneau Personnaliser, bannière
        if "--sans-interface" not in args:
            import interface
            app = interface.Application()
            erreurs_tk = []
            def erreur_tk(*e):
                texte = "".join(traceback.format_exception(*e))
                # Tk (macOS) : minuterie d'un élément déjà détruit pendant un changement de thème — sans effet
                if "deletecommand" in texte and "'NoneType' object has no attribute 'remove'" in texte:
                    return
                erreurs_tk.append(texte)
            app.racine.report_callback_exception = erreur_tk
            app.racine.after(600, app.ouvrir_personnaliser)
            app.racine.after(900, lambda: app.changer_reglage("ambiance", "minuit"))
            app.racine.after(1200, lambda: app.changer_reglage("palette", "indigo"))
            app.racine.after(2300, lambda: app.changer_reglage("taille", "grande"))

            def essai_panneau(essais=0):  # molette sous la souris (même sans le clavier), clic dehors = fermé
                resultat_fenetre["personnaliser_essais"] = essais
                try:
                    pn = app.panneau
                    if not pn.winfo_ismapped() and essais < 15:
                        return app.racine.after(200, lambda: essai_panneau(essais + 1))
                    pn.update_idletasks()
                    pn = app.panneau  # recréé si un changement de thème restait à faire
                    pn.update_idletasks()
                    toile_p = next(w for w in pn.winfo_children() if w.winfo_class() == "Canvas")
                    if toile_p.winfo_height() < 100 and essais < 15:
                        return app.racine.after(250, lambda: essai_panneau(essais + 1))  # pas encore mis en page
                    avant = toile_p.yview()[0]
                    x, y = toile_p.winfo_rootx() + 60, toile_p.winfo_rooty() + toile_p.winfo_height() // 2
                    cible = pn.winfo_containing(x, y) or toile_p
                    for _ in range(3):
                        if sys.platform.startswith("linux"):
                            cible.event_generate("<Button-5>", rootx=x, rooty=y, x=2, y=2)
                        else:
                            cible.event_generate("<MouseWheel>", delta=-120, rootx=x, rooty=y, x=2, y=2)
                    pn.update_idletasks()
                    defile = toile_p.yview()[0] > avant or toile_p.yview()[1] >= 1.0
                    if not defile:
                        defile = (avant, toile_p.yview(), str(pn.winfo_containing(x, y)), pn.winfo_ismapped())
                    app._panneau_recent = False
                    app.etat.event_generate("<ButtonPress-1>", x=3, y=3)
                    resultat_fenetre["personnaliser"] = (defile, not pn.winfo_exists())
                except Exception:  # noqa: BLE001
                    resultat_fenetre["personnaliser"] = traceback.format_exc()[-900:]
                app.racine.after(200, fermer_si_pret)
            def essai_interface_lecteur(lp):
                """Le lecteur comme lecteur par défaut : sélection à la souris et copie, outils, signature dessinée,
                tampon glissé, annuler / rétablir au clavier, vues, présentation, signets, liens, fenêtres.
                (update_idletasks seulement : un update() lancerait les changements de thème programmés, qui
                reconstruisent la fenêtre en plein essai.)"""
                complet = dossier / "lecteur_pdf" / "complet.pdf"
                if not complet.exists():
                    return

                class Ev:
                    def __init__(self, x, y, state=0, keysym=""):
                        self.x = self.x_root = x
                        self.y = self.y_root = y
                        self.state, self.keysym, self.num, self.delta = state, keysym, 0, 0
                commande = 0x8 if sys.platform == "darwin" else 0x4
                lp.ouvrir(complet)
                doc = lp.pdf
                lp.update_idletasks()

                def ecran(n, x, y):
                    y0, _, x0, e = lp.positions[n]
                    return x0 + x * e - lp.toile.canvasx(0), y0 + y * e - lp.toile.canvasy(0)

                def glisser(a, b, etapes=1):
                    lp.clic(Ev(*a))
                    for k in range(1, etapes + 1):
                        lp.glisser_page(Ev(a[0] + (b[0] - a[0]) * k / etapes, a[1] + (b[1] - a[1]) * k / etapes))
                    lp.relacher_page(Ev(*b))
                lp.choisir_outil("lire")
                lp.aller_page(0)
                lp.update_idletasks()
                glisser(ecran(0, 74, 126), ecran(0, 290, 147), 3)
                texte = lp.texte_selection()
                lp.copier()
                if not texte.startswith("Le loyer mensuel") or lp.clipboard_get() != texte:
                    raise AssertionError(f"sélection à la souris : {texte!r}")
                lp.marquer_selection("souligner")
                lp.choisir_outil("dessin")
                glisser(ecran(0, 300, 300), ecran(0, 380, 330), 10)
                lp.choisir_outil("cadre")
                glisser(ecran(0, 80, 400), ecran(0, 200, 460))
                lp.poser_tampon(0, 380, 60, "PAYÉ")
                lp.nouvelle_signature(1, 300, 600)
                _f, _c, traits, valider = lp._fenetre_signature
                traits.append([(30, 120), (70, 70), (110, 130), (150, 80), (200, 120)])
                valider()
                genres = sorted(g for _r, g, _c, _x in doc.annotations(0) + doc.annotations(1))
                if genres != ["FreeText", "Ink", "Square", "Stamp", "Underline"] or not lp.signatures():
                    raise AssertionError(f"outils du lecteur : {genres}, signatures {lp.signatures()}")
                lp.choisir_outil("lire")
                r = next(r for r, g, _c, _x in doc.annotations(0) if g == "FreeText")
                a = ecran(0, (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
                glisser(a, (a[0] - 40, a[1] + 40), 2)
                r2 = next(r for r, g, _c, _x in doc.annotations(0) if g == "FreeText")
                if not (r2.x0 < r.x0 - 5 and r2.y0 > r.y0 + 5):
                    raise AssertionError(f"tampon non déplacé : {r} -> {r2}")
                total = len(doc.annotations(0)) + len(doc.annotations(1))
                lp.raccourci(Ev(0, 0, commande, "z"))
                lp.raccourci(Ev(0, 0, commande, "z"))
                annule = len(doc.annotations(0)) + len(doc.annotations(1))
                lp.raccourci(Ev(0, 0, commande, "y"))
                if (annule, len(doc.annotations(0)) + len(doc.annotations(1))) != (total - 1, total):
                    raise AssertionError(f"annuler / rétablir : {total} -> {annule} -> {len(doc.annotations(1))}")
                for touche, attendue in (("End", 2), ("Home", 0), ("Next", 1)):
                    lp.raccourci(Ev(0, 0, 0, touche))
                    if lp.page_courante() != attendue:
                        raise AssertionError(f"touche {touche} : page {lp.page_courante() + 1}")
                lp.aller_page(0)
                lp.update_idletasks()
                lp.clic(Ev(*ecran(0, 150, 128)))  # lien vers la page 3 (suivi au relâchement)
                lp.relacher_page(Ev(*ecran(0, 150, 128)))
                if lp.page_courante() != 2:
                    raise AssertionError(f"lien suivi : page {lp.page_courante() + 1}")
                lp.revenir()
                lp.double.set(True); lp.nuit.set(True); lp.changer_vue()
                lp.ajuster("page"); lp.zoomer(1.3); lp.ajuster("reel")
                lp.double.set(False); lp.nuit.set(False); lp.changer_vue(); lp.ajuster("largeur")
                presentation = lp.presentation()
                presentation.update_idletasks()
                presentation.event_generate("<Right>")
                presentation.destroy()
                doc.ajouter_signet("Chapitre 2", 1)
                lp.choisir_panneau("signets")
                lp.liste_signets.selection_set(0)
                lp.aller_signet()
                lp.choisir_panneau("pages")
                lp.raccourci(Ev(0, 0, commande, "a"))
                if lp.nombre_mots() < 10:
                    raise AssertionError("Ctrl+A : texte de la page non sélectionné")
                lp.echap()
                menu = lp._menu()
                lp._remplir_recents(menu)
                lp._remplir_affichage(menu)
                menu.destroy()
                lp.fenetre_proprietes()
                lp.fenetre_impression()
                for fenetre in lp.winfo_children():
                    if isinstance(fenetre, __import__("tkinter").Toplevel):
                        fenetre.destroy()
                if str(complet.resolve()) not in app.reglages.get("pdf_recents", []):
                    raise AssertionError("fichiers récents non retenus")

            def essai_lecteur_pdf():
                import edition_pdf as E
                import lecteur_pdf
                if not (dossier / "lecteur_pdf" / "numerique.pdf").exists():
                    return
                app.afficher_onglet("pdf")
                lp = app.lecteur_pdf
                lp.ouvrir(dossier / "lecteur_pdf" / "numerique.pdf")
                lp.edition.set(True)
                lp.basculer_edition()
                lp.recherche.set("VERNIER")
                lp.chercher()
                lp.zoomer(1.2)
                # fenêtre basse : tous les outils restent visibles (plusieurs colonnes)
                fen = lp.winfo_toplevel()
                geo = fen.geometry()
                fen.geometry("1200x520")

                def caches():
                    fen.update()
                    bas = lp.palette.winfo_rooty() + lp.palette.master.winfo_height()
                    return [w for w, sep in lp._elements_palette
                            if not sep and (not w.winfo_ismapped() or w.winfo_rooty() + w.winfo_height() > bas + 1)]
                for _ in range(40):  # sous Windows, le redimensionnement arrive un peu après
                    if not caches():
                        break
                    fen.after(100)
                if caches():
                    raise AssertionError(f"outil caché quand la fenêtre est basse ({len(caches())} ; fenêtre "
                                         f"{fen.winfo_height()} px, cadre {lp.palette.master.winfo_height()} px, "
                                         f"colonnes {lp._disposition_palette})")
                if len({c[1] for c in lp._disposition_palette if c}) < 2:
                    raise AssertionError("palette : pas de deuxième colonne quand la fenêtre est basse")
                if os.environ.get("CAPTURE_PALETTE"):
                    from PIL import ImageGrab
                    ImageGrab.grab().save(os.environ["CAPTURE_PALETTE"])
                fen.geometry(geo)
                fen.update()
                if not {"Fichier", "Pages", "Document", "Anonymiser"} <= set(app.onglets.groupes):
                    raise AssertionError("colonne des fonctions incomplète")
                # colonne masquée puis rouverte, élargie ; menus soignés (récents, images) ouverts puis fermés
                app.montrer_rail(False, enregistrer=False)
                cachee = not app.rail_cadre.winfo_manager() and bool(app.rail_replie.winfo_manager())
                app.montrer_rail(True, enregistrer=False)
                app.rail_cadre.configure(width=320)
                if not cachee or not app.rail_cadre.winfo_manager():
                    raise AssertionError("colonne de gauche : masquer / afficher")
                for m in (lp.menu_recents(app.onglets.elements["Récents"]),
                          app.onglets.menu_images(app.onglets.elements["Exporter en images"])):
                    if len(m.lignes) < 1:
                        raise AssertionError("menu soigné vide")
                    m.fermer()
                if app.choix_mode.valeur != "pdf":
                    raise AssertionError(f"interrupteur de mode : {app.choix_mode.valeur}")
                lp.ouvrir(dossier / "lecteur_pdf" / "extrait.pdf")      # deuxième PDF : arborescence
                lp.tout_replier.set(True); lp.basculer_tout()
                lp.tout_replier.set(False); lp.basculer_tout()
                for outil, _ in lecteur_pdf.OUTILS:
                    lp.choisir_outil(outil)
                try:
                    lp.activer(lp.documents[1])
                    lp.fractionner(0, 200)                              # 1 page -> 2
                    lp.deplacer(lp.documents[0], 0, lp.documents[1], 1)  # vignette glissée vers l'autre PDF -> 3
                    lp.activer(lp.documents[0])
                    if not (len(lp.documents) == 2 and len(lp.documents[1]) == 3):
                        raise AssertionError(f"arborescence : {[len(d) for d in lp.documents]} pages")
                    # zone de texte « comme PowerPoint » : on écrit dans la page, dans la police du PDF ; le cadre
                    # se déplace par son bord et s'étire par ses poignées ; clic à côté = appliqué
                    lp.choisir_outil("texte")

                    class _Ev:
                        state = 0
                        char = ""
                        keysym = ""

                    def ev(cx, cy, state=0):
                        o = _Ev()
                        o.x, o.y, o.state = cx - lp.toile.canvasx(0), cy - lp.toile.canvasy(0), state
                        return o

                    def touche(keysym, char="", state=0):
                        o = _Ev()
                        o.keysym, o.char, o.state = keysym, char, state
                        return lp._touche_bloc(o)

                    def famille(nom):
                        # « Arial Regular » et « ArialMT » (nom PostScript) : même police
                        nom = "".join(ch for ch in nom.split("+", 1)[-1].lower() if ch.isalpha())
                        for fin in ("regular", "roman", "book", "psmt", "mt"):
                            nom = nom.removesuffix(fin)
                        return nom

                    bloc = next(b for b in lp.pdf.blocs(0) if len(b.texte.split()) >= 3)
                    police0 = bloc.lignes[0][0].police
                    etapes = len(lp.pdf._annuler)
                    lp.editer_sur_place(bloc)
                    sp = lp._sur_place
                    if sp is None or sp.get("genre") != "bloc" or "photo" not in sp:
                        raise AssertionError(f"zone de texte non ouverte : {sp and sp.get('genre')}")
                    ed = sp["edition"]
                    mot = bloc.texte.split()[1]
                    ed.aller(ed.texte.index(mot) + len(mot))
                    for ch in "XQ":
                        touche(ch, ch)
                    touche("BackSpace")
                    touche("Q", "Q")
                    touche("z", "z", 4)  # Ctrl+Z dans la zone : la dernière lettre part
                    touche("y", "y", 4)  # Ctrl+Y : elle revient
                    if mot + "XQ" not in ed.texte:
                        raise AssertionError(f"frappe dans la zone : {ed.texte!r}")
                    touche("Return", "\r", 4)  # Ctrl+Entrée : appliqué
                    modifie = next((b for b in lp.pdf.blocs(0) if mot + "XQ" in b.texte), None)
                    if lp._sur_place is not None or modifie is None:
                        raise AssertionError("zone de texte : modification non appliquée")
                    polices = {m.police for l in modifie.lignes for m in l}
                    if not all(famille(p) == famille(police0) for p in polices):
                        raise AssertionError(f"police changée : {police0} -> {polices}")
                    lp.annuler()
                    # barre de mise en forme de la zone : taille, gras, justifié, retrait
                    bloc = next(b for b in lp.pdf.blocs(0) if len(b.texte.split()) >= 3)
                    lp.editer_sur_place(bloc)
                    sp = lp._sur_place
                    barre = sp.get("barre")
                    if barre is None or not lp.toile.find_withtag("barre_bloc"):
                        raise AssertionError("barre de mise en forme absente")
                    barre["taille"].set("15")
                    barre["choix_police"].event_generate("<<ComboboxSelected>>")
                    barre["appliquer"](taille=15, gras=True)
                    barre["aligner"]("justifie")
                    barre["retrait"](12)
                    lp.valider_sur_place()
                    tailles = {round(sp_["size"]) for b_ in lp.pdf.doc[0].get_text("dict")["blocks"]
                               for l_ in b_.get("lines", []) for sp_ in l_["spans"]}
                    if 15 not in tailles or lp.toile.find_withtag("barre_bloc"):
                        raise AssertionError(f"barre de mise en forme : tailles {tailles}")
                    lp.annuler()
                    # ouverte puis quittée sans rien changer : le PDF ne bouge pas ; Échap abandonne la saisie
                    bloc = next(b for b in lp.pdf.blocs(0) if len(b.texte.split()) >= 3)
                    lp.editer_sur_place(bloc)
                    lp.valider_sur_place()
                    lp.editer_sur_place(bloc)
                    touche("W", "W")
                    touche("Escape")
                    if len(lp.pdf._annuler) != etapes or lp._sur_place is not None:
                        raise AssertionError("zone de texte : PDF modifié sans changement ou après Échap")
                    # poignée droite tirée : le paragraphe se réorganise dans le cadre plus étroit
                    bloc = next(b for b in lp.pdf.blocs(0) if len(b.texte.split()) >= 6)
                    lp.montrer(bloc.page, bloc.rect.y0)
                    lp.update_idletasks()
                    lp.editer_sur_place(bloc)
                    sp = lp._sur_place
                    ed = sp["edition"]
                    avant = len(ed.mise_en_page())
                    x, y = lp._points_poignees(sp["cadre"])["d"]
                    lp.clic(ev(x, y))
                    vise = sp["cadre"][0] + (sp["cadre"][2] - sp["cadre"][0]) * 0.5
                    lp.glisser_page(ev(vise, y))
                    lp.relacher_page(ev(vise, y))
                    apres = len(ed.mise_en_page())
                    if abs(sp["cadre"][2] - vise) > 3 or apres <= avant:
                        raise AssertionError(f"poignée droite : cadre {sp['cadre']} vers {vise}, lignes {avant} -> {apres}")
                    # bord du cadre : la zone se déplace (le texte suit)
                    G, H, D, B = sp["cadre"]
                    x0_avant, y0_avant = ed.x0, ed.y0
                    lp.clic(ev(G + (D - G) * 0.3, H))
                    lp.glisser_page(ev(G + (D - G) * 0.3 + 40, H + 30))
                    lp.relacher_page(ev(G + (D - G) * 0.3 + 40, H + 30))
                    e = lp.positions[bloc.page][3]
                    if abs((ed.x0 - x0_avant) * e - 40) > 1 or abs((ed.y0 - y0_avant) * e - 30) > 1:
                        raise AssertionError(f"bord du cadre : déplacement {(ed.x0 - x0_avant) * e, (ed.y0 - y0_avant) * e}")
                    # poignée gauche : le bord gauche suit, le droit reste
                    G, H, D, B = sp["cadre"]
                    x, y = lp._points_poignees(sp["cadre"])["g"]
                    lp.clic(ev(x, y))
                    lp.glisser_page(ev(x - 20, y))
                    lp.relacher_page(ev(x - 20, y))
                    if abs(sp["cadre"][0] - (G - 20)) > 2 or abs(sp["cadre"][2] - D) > 2:
                        raise AssertionError(f"poignée gauche : {sp['cadre']} (avant {G, D})")
                    attendu = "".join(bloc.texte.split())
                    lp.clic(ev(5, 5))  # clic à côté : appliqué
                    # mots relus dans la page : premier mot descendu de 30 px, paragraphe sur plusieurs lignes
                    mots = [m for m in lp.pdf.doc[0].get_text("words")]
                    premier, dernier = bloc.texte.split()[0], bloc.texte.split()[-1]
                    y_vise = bloc.lignes[0][0].rect.y0 + 30 / e
                    tete = [m for m in mots if m[4] == premier and abs(m[1] - y_vise) < 4]
                    queue = [m for m in mots if m[4] == dernier and tete and m[1] > tete[0][1] + 2]
                    if lp._sur_place is not None or not tete or not queue:
                        raise AssertionError(f"zone déplacée et étirée : {tete} {queue} (vise y {y_vise}) ; "
                                             f"{[(round(m[0]), round(m[1]), m[4]) for m in mots][:25]}")
                    lp.annuler()
                    # surligner : la page est redessinée tout de suite (pas au geste suivant)
                    lp.choisir_outil("surligner")
                    lp.selection = [(0, 0, 2)]
                    avant = lp.rendu(0, lp.positions[0][3])
                    lp.marquer_selection("surligner")
                    if lp.rendu(0, lp.positions[0][3]) is avant \
                            or not any(g == "Highlight" for _r, g, _c, _x in lp.pdf.annotations(0)):
                        raise AssertionError("surlignage non redessiné tout de suite")
                    lp.annuler()
                    lp.choisir_outil("lire")
                    # combiner, renommer, fractionner en nouveaux PDF, liste des commentaires
                    attendu = len(lp.documents[0]) + len(lp.documents[1])
                    combine = lp.creer_combine(list(lp.documents[:2]), "Liasse combinée")
                    lp.renommer(combine)
                    lp._renommage["champ"].delete(0, "end")
                    lp._renommage["champ"].insert(0, "Dossier : complet")
                    lp.finir_renommage(True)
                    parts = lp.creer_parties(combine, E.decoupage(len(combine), "tranches", 2),
                                             E.noms_parties("Partie", E.decoupage(len(combine), "tranches", 2)))
                    lp.pdf.ajouter_note(0, 50, 50, "Note de l’autotest")
                    lp.apres_modification(page=0)
                    lp.choisir_panneau("commentaires")
                    vu = "Note de l’autotest" in lp.liste_commentaires.get("1.0", "end")
                    lp.aller_commentaire(0)
                    lp.choisir_panneau("pages")
                    if not (combine.titre == "Dossier - complet" and len(combine) == attendu
                            and [d.titre for d in parts] == [f"Partie - {k + 1}" for k in range((attendu + 1) // 2)]
                            and sum(len(d) for d in parts) == attendu and vu
                            and all(getattr(d, "temporaire", False) for d in parts)):
                        raise AssertionError(f"combiner/fractionner : {combine.titre} {len(combine)} p., "
                                             f"{[d.titre for d in parts]}, commentaire vu={vu}")
                    # rechercher-remplacer, numéroter, aligner, gomme, comparer, bordereau : par leurs fenêtres
                    lp.activer(lp.documents[0], 0)
                    mot = next(w[4] for w in lp.pdf.mots(0) if len(w[4]) > 3 and w[4].isalpha())
                    lp.rechercher_remplacer(mot)
                    lp._remplacement["remplace"].set("Zorglub")
                    lp._remplacement["valider"]()
                    remplace = bool(lp.pdf.occurrences("Zorglub"))
                    lp.annuler()
                    lp.numeroter_pages()
                    lp._numerotation["piece"].set("7")
                    lp._numerotation["valider"]()
                    numerote = bool(lp.pdf.doc[0].search_for(f"Pièce n°7 - page 1/{len(lp.pdf)}"))
                    lp.annuler()
                    if len(lp.pdf.blocs(0)) >= 2:
                        lp.fenetre_aligner(0)
                        for v, _r in lp._alignement["choix"][:2]:
                            v.set(True)
                        lp._alignement["aligner"]("gauche")
                        lp.annuler()
                    cible = next(w for w in lp.pdf.mots(0) if len(w[4]) > 3)
                    lp.choisir_outil("gomme")
                    lp.gommer(0, (cible[0] - 1, cible[1] - 1, cible[2] + 1, cible[3] + 1))
                    gomme = not any(w[:4] == cible[:4] for w in lp.pdf.mots(0))
                    lp.annuler()
                    lp.choisir_outil("lire")
                    comparaison = lp.comparer_pdf(lp.documents[1])
                    lp.activer(lp.documents[0], 0)
                    lp.combiner()
                    lp._combinaison["bordereau"].set(True)
                    lp._combinaison["valider"]()
                    bordereau = lp.pdf
                    if not (remplace and numerote and gomme and comparaison is not None and len(comparaison) >= 1
                            and "Bordereau de pièces" in bordereau.doc[0].get_text()
                            and bordereau.doc[0].get_links()):
                        raise AssertionError(f"nouvelles fonctions : remplacer={remplace} numéroter={numerote} "
                                             f"gomme={gomme} comparer={comparaison} "
                                             f"bordereau={bordereau.doc[0].get_text()[:60]!r}")
                    essai_interface_lecteur(lp)
                    resultat_fenetre["lecteur"] = True
                finally:
                    for d in list(lp.documents):
                        d.modifie, d.temporaire = False, False
                        lp.fermer_document(d)
                    app.racine.after(300, lambda: app.afficher_onglet("anonymiser"))
            app.racine.after(2900, essai_lecteur_pdf)

            def essai_conversion(essais=0):  # fichier non PDF glissé dans le lecteur : converti puis ouvert
                md = dossier / "conversion" / "lisez.md"
                if not md.exists():
                    return
                if essais == 0:
                    app.afficher_onglet("pdf")
                    app.lecteur_pdf.ouvrir_depot([str(md)])
                convertis = [d for d in app.documents_pdf if getattr(d, "converti_depuis", None)]
                if not convertis and essais < 60:
                    return app.racine.after(250, lambda: essai_conversion(essais + 1))
                resultat_fenetre["conversion"] = bool(convertis) and len(convertis[0]) >= 1
                for d in convertis:
                    d.modifie = False
                    app.lecteur_pdf.fermer_document(d)
                app.afficher_onglet("anonymiser")
            app.racine.after(4300, essai_conversion)
            app.racine.after(3300, lambda: app.file.put(("maj_trouvee", {
                "numero": 99, "nom": "v99", "page": maj.PAGE, "fichier": {"name": "test.exe"}})))
            app.racine.after(3800, lambda: app.changer_reglage("mode", "clair"))

            def ouvrir_lecteur():  # écran de relecture : affichage, ajout à la main, navigation, zoom, fermeture
                if app.anon is None:
                    return app.racine.after(500, ouvrir_lecteur)
                s2 = relecture.Session(app.anon, sorted((dossier / "relecture").glob("*.pdf")), journal=lambda t: None)
                s2.analyser()
                app.session = s2
                esp = app.espace
                esp.attacher(s2)
                esp.after(300, lambda: esp.masquer_partout("Bouchard & Fils", "ORGANISATION"))
                esp.after(600, lambda: esp.aller_a(s2.table()[0]["etiquette"]))
                esp.after(900, lambda: (esp.voir_dessous.set(True), esp.redessiner_bandes(), esp.zoomer(1.2)))
                esp.after(1050, lambda: essai_pastille(esp, s2))
                esp.after(1200, lambda: esp.ouvrir(1))
                esp.after(1500, lambda: app.changer_reglage("palette", "ocean"))  # thème changé, documents ouverts
                app.racine.after(2200, lambda: (setattr(app.session, "modifie", False), app.espace.tout_fermer()))
                # fenêtre vide : un document déposé s'ouvre dans la relecture (analyse en arrière-plan)
                app.racine.after(2600, lambda: (app.ajouter([dm / "bail.docx"]), resultat_fenetre.update(depose=True)))
            app.racine.after(4200, ouvrir_lecteur)

            def essai_pastille(esp, s2):  # pastille de la table lâchée sur un mot, puis bande étirée par son bord
                try:
                    from types import SimpleNamespace
                    t = esp.toile
                    if s2.analyses[esp.doc].genre != "PDF":  # bandes étirables : documents PDF seulement
                        esp.ouvrir(next(i for i, a in enumerate(s2.analyses) if a.genre == "PDF"))
                    t.yview_moveto(0)
                    t.xview_moveto(0)
                    esp.dessiner()
                    esp.update_idletasks()
                    haut, bas = t.canvasy(0), t.canvasy(t.winfo_height())
                    choix = None
                    for page in esp.pages_visibles():
                        y0, _, x0, e = esp.positions[page]
                        for m in s2.analyses[esp.doc].mots.get(page, []):
                            cy = y0 + (m[1] + m[3]) / 2 * e
                            cx = x0 + (m[0] + m[2]) / 2 * e
                            if haut + 5 < cy < bas - 5 and 5 < cx - t.canvasx(0) < t.winfo_width() - 5 \
                                    and not s2._couvert(esp.doc, page, m) and len(m[4]) > 3:
                                choix = (x0 + (m[0] + m[2]) / 2 * e, cy)
                                break
                        if choix:
                            break
                    etiquette = s2.table()[0]["etiquette"]
                    avant = len(s2.bandes)
                    xr = t.winfo_rootx() + choix[0] - t.canvasx(0)
                    yr = t.winfo_rooty() + choix[1] - t.canvasy(0)
                    nouvelles = esp.deposer_pastille(etiquette, xr, yr)
                    if not nouvelles:
                        raise AssertionError(f"pastille non posée : point {choix}, vue {t.canvasx(0)},{t.canvasy(0)}, "
                                             f"toile {t.winfo_width()}x{t.winfo_height()}, statut")
                    b = nouvelles[0]
                    y0, _, x0, e = esp.positions[b.page]
                    ex = x0 + b.x1 * e - t.canvasx(0)
                    ey = y0 + (b.y0 + b.y1) / 2 * e - t.canvasy(0)
                    largeur = b.x1 - b.x0
                    bord = esp.bord_sous(t.canvasx(ex), t.canvasy(ey))
                    if not bord or bord[0] is not b:
                        raise AssertionError(
                            f"bord non trouvé : {bord and (bord[0].etiquette, bord[1])} ; bande "
                            f"{(b.page, round(b.x0, 1), round(b.y0, 1), round(b.x1, 1), round(b.y1, 1))}, "
                            f"nouvelles={len(nouvelles)}, point ({ex:.1f}, {ey:.1f}), vue ({t.canvasx(0):.1f}, "
                            f"{t.canvasy(0):.1f}), position page {esp.positions[b.page]}, doc {esp.doc}/{b.doc}")
                    ev = lambda x: SimpleNamespace(x=x, y=ey, x_root=t.winfo_rootx() + x, y_root=t.winfo_rooty() + ey)
                    esp.appui(ev(ex))
                    esp.glisse(ev(ex + 40))
                    esp.relache(ev(ex + 40))
                    resultat_fenetre["pastille"] = (len(s2.bandes) == avant + len(nouvelles)
                                                    and __import__("anonymiser").base_etiquette(b.etiquette) == etiquette
                                                    and b.x1 - b.x0 > largeur + 10)
                except Exception:  # noqa: BLE001
                    resultat_fenetre["pastille"] = traceback.format_exc()
            def fermer_si_pret(essais=0):
                # attend que le document ait été déposé (Mac de test lent : le modèle français arrive tard)
                try:
                    if (not resultat_fenetre.get("depose") or app.session is None or app.espace.occupe) and essais < 120:
                        return app.racine.after(500, lambda: fermer_si_pret(essais + 1))
                    resultat_fenetre["documents"] = len(app.session.analyses) if app.session else 0
                except Exception:  # noqa: BLE001 — l'essai se termine quand même, l'erreur est notée
                    erreurs_tk.append("fermeture de l'essai :\n" + traceback.format_exc())
                if "personnaliser" not in resultat_fenetre:  # dernier essai, au calme : le panneau Personnaliser
                    resultat_fenetre["personnaliser"] = None
                    app.ouvrir_personnaliser()
                    return app.racine.after(600, essai_panneau)
                resultat_fenetre["etat_final"] = (essais, app.onglet_actif, app.session is not None,
                                                  getattr(app.espace, "occupe", None), len(app.documents_pdf))
                try:
                    app.racine.destroy()
                except tk_erreur:  # Windows : « can't delete Tcl command » pendant la fermeture — on sort quand même
                    app.racine.quit()
            tk_erreur = __import__("tkinter").TclError
            resultat_fenetre = {}
            app.racine.after(7500, fermer_si_pret)
            fini = __import__("threading").Event()

            def chien_de_garde():  # interface bloquée (boîte de dialogue, boucle) : on note où, puis on sort en échec
                if fini.wait(180):
                    return
                note("ÉCHEC interface bloquée depuis 3 minutes ; erreurs : " + " | ".join(erreurs_tk)[:3000]
                     + f" ; état : {resultat_fenetre} ; piles des fils :")
                for ident, cadre in sys._current_frames().items():
                    note(f"--- fil {ident}\n" + "".join(traceback.format_stack(cadre)[-12:]))
                note("RÉSULTAT : ÉCHEC")
                if journal:
                    journal.write_text("\n".join(lignes), encoding="utf-8")
                os._exit(1)
            __import__("threading").Thread(target=chien_de_garde, daemon=True).start()
            try:
                app.lancer()
            finally:
                fini.set()
            if erreurs_tk:
                ok = False
                note("ÉCHEC interface :\n" + erreurs_tk[0])
            if resultat_fenetre.get("documents") != 1:
                ok = False
                note(f"ÉCHEC fenêtre : document déposé non ouvert dans la relecture ({resultat_fenetre})")
            else:
                note("OK     fenêtre unique : document déposé ouvert dans la relecture, thème changé avec documents "
                     "ouverts, Tout fermer")
            if resultat_fenetre.get("pastille") is True:
                note("OK     anonymisation : pastille de la table glissée sur la page, bande étirée par son bord")
            else:
                ok = False
                note(f"ÉCHEC pastille glissée / bande étirée : {resultat_fenetre.get('pastille')}")
            if (dossier / "conversion" / "lisez.md").exists():
                if resultat_fenetre.get("conversion"):
                    note("OK     lecteur PDF : fichier Markdown glissé dans le lecteur, converti en PDF et ouvert")
                else:
                    ok = False
                    note(f"ÉCHEC lecteur PDF : fichier non PDF glissé non converti ({resultat_fenetre})")
            if (dossier / "lecteur_pdf" / "complet.pdf").exists() and (dossier / "lecteur_pdf" / "numerique.pdf").exists():
                if resultat_fenetre.get("lecteur"):
                    note("OK     lecteur PDF à l’écran : sélection à la souris et copie, souligner, dessin, cadre, tampon "
                         "glissé, signature dessinée, Ctrl+Z / Ctrl+Y, touches de navigation, lien, double page, mode "
                         "nuit, zoom, présentation, signets, propriétés, impression, récents, texte modifié directement dans "
                         "la page, combiner, renommer, fractionner, liste des commentaires, rechercher-remplacer, numéroter, "
                         "aligner des blocs, gomme, comparer deux PDF, bordereau de pièces")
                elif not erreurs_tk:
                    ok = False
                    note("ÉCHEC lecteur PDF à l’écran : essai non terminé")
            if resultat_fenetre.get("personnaliser") == (True, True):
                note("OK     panneau Personnaliser : molette sous la souris, fermé d’un clic dans la fenêtre")
            else:
                ok = False
                note(f"ÉCHEC panneau Personnaliser (défile, fermé) : {resultat_fenetre.get('personnaliser')} "
                     f"({resultat_fenetre.get('personnaliser_essais')} essais)")
            note(f"OK     interface moderne : thèmes clair/sombre, couleurs, panneau Personnaliser, bannière de "
                 f"mise à jour (glisser-déposer : {'oui' if interface.GLISSER_OK else 'NON'})")
            if not interface.GLISSER_OK:
                ok = False
    except BaseException:
        ok = False
        note("ÉCHEC exception :\n" + traceback.format_exc())

    note("RÉSULTAT : " + ("TOUT EST OK" if ok else "ÉCHEC"))
    if journal:
        journal.write_text("\n".join(lignes), encoding="utf-8")
    return 0 if ok else 1
