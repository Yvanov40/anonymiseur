"""Fabrique l'application avec PyInstaller : python fabriquer.py
Résultat : dist/Anonymiseur/ (Anonymiseur.exe + _internal/). Tesseract est ajouté ensuite
dans dist/Anonymiseur/_internal/tesseract par le script de fabrication Windows."""
import os
import sys
import PyInstaller.__main__

PAQUETS = ["spacy", "fr_core_news_md", "thinc", "srsly", "spacy_legacy", "spacy_loggers", "blis", "cymem",
           "preshed", "murmurhash", "catalogue", "confection", "wasabi", "langcodes", "pymupdf",
           "pptx", "docx", "openpyxl"]
if sys.platform in ("win32", "darwin"):
    PAQUETS.append("tkinterdnd2")  # le hook officiel de PyInstaller copie aussi les binaires tkdnd
NOM = "Liasse" if sys.platform == "darwin" else "Anonymiseur"  # Windows : nom interne du programme gardé
args = ["lancer.py", "--name", NOM, "--onedir", "--noconfirm", "--clean",
        "--hidden-import", "autotest", "--hidden-import", "interface", "--hidden-import", "anonymiser",
        "--hidden-import", "echelle",
        "--hidden-import", "presse_papiers", "--hidden-import", "version",
        "--hidden-import", "metadonnees", "--hidden-import", "theme", "--hidden-import", "maj",
        "--hidden-import", "relecture", "--hidden-import", "lecteur", "--hidden-import", "comptable",
        "--hidden-import", "edition_pdf", "--hidden-import", "formulaires", "--hidden-import", "lecteur_pdf",
        "--hidden-import", "ecriture_scan", "--hidden-import", "systeme_pdf", "--hidden-import", "ocr_fr",
        "--hidden-import", "conversion_pdf", "--hidden-import", "bloc_texte",
        "--collect-submodules", "fontTools.ttLib.tables",
        "--add-data", f"mots_frequents.txt.gz{os.pathsep}.", "--add-data", f"icone.ico{os.pathsep}.",
        "--hidden-import", "PIL.ImageTk", "--hidden-import", "PIL._tkinter_finder",
        "--collect-data", "certifi",
        "--exclude-module", "torch", "--exclude-module", "matplotlib", "--exclude-module", "IPython",
        "--exclude-module", "pandas", "--exclude-module", "scipy",
        "--exclude-module", "cv2", "--exclude-module", "onnxruntime"]
for p in PAQUETS:
    args += ["--collect-all", p]
if sys.platform == "darwin":
    # Application Mac (.app) ; PyInstaller convertit l'icône .ico en .icns (Pillow)
    args += ["--windowed", "--icon", "icone.ico", "--osx-bundle-identifier", "fr.usage-interne.anonymiseur"]
if sys.platform == "win32":
    # Informations de version du .exe (éditeur, description, n° de version) : un programme « sans identité »
    # est plus souvent pris pour suspect par les antivirus
    from version import NUMERO
    n = int(NUMERO.lstrip("v"))
    champs = {"CompanyName": "Liasse", "FileDescription": "Liasse - lecteur PDF et anonymisation hors ligne",
              "FileVersion": f"{n}.0.0.0", "InternalName": "Anonymiseur", "LegalCopyright": "Liasse",
              "OriginalFilename": "Anonymiseur.exe", "ProductName": "Liasse", "ProductVersion": f"{n}.0.0.0",
              "Comments": "Fonctionne sans Internet ; aucun document n'est envoyé"}
    chaines = ",\n".join(f"        StringStruct({k!r}, {v!r})" for k, v in champs.items())
    with open("version_windows.txt", "w", encoding="utf-8") as f:
        f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({n}, 0, 0, 0), prodvers=({n}, 0, 0, 0), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040C04B0', [
{chaines}])]),
    VarFileInfo([VarStruct('Translation', [0x040C, 1200])])
  ]
)
""")
    args += ["--version-file", "version_windows.txt", "--noupx"]
    args += ["--windowed", "--icon", "icone.ico",
             "--hidden-import", "win32com.client", "--hidden-import", "pythoncom"]
PyInstaller.__main__.run(args)

if sys.platform == "darwin":
    # Lecteur PDF : le Finder propose Liasse pour ouvrir les PDF (« Ouvrir avec », lecteur par défaut)
    import plistlib
    from pathlib import Path
    info = Path(f"dist/{NOM}.app/Contents/Info.plist")
    donnees = plistlib.loads(info.read_bytes())
    donnees["CFBundleDocumentTypes"] = [{
        "CFBundleTypeName": "Document PDF", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Alternate",
        "LSItemContentTypes": ["com.adobe.pdf"], "CFBundleTypeExtensions": ["pdf"]}]
    donnees["NSHighResolutionCapable"] = True
    donnees["CFBundleDisplayName"] = donnees["CFBundleName"] = "Liasse"
    info.write_bytes(plistlib.dumps(donnees))
    print("Info.plist : PDF déclarés")
