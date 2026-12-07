"""Conversion de n'importe quel fichier en PDF, pour l'ouvrir dans le lecteur PDF.

Ordre des essais :
- Word, Excel, PowerPoint (et formats OpenDocument, RTF…) : le logiciel Office installé (Windows),
  sinon LibreOffice s'il est installé, sinon un rendu fait ici (texte, tableaux, images) ;
- images, XPS, EPUB, SVG… : PyMuPDF (ou Pillow pour les autres images) ;
- HTML, Markdown, CSV, e-mails (.eml), texte et code : mis en page ici.
Tout reste sur l'ordinateur : rien n'est envoyé nulle part.
"""
import csv
import html
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

OFFICE_TEXTE = {".doc", ".docx", ".docm", ".dot", ".dotx", ".odt", ".rtf", ".wpd", ".wps", ".pages", ".fodt",
                ".vsd", ".vsdx", ".pub", ".odg"}
OFFICE_CALCUL = {".xls", ".xlsx", ".xlsm", ".xlsb", ".ods", ".fods", ".numbers"}
OFFICE_PRESENTATION = {".ppt", ".pptx", ".pptm", ".pps", ".ppsx", ".odp", ".fodp", ".key"}
OFFICE = OFFICE_TEXTE | OFFICE_CALCUL | OFFICE_PRESENTATION
MUPDF = {".xps", ".oxps", ".epub", ".mobi", ".fb2", ".cbz", ".svg"}
IMAGES = {".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".pnm", ".pbm",
          ".pgm", ".ppm", ".jxr", ".jp2", ".j2k", ".ico", ".heic", ".heif", ".psd", ".tga"}
HTML = {".html", ".htm", ".xhtml", ".mht"}
MARKDOWN = {".md", ".markdown"}
TABLEAUX = {".csv", ".tsv"}

# Pour la boîte « Ouvrir » du lecteur
TYPES_FICHIERS = [
    ("Tous les documents", "*.*"),
    ("PDF", "*.pdf"),
    ("Word, OpenDocument, RTF", " ".join("*" + e for e in sorted(OFFICE_TEXTE))),
    ("Excel, tableurs, CSV", " ".join("*" + e for e in sorted(OFFICE_CALCUL | TABLEAUX))),
    ("PowerPoint, présentations", " ".join("*" + e for e in sorted(OFFICE_PRESENTATION))),
    ("Images", " ".join("*" + e for e in sorted(IMAGES))),
    ("Texte, Markdown, HTML, e-mail", "*.txt *.md *.markdown *.html *.htm *.eml *.json *.xml *.log"),
]

A4 = pymupdf.paper_rect("a4")
A4_PAYSAGE = pymupdf.paper_rect("a4-l")

CSS = """
* { font-family: sans-serif; }
body { font-size: 10.5pt; line-height: 1.35; color: #111; }
h1 { font-size: 18pt; margin: 10pt 0 6pt 0; } h2 { font-size: 15pt; margin: 9pt 0 5pt 0; }
h3 { font-size: 13pt; margin: 8pt 0 4pt 0; } h4, h5, h6 { font-size: 11pt; margin: 6pt 0 3pt 0; }
p { margin: 0 0 5pt 0; }
table { border-collapse: collapse; margin: 4pt 0 8pt 0; }
td, th { border: 0.5pt solid #999; padding: 2pt 4pt; font-size: 9pt; vertical-align: top; }
th { background-color: #e8e8e8; font-weight: bold; }
pre, code { font-family: monospace; font-size: 9pt; }
pre { white-space: pre-wrap; background-color: #f4f4f4; padding: 4pt; }
blockquote { margin-left: 14pt; color: #444; }
.entete td { border: none; padding: 1pt 6pt 1pt 0; font-size: 10pt; }
.note { color: #666; font-size: 9pt; }
"""


class ConversionImpossible(Exception):
    pass


def est_pdf(chemin):
    chemin = Path(chemin)
    if chemin.suffix.lower() == ".pdf":
        return True
    try:
        with open(chemin, "rb") as f:
            return f.read(1024).lstrip().startswith(b"%PDF")
    except OSError:
        return False


def dossier_temporaire():
    return Path(tempfile.mkdtemp(prefix="anonymiseur_conversion_"))


