@echo off
rem Desinstallation de Liasse (anciennement Anonymiseur). Vos documents et vos cles de pseudonymes ne sont pas touches.
taskkill /im Anonymiseur.exe /f >nul 2>nul
del /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Anonymiseur.lnk" >nul 2>nul
del /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Liasse.lnk" >nul 2>nul
powershell -NoProfile -Command "Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Anonymiseur.lnk') -ErrorAction SilentlyContinue; Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Liasse.lnk') -ErrorAction SilentlyContinue" >nul 2>nul
rem Lecteur PDF : l'Anonymiseur est retire de la liste "Ouvrir avec"
reg delete "HKCU\Software\Classes\Anonymiseur.PDF" /f >nul 2>nul
reg delete "HKCU\Software\Classes\.pdf\OpenWithProgids" /v Anonymiseur.PDF /f >nul 2>nul
reg delete "HKCU\Software\Classes\Applications\Anonymiseur.exe" /f >nul 2>nul
reg delete "HKCU\Software\Anonymiseur" /f >nul 2>nul
reg delete "HKCU\Software\RegisteredApplications" /v Anonymiseur /f >nul 2>nul
cd /d "%TEMP%"
echo  Liasse a ete desinstalle.
pause
start "" /b cmd /c rmdir /s /q "%LOCALAPPDATA%\Programs\Anonymiseur"
