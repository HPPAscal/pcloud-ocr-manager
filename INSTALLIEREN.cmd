@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-OCR.ps1"
if errorlevel 1 echo Installation fehlgeschlagen. Bitte Fehlermeldung beachten.
pause