def convertir(chemin, dossier=None):
    """Convertit le fichier en PDF et renvoie le chemin du PDF créé (dans un dossier temporaire)."""
    chemin = Path(chemin)
    if not chemin.is_file():
        raise ConversionImpossible(f"« {chemin.name} » est introuvable ou n'est pas un fichier.")
    dossier = Path(dossier) if dossier else dossier_temporaire()
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / (chemin.stem + ".pdf")
    ext = chemin.suffix.lower()
    erreurs = []

    def essayer(fonction, *args):
        try:
            resultat = fonction(chemin, cible, *args)
            if resultat is not None and cible.exists() and cible.stat().st_size > 0 and _pdf_valide(cible):
                return True
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"{getattr(fonction, '__name__', '?')} : {e}")
        if cible.exists():
            try:
                cible.unlink()
            except OSError:
                pass
        return False

    if ext in OFFICE:
        if essayer(_par_office) or essayer(_par_libreoffice):
            return cible
        if ext in {".docx", ".docm", ".dotx"} and essayer(_docx_ici):
            return cible
        if ext in {".xlsx", ".xlsm"} and essayer(_xlsx_ici):
            return cible
        if ext in {".pptx", ".pptm", ".ppsx"} and essayer(_pptx_ici):
            return cible
        if ext in {".doc", ".rtf", ".odt", ".docx", ".wpd"} and essayer(_par_textutil):
            return cible
        if ext in {".odt", ".ods", ".odp"} and essayer(_opendocument_ici):
            return cible
        raise ConversionImpossible(
            f"« {chemin.name} » : ce format a besoin de Microsoft Office ou de LibreOffice (gratuit) pour être "
            "converti en PDF. Installez LibreOffice, ou ouvrez le fichier dans son logiciel et faites "
            "« Enregistrer sous… » PDF." + _details(erreurs))
    if ext in IMAGES:
        if essayer(_image_ici):
            return cible
    elif ext in MUPDF:
        if essayer(_par_mupdf):
            return cible
    elif ext in HTML:
        if essayer(_html_ici):
            return cible
    elif ext in MARKDOWN:
        if essayer(_markdown_ici):
            return cible
    elif ext in TABLEAUX:
        if essayer(_csv_ici):
            return cible
    elif ext == ".eml":
        if essayer(_eml_ici):
            return cible
    # Format inconnu : PyMuPDF sait peut-être le lire, sinon c'est une image, sinon du texte.
    for fonction in (_par_mupdf, _image_ici, _texte_ici):
        if essayer(fonction):
            return cible
    raise ConversionImpossible(f"« {chemin.name} » : format non reconnu, impossible de le convertir en PDF."
                               + _details(erreurs))


def _details(erreurs):
    return ("\n\nDétails : " + " ; ".join(erreurs[-3:])) if erreurs else ""


def _pdf_valide(chemin):
    try:
        with pymupdf.open(str(chemin)) as d:
            return d.is_pdf and len(d) > 0
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ logiciels installés

def _par_office(chemin, cible):
    """Word, Excel ou PowerPoint (Windows) : la meilleure fidélité."""
    if sys.platform != "win32":
        return None
    import pythoncom
    import win32com.client
    ext = chemin.suffix.lower()
    source, sortie = str(chemin.resolve()), str(cible.resolve())
    pythoncom.CoInitialize()
    try:
        if ext in OFFICE_CALCUL:
            appli = win32com.client.DispatchEx("Excel.Application")
            try:
                appli.Visible, appli.DisplayAlerts = False, False
                c = appli.Workbooks.Open(source, ReadOnly=True, AddToMru=False, UpdateLinks=0)
                try:
                    c.ExportAsFixedFormat(0, sortie)
                finally:
                    c.Close(False)
            finally:
                appli.Quit()
        elif ext in OFFICE_PRESENTATION:
            appli = win32com.client.DispatchEx("PowerPoint.Application")
            try:
                p = appli.Presentations.Open(source, ReadOnly=True, Untitled=False, WithWindow=False)
                try:
                    p.SaveAs(sortie, 32)  # ppSaveAsPDF
                finally:
                    p.Close()
            finally:
                appli.Quit()
        else:
            appli = win32com.client.DispatchEx("Word.Application")
            try:
                appli.Visible, appli.DisplayAlerts = False, 0
                d = appli.Documents.Open(source, ReadOnly=True, AddToRecentFiles=False, ConfirmConversions=False)
                try:
                    d.ExportAsFixedFormat(sortie, 17)  # wdExportFormatPDF
                finally:
                    d.Close(False)
            finally:
                appli.Quit()
    finally:
        pythoncom.CoUninitialize()
    return cible


