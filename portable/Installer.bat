@echo off
rem Installation de Liasse pour votre compte, sans droits administrateur.
rem Aucun programme n'est lance depuis le dossier temporaire de Windows.
cd /d "%~dp0"
set "DEST=%LOCALAPPDATA%\Programs\Anonymiseur"
echo.
echo  ===== Installation de Liasse =====
echo.
if not exist "%~dp0Anonymiseur\Anonymiseur.exe" goto zip
taskkill /im Anonymiseur.exe /f >nul 2>nul
rem On laisse a Windows le temps de liberer les fichiers de l'ancienne version
timeout /t 3 /nobreak >nul
echo  Copie des fichiers dans %DEST% (environ 500 Mo, patience)...
if exist "%DEST%\_internal" rmdir /s /q "%DEST%\_internal" >nul 2>nul
if exist "%DEST%\_internal" (
  timeout /t 5 /nobreak >nul
  rmdir /s /q "%DEST%\_internal" >nul 2>nul
)
robocopy "%~dp0Anonymiseur" "%DEST%" /E /R:10 /W:2 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto erreur
copy /y "%~dp0Desinstaller.bat" "%DEST%\Desinstaller.bat" >nul

echo  Creation des raccourcis (menu Demarrer et Bureau)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath $env:LOCALAPPDATA\Programs\Anonymiseur -Recurse -File | Unblock-File -ErrorAction SilentlyContinue; $s = New-Object -ComObject WScript.Shell; foreach ($d in @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'))) { Remove-Item -LiteralPath (Join-Path $d 'Anonymiseur.lnk') -ErrorAction SilentlyContinue; $l = $s.CreateShortcut((Join-Path $d 'Liasse.lnk')); $l.TargetPath = \"$env:LOCALAPPDATA\Programs\Anonymiseur\Anonymiseur.exe\"; $l.WorkingDirectory = \"$env:LOCALAPPDATA\Programs\Anonymiseur\"; $l.Save() }" >nul 2>nul
if errorlevel 1 (
  echo  Raccourcis non crees : lancez directement
  echo  %DEST%\Anonymiseur.exe
)
echo.
echo  Installation terminee. Liasse va s'ouvrir.
echo  Vous pouvez ensuite supprimer ce dossier et le fichier zip telecharge.
echo.
start "" "%DEST%\Anonymiseur.exe"
pause
exit /b

:zip
echo  Le dossier "Anonymiseur" est introuvable a cote de ce fichier.
echo  Faites d'abord : clic droit sur le zip, puis "Extraire tout".
echo.
pause
exit /b

:erreur
echo.
echo  La copie a echoue. Faites une capture de cette fenetre et envoyez-la.
echo.
pause
