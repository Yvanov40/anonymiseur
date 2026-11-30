@echo off
rem Desinstallation de l'Anonymiseur. Vos documents et vos cles de pseudonymes ne sont pas touches.
taskkill /im Anonymiseur.exe /f >nul 2>nul
del /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Anonymiseur.lnk" >nul 2>nul
powershell -NoProfile -Command "Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Anonymiseur.lnk') -ErrorAction SilentlyContinue" >nul 2>nul
cd /d "%TEMP%"
echo  L'Anonymiseur a ete desinstalle.
pause
start "" /b cmd /c rmdir /s /q "%LOCALAPPDATA%\Programs\Anonymiseur"