def chemin_libreoffice():
    trouve = shutil.which("soffice") or shutil.which("libreoffice")
    if trouve:
        return trouve
    candidats = [r"C:\Program Files\LibreOffice\program\soffice.exe",
                 r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
                 "/Applications/LibreOffice.app/Contents/MacOS/soffice",
                 str(Path.home() / "Applications/LibreOffice.app/Contents/MacOS/soffice")]
    return next((c for c in candidats if Path(c).exists()), None)


def _par_libreoffice(chemin, cible):
    lo = chemin_libreoffice()
    if not lo:
        return None
    profil = Path(tempfile.mkdtemp(prefix="anonymiseur_lo_"))  # profil à part : pas de conflit avec un LibreOffice ouvert
    sortie = Path(tempfile.mkdtemp(prefix="anonymiseur_lo_sortie_"))
    try:
        subprocess.run([lo, f"-env:UserInstallation={profil.as_uri()}", "--headless", "--norestore",
                        "--convert-to", "pdf", "--outdir", str(sortie), str(chemin.resolve())],
                       capture_output=True, timeout=300, stdin=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        produits = list(sortie.glob("*.pdf"))
        if not produits:
            return None
        shutil.move(str(produits[0]), str(cible))
        return cible
    finally:
        shutil.rmtree(profil, ignore_errors=True)
        shutil.rmtree(sortie, ignore_errors=True)


def _par_textutil(chemin, cible):
    """Mac : textutil (fourni avec macOS) lit .doc, .docx, .rtf, .odt et les donne en HTML."""
    if sys.platform != "darwin" or not shutil.which("textutil"):
        return None
    r = subprocess.run(["textutil", "-convert", "html", "-stdout", str(chemin)], capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        return None
    return html_vers_pdf(r.stdout.decode("utf-8", "replace"), cible)


def _par_mupdf(chemin, cible):
    with pymupdf.open(str(chemin)) as d:
        if d.is_pdf:
            d.save(str(cible))
            return cible
        if d.is_reflowable:
            d.layout(rect=A4)
        octets = d.convert_to_pdf()
    with pymupdf.open("pdf", octets) as p:
        if len(p) == 0:
            return None
        p.save(str(cible), garbage=3, deflate=True)
    return cible


# ------------------------------------------------------------------ rendus faits ici

def html_vers_pdf(contenu_html, cible, dossier_ressources=None, page=A4, css=CSS):
    """Met en page du HTML sur des pages A4 (marges 1,8 cm)."""
    archive = pymupdf.Archive(str(dossier_ressources)) if dossier_ressources else None
    histoire = pymupdf.Story(html=contenu_html, user_css=css, archive=archive)
    tampon = io.BytesIO()
    ecrivain = pymupdf.DocumentWriter(tampon)
    zone = page + (51, 51, -51, -51)
    plus = True
    pages = 0
    while plus:
        appareil = ecrivain.begin_page(page)
        plus, _ = histoire.place(zone)
        histoire.draw(appareil)
        ecrivain.end_page()
        pages += 1
        if pages > 5000:
            break
    ecrivain.close()
    with pymupdf.open("pdf", tampon.getvalue()) as d:
        d.save(str(cible), garbage=3, deflate=True)
    return cible


def _lire_texte(chemin):
    octets = Path(chemin).read_bytes()
    if b"\x00" in octets[:4096] and not octets.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ConversionImpossible("fichier binaire")
    for codage in ("utf-8-sig", "utf-16") if octets.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig",):
        try:
            return octets.decode(codage)
        except UnicodeDecodeError:
            pass
    texte = octets.decode("cp1252", "replace")
    illisibles = sum(1 for c in texte[:4000] if ord(c) < 32 and c not in "\r\n\t\f")
    if illisibles > len(texte[:4000]) * 0.05:
        raise ConversionImpossible("fichier binaire")
    return texte


def _texte_ici(chemin, cible):
    texte = _lire_texte(chemin).replace("\r\n", "\n").replace("\r", "\n")
    corps = f"<pre style='background-color: white; padding: 0'>{html.escape(texte)}</pre>"
    return html_vers_pdf(f"<html><body>{corps}</body></html>", cible)


def _html_ici(chemin, cible):
    texte = _lire_texte(chemin)
    texte = re.sub(r"(?is)<script.*?</script>", "", texte)
    return html_vers_pdf(texte, cible, dossier_ressources=chemin.parent)


def _image_ici(chemin, cible):
    try:
        return _par_mupdf_image(chemin, cible)
    except Exception:  # noqa: BLE001
        pass
    from PIL import Image, ImageSequence
    try:
        import pillow_heif  # noqa: F401
        pillow_heif.register_heif_opener()
    except Exception:  # noqa: BLE001
        pass
    sortie = pymupdf.open()
    with Image.open(chemin) as image:
        for vue in ImageSequence.Iterator(image):
            vue = vue.convert("RGBA") if vue.mode in ("P", "LA", "RGBA") else vue.convert("RGB")
            if vue.mode == "RGBA":
                fond = Image.new("RGB", vue.size, "white")
                fond.paste(vue, mask=vue.split()[3])
                vue = fond
            tampon = io.BytesIO()
            vue.save(tampon, "PNG")
            _page_image(sortie, tampon.getvalue(), vue.size, vue.info.get("dpi"))
    if len(sortie) == 0:
        return None
    sortie.save(str(cible), garbage=3, deflate=True)
    return cible


def _page_image(sortie, octets, taille, dpi=None):
    try:
        dpi = float(dpi[0]) if dpi else 0
    except (TypeError, ValueError, IndexError):
        dpi = 0
    if not 50 <= dpi <= 1200:
        dpi = 150 if max(taille) > 1600 else 96
    largeur, hauteur = taille[0] * 72 / dpi, taille[1] * 72 / dpi
    page = sortie.new_page(width=largeur, height=hauteur)
    page.insert_image(page.rect, stream=octets)


def _par_mupdf_image(chemin, cible):
    with pymupdf.open(str(chemin)) as d:
        octets = d.convert_to_pdf()
    with pymupdf.open("pdf", octets) as p:
        if len(p) == 0:
            raise ConversionImpossible("image vide")
        p.save(str(cible), garbage=3, deflate=True)
    return cible


def _markdown_ici(chemin, cible):
    return html_vers_pdf(markdown_vers_html(_lire_texte(chemin)), cible, dossier_ressources=chemin.parent)


def _en_ligne(texte):
    t = html.escape(texte, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)", r'<img src="\2" alt="\1"/>', t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)[^)]*\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)",
               lambda m: f"<i>{m.group(1) or m.group(2)}</i>", t)
    t = re.sub(r"~~(.+?)~~", r"<s>\1</s>", t)
    return t


def markdown_vers_html(texte):
    """Markdown courant (titres, listes, gras, italique, code, liens, citations, tableaux)."""
    lignes = texte.replace("\r\n", "\n").split("\n")
    sortie, i = [], 0
    paragraphe = []

    def finir_paragraphe():
        if paragraphe:
            sortie.append("<p>" + "<br/>".join(_en_ligne(x) for x in paragraphe) + "</p>")
            paragraphe.clear()

    while i < len(lignes):
        ligne = lignes[i]
        brut = ligne.strip()
        if brut.startswith("```") or brut.startswith("~~~"):
            finir_paragraphe()
            bloc, i = [], i + 1
            while i < len(lignes) and not lignes[i].strip().startswith(brut[:3]):
                bloc.append(lignes[i])
                i += 1
            sortie.append("<pre>" + html.escape("\n".join(bloc)) + "</pre>")
        elif not brut:
            finir_paragraphe()
        elif m := re.match(r"(#{1,6})\s+(.*?)\s*#*$", brut):
            finir_paragraphe()
            n = len(m.group(1))
            sortie.append(f"<h{n}>{_en_ligne(m.group(2))}</h{n}>")
        elif re.match(r"^(\*\s*){3,}$|^(-\s*){3,}$|^(_\s*){3,}$", brut):
            finir_paragraphe()
            sortie.append("<hr/>")
        elif brut.startswith("|") and i + 1 < len(lignes) and re.match(r"^\|?\s*:?-+", lignes[i + 1].strip()):
            finir_paragraphe()

            def cellules(x):
                return [c.strip() for c in x.strip().strip("|").split("|")]
            tete = cellules(brut)
            corps, i = [], i + 2
            while i < len(lignes) and lignes[i].strip().startswith("|"):
                corps.append(cellules(lignes[i]))
                i += 1
            i -= 1
            sortie.append("<table><tr>" + "".join(f"<th>{_en_ligne(c)}</th>" for c in tete) + "</tr>"
                          + "".join("<tr>" + "".join(f"<td>{_en_ligne(c)}</td>" for c in r) + "</tr>" for r in corps)
                          + "</table>")
        elif re.match(r"^([-*+]|\d+[.)])\s+", brut):
            finir_paragraphe()
            ordonnee = bool(re.match(r"^\d", brut))
            balise = "ol" if ordonnee else "ul"
            elements = []
            while i < len(lignes) and (m := re.match(r"^\s*([-*+]|\d+[.)])\s+(.*)", lignes[i])):
                contenu = m.group(2)
                contenu = re.sub(r"^\[ \]\s*", "☐ ", re.sub(r"^\[[xX]\]\s*", "☑ ", contenu))
                retrait = len(lignes[i]) - len(lignes[i].lstrip())
                elements.append(f"<li style='margin-left: {retrait * 6}pt'>{_en_ligne(contenu)}</li>")
                i += 1
            i -= 1
            sortie.append(f"<{balise}>" + "".join(elements) + f"</{balise}>")
        elif brut.startswith(">"):
            finir_paragraphe()
            bloc = []
            while i < len(lignes) and lignes[i].strip().startswith(">"):
                bloc.append(lignes[i].strip()[1:].strip())
                i += 1
            i -= 1
            sortie.append("<blockquote>" + "<br/>".join(_en_ligne(x) for x in bloc) + "</blockquote>")
        else:
            paragraphe.append(brut)
        i += 1
    finir_paragraphe()
    return "<html><body>" + "\n".join(sortie) + "</body></html>"


def _tableau_html(lignes, entete=True, limite=20000):
    morceaux = ["<table>"]
    for n, ligne in enumerate(lignes):
        if n >= limite:
            morceaux.append(f"</table><p class='note'>… {n} premières lignes seulement.</p><table>")
            break
        balise = "th" if entete and n == 0 else "td"
        morceaux.append("<tr>" + "".join(f"<{balise}>{html.escape(str(c))}</{balise}>" for c in ligne) + "</tr>")
    morceaux.append("</table>")
    return "".join(morceaux)


def _csv_ici(chemin, cible):
    texte = _lire_texte(chemin)
    try:
        dialecte = csv.Sniffer().sniff(texte[:8192], delimiters=",;\t|")
    except csv.Error:
        dialecte = "excel-tab" if chemin.suffix.lower() == ".tsv" else "excel"
    lignes = list(csv.reader(io.StringIO(texte), dialecte))
    colonnes = max((len(r) for r in lignes), default=0)
    page = A4_PAYSAGE if colonnes > 6 else A4
    return html_vers_pdf("<html><body>" + _tableau_html(lignes) + "</body></html>", cible, page=page)


def _eml_ici(chemin, cible):
    import email
    from email import policy
    with open(chemin, "rb") as f:
        message = email.message_from_binary_file(f, policy=policy.default)
    entete = "".join(f"<tr><td><b>{nom}</b></td><td>{html.escape(str(message[cle]))}</td></tr>"
                     for cle, nom in (("From", "De"), ("To", "À"), ("Cc", "Cc"), ("Date", "Date"),
                                      ("Subject", "Objet")) if message[cle])
    corps = message.get_body(preferencelist=("html", "plain"))
    contenu = ""
    if corps is not None:
        contenu = corps.get_content()
        if corps.get_content_type() == "text/html":
            contenu = re.sub(r"(?is)<(script|style|head).*?</\1>", "", contenu)
            contenu = re.sub(r"(?is)</?(html|body)[^>]*>", "", contenu)
        else:
            contenu = f"<pre style='background-color: white; padding: 0'>{html.escape(contenu)}</pre>"
    pieces = [p.get_filename() for p in message.iter_attachments() if p.get_filename()]
    jointes = ("<p class='note'>Pièces jointes : " + html.escape(", ".join(pieces)) + "</p>") if pieces else ""
    page = f"<html><body><table class='entete'>{entete}</table><hr/>{contenu}{jointes}</body></html>"
    return html_vers_pdf(page, cible)


def _docx_ici(chemin, cible):
    """Word sans Office ni LibreOffice : paragraphes, titres, gras/italique, listes, tableaux et images."""
    import docx
    from docx.oxml.ns import qn
    document = docx.Document(str(chemin))
    ressources = Path(tempfile.mkdtemp(prefix="anonymiseur_docx_"))
    try:
        images = {}

        def image(rid):
            if rid in images:
                return images[rid]
            try:
                partie = document.part.related_parts[rid]
                nom = f"i{len(images)}{Path(partie.partname).suffix or '.png'}"
                (ressources / nom).write_bytes(partie.blob)
                images[rid] = nom
            except Exception:  # noqa: BLE001
                images[rid] = None
            return images[rid]

        def runs(p):
            morceaux = []
            for r in p._p.iter():
                if r.tag == qn("w:r"):
                    proprietes = r.find(qn("w:rPr"))

                    def actif(nom):
                        e = proprietes.find(qn(nom)) if proprietes is not None else None
                        return e is not None and e.get(qn("w:val")) not in ("0", "false", "none")
                    texte = ""
                    for e in r:
                        if e.tag == qn("w:t"):
                            texte += html.escape(e.text or "")
                        elif e.tag == qn("w:tab"):
                            texte += "&#160;&#160;&#160;&#160;"
                        elif e.tag in (qn("w:br"), qn("w:cr")):
                            texte += "<br/>"
                        elif e.tag == qn("w:drawing"):
                            for blip in e.iter(qn("a:blip")):
                                nom = image(blip.get(qn("r:embed")))
                                etendue = next(e.iter(qn("wp:extent")), None)
                                largeur = (int(etendue.get("cx")) / 12700) if etendue is not None else 300
                                if nom:
                                    texte += f'<img src="{nom}" width="{min(largeur, 490):.0f}"/>'
                    if not texte:
                        continue
                    if actif("w:b"):
                        texte = f"<b>{texte}</b>"
                    if actif("w:i"):
                        texte = f"<i>{texte}</i>"
                    if actif("w:u"):
                        texte = f"<u>{texte}</u>"
                    if actif("w:strike"):
                        texte = f"<s>{texte}</s>"
                    morceaux.append(texte)
            return "".join(morceaux)

        def paragraphe(p):
            style = (p.style.name or "").lower() if p.style is not None else ""
            contenu = runs(p) or "&#160;"
            alignement = {0: "left", 1: "center", 2: "right", 3: "justify"}.get(
                int(p.alignment) if p.alignment is not None else -1)
            attribut = f" style='text-align: {alignement}'" if alignement else ""
            if m := re.match(r"(heading|titre)\s*(\d)", style):
                n = min(6, max(1, int(m.group(2))))
                return f"<h{n}{attribut}>{contenu}</h{n}>"
            if style in ("title", "titre"):
                return f"<h1{attribut}>{contenu}</h1>"
            if p._p.find(qn("w:pPr")) is not None and p._p.find(qn("w:pPr")).find(qn("w:numPr")) is not None \
                    or "list" in style or "liste" in style:
                return f"<p style='margin-left: 14pt'>•&#160;{contenu}</p>"
            return f"<p{attribut}>{contenu}</p>"

        def tableau(t):
            lignes = []
            for rangee in t.rows:
                cellules, vues = [], set()
                for c in rangee.cells:
                    if id(c._tc) in vues:
                        continue
                    vues.add(id(c._tc))
                    cellules.append("<td>" + "".join(paragraphe(p) for p in c.paragraphs) + "</td>")
                lignes.append("<tr>" + "".join(cellules) + "</tr>")
            return "<table>" + "".join(lignes) + "</table>"

        corps = []
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        for element in document.element.body.iterchildren():
            if element.tag == qn("w:p"):
                corps.append(paragraphe(Paragraph(element, document)))
            elif element.tag == qn("w:tbl"):
                corps.append(tableau(Table(element, document)))
        section = document.sections[0] if document.sections else None
        page = A4
        if section is not None and section.page_width and section.page_height:
            page = pymupdf.Rect(0, 0, section.page_width.pt, section.page_height.pt)
        return html_vers_pdf("<html><body>" + "\n".join(corps) + "</body></html>", cible, ressources, page=page)
    finally:
        shutil.rmtree(ressources, ignore_errors=True)


def _xlsx_ici(chemin, cible):
    """Excel sans Office ni LibreOffice : chaque feuille en tableau (valeurs calculées)."""
    import openpyxl
    classeur = openpyxl.load_workbook(str(chemin), data_only=True, read_only=True)
    morceaux, large = [], False
    try:
        for feuille in classeur.worksheets:
            lignes = [["" if v is None else v for v in r] for r in feuille.iter_rows(values_only=True)]
            while lignes and not any(str(v).strip() for v in lignes[-1]):
                lignes.pop()
            if not lignes:
                continue
            utiles = max(max((i + 1 for i, v in enumerate(r) if str(v).strip()), default=0) for r in lignes)
            lignes = [r[:utiles] for r in lignes]
            large = large or utiles > 6
            morceaux.append(f"<h2>{html.escape(feuille.title)}</h2>" + _tableau_html(lignes, entete=False))
    finally:
        classeur.close()
    if not morceaux:
        morceaux.append("<p class='note'>Classeur vide.</p>")
    return html_vers_pdf("<html><body>" + "".join(morceaux) + "</body></html>", cible,
                         page=A4_PAYSAGE if large else A4)


def _pptx_ici(chemin, cible):
    """PowerPoint sans Office ni LibreOffice : une page par diapositive, textes et images à leur place."""
    import pptx
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    presentation = pptx.Presentation(str(chemin))
    largeur = (presentation.slide_width or 9144000) / 12700
    hauteur = (presentation.slide_height or 6858000) / 12700
    sortie = pymupdf.open()

    def formes(collection, page):
        for forme in collection:
            try:
                if forme.shape_type == MSO_SHAPE_TYPE.GROUP:
                    formes(forme.shapes, page)
                    continue
                if forme.left is None or forme.width is None:
                    continue
                zone = pymupdf.Rect(forme.left / 12700, forme.top / 12700, (forme.left + forme.width) / 12700,
                                    (forme.top + forme.height) / 12700)
                if forme.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    page.insert_image(zone, stream=forme.image.blob, keep_proportion=False)
                elif getattr(forme, "has_table", False) and forme.has_table:
                    lignes = [[c.text for c in r.cells] for r in forme.table.rows]
                    page.insert_htmlbox(zone, _tableau_html(lignes), css=CSS)
                elif getattr(forme, "has_text_frame", False) and forme.has_text_frame and forme.text_frame.text.strip():
                    paragraphes = []
                    for p in forme.text_frame.paragraphs:
                        texte = "".join((f"<b>{html.escape(r.text)}</b>" if r.font.bold else html.escape(r.text))
                                        for r in p.runs) or "&#160;"
                        taille = next((r.font.size.pt for r in p.runs if r.font.size), None)
                        style = f"font-size: {taille:.0f}pt;" if taille else ""
                        paragraphes.append(f"<p style='{style}'>{texte}</p>")
                    page.insert_htmlbox(zone, "".join(paragraphes), css=CSS + "body { font-size: 18pt; }")
            except Exception:  # noqa: BLE001
                continue

    for diapo in presentation.slides:
        page = sortie.new_page(width=largeur, height=hauteur)
        formes(diapo.shapes, page)
    if len(sortie) == 0:
        return None
    sortie.save(str(cible), garbage=3, deflate=True)
    return cible


def _opendocument_ici(chemin, cible):
    """OpenDocument sans LibreOffice : le texte (content.xml)."""
    import zipfile
    from lxml import etree
    with zipfile.ZipFile(chemin) as z:
        racine = etree.fromstring(z.read("content.xml"))
    texte_ns = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    morceaux = []
    for e in racine.iter(f"{{{texte_ns}}}h", f"{{{texte_ns}}}p"):
        contenu = html.escape("".join(e.itertext()))
        morceaux.append(f"<h2>{contenu}</h2>" if e.tag.endswith("}h") else f"<p>{contenu or '&#160;'}</p>")
    return html_vers_pdf("<html><body>" + "".join(morceaux) + "</body></html>", cible)


def nettoyer(chemin_pdf):
    """Supprime le dossier temporaire d'une conversion."""
    try:
        dossier = Path(chemin_pdf).parent
        if dossier.name.startswith("anonymiseur_conversion_") and os.path.isdir(dossier):
            shutil.rmtree(dossier, ignore_errors=True)
    except Exception:  # noqa: BLE001
        pass
