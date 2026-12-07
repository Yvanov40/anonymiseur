; Installateur Windows de Liasse (Inno Setup) — installation pour l'utilisateur, sans droits admin
#ifndef Version
  #define Version "0.0"
#endif

[Setup]
AppId={{7E3F2A1C-5B8D-4C6E-9A2F-1D4B8E6C3A90}
AppName=Liasse
AppVersion={#Version}
AppPublisher=Usage interne
DefaultDirName={autopf}\Anonymiseur
DefaultGroupName=Liasse
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=sortie
OutputBaseFilename=Installer-Liasse-{#Version}
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\Anonymiseur.exe
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
ChangesAssociations=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Créer une icône sur le Bureau"; GroupDescription: "Raccourcis :"
Name: "lecteurpdf"; Description: "Proposer Liasse pour ouvrir les PDF (« Ouvrir avec », lecteur par défaut)"; GroupDescription: "Lecteur PDF :"

[InstallDelete]
; une mise à jour remplace proprement l'ancienne version
Type: filesandordirs; Name: "{app}\_internal"
; ancien nom de l'application (« Anonymiseur ») : ses raccourcis laissent la place à ceux de Liasse
Type: files; Name: "{autoprograms}\Anonymiseur.lnk"
Type: files; Name: "{autodesktop}\Anonymiseur.lnk"

[Files]
Source: "dist\Anonymiseur\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
; Lecteur PDF : Liasse apparaît dans « Ouvrir avec » et dans « Applications par défaut » (pour ce compte).
; Les noms internes « Anonymiseur » (programme, ProgID) sont gardés : le choix « Toujours » déjà fait reste valable.
; Windows ne laisse pas un programme se déclarer seul lecteur par défaut : il suffit de choisir « Toujours ».
Root: HKA; Subkey: "Software\Classes\Anonymiseur.PDF"; ValueType: string; ValueName: ""; ValueData: "Document PDF"; Flags: uninsdeletekey; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Classes\Anonymiseur.PDF"; ValueType: string; ValueName: "FriendlyTypeName"; ValueData: "Document PDF"; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Classes\Anonymiseur.PDF\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Anonymiseur.exe,0"; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Classes\Anonymiseur.PDF\shell\open"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "Liasse"; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Classes\Anonymiseur.PDF\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Anonymiseur.exe"" ""%1"""; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Classes\Anonymiseur.PDF\shell\print\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Anonymiseur.exe"" --imprimer ""%1"""; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "Anonymiseur.PDF"; ValueData: ""; Flags: uninsdeletevalue; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Classes\Applications\Anonymiseur.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""; Flags: uninsdeletekey; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Anonymiseur\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Liasse"; Flags: uninsdeletekey; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Anonymiseur\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Lecteur PDF : lire, annoter, signer, organiser, modifier le texte, anonymiser"; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\Anonymiseur\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "Anonymiseur.PDF"; Tasks: lecteurpdf
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "Anonymiseur"; ValueData: "Software\Anonymiseur\Capabilities"; Flags: uninsdeletevalue; Tasks: lecteurpdf

[Icons]
Name: "{autoprograms}\Liasse"; Filename: "{app}\Anonymiseur.exe"
Name: "{autodesktop}\Liasse"; Filename: "{app}\Anonymiseur.exe"; Tasks: bureau

[Run]
Filename: "{app}\Anonymiseur.exe"; Description: "Lancer Liasse"; Flags: nowait postinstall
