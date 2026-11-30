; Installateur Windows de l'Anonymiseur (Inno Setup) — installation pour l'utilisateur, sans droits admin
#ifndef Version
  #define Version "0.0"
#endif

[Setup]
AppId={{7E3F2A1C-5B8D-4C6E-9A2F-1D4B8E6C3A90}
AppName=Anonymiseur
AppVersion={#Version}
AppPublisher=Usage interne
DefaultDirName={autopf}\Anonymiseur
DefaultGroupName=Anonymiseur
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=sortie
OutputBaseFilename=Installer-Anonymiseur-{#Version}
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\Anonymiseur.exe
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Créer une icône sur le Bureau"; GroupDescription: "Raccourcis :"

[InstallDelete]
; une mise à jour remplace proprement l'ancienne version
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Anonymiseur\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Anonymiseur"; Filename: "{app}\Anonymiseur.exe"
Name: "{autodesktop}\Anonymiseur"; Filename: "{app}\Anonymiseur.exe"; Tasks: bureau

[Run]
Filename: "{app}\Anonymiseur.exe"; Description: "Lancer l'Anonymiseur"; Flags: nowait postinstall
