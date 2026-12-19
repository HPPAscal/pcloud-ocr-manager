# pCloud OCR Manager 1.0 – Beta

Kostenlose Windows-Anwendung für automatische Texterkennung (OCR) von PDFs im pCloud-Drive-Ordner. Die PDFs werden **lokal** verarbeitet und von pCloud Drive zurück synchronisiert. Dein Computer muss dafür eingeschaltet sein.

## EXE herunterladen

1. Im Repository auf [Actions](https://github.com/HPPAscal/pcloud-ocr-manager/actions) klicken.
2. **Windows EXE erstellen** → letzten **erfolgreichen** Lauf öffnen.
3. Unter **Artifacts** das Paket **pCloud-OCR-Manager-Windows** herunterladen und entpacken.
4. Die Datei **pCloud-OCR-Manager.exe** öffnen.

**Achtung: Die EXE ist noch kein vollständiges OCR-Installationspaket.** Kostenlos zusätzlich installieren:
- [OCRmyPDF für Windows](https://ocrmypdf.readthedocs.io/en/latest/installation.html)
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) mit Deutsch und Englisch
- [Ghostscript](https://ghostscript.com/releases/gsdnld.html), falls von OCRmyPDF benötigt

Prüfe in der Eingabeaufforderung, dass \`ocrmypdf --version\` funktioniert. OCRmyPDF, Tesseract und Ghostscript müssen für deinen Windows-Benutzer richtig eingerichtet sein.

## Bedienung

1. pCloud Drive auf Windows installieren und anmelden.
2. Deinen pCloud-Ordner wählen. Alle Unterordner werden durchsucht.
3. Einen **separaten lokalen Sicherungsordner außerhalb von pCloud** wählen.
4. Zuerst **Testmodus** mit einem kleinen Testordner laufen lassen; dabei wird nichts geändert.
5. Testmodus deaktivieren und die Ersetzung bestätigen. Nach erfolgreicher OCR wird jede Originaldatei lokal gesichert und am bisherigen Speicherort ersetzt.
6. Automatische Wiederholung aktivieren: alle 5, 15, 30 oder 60 Minuten, **solange das Programm geöffnet ist**.

## Sicherheitsmerkmale

- Kein pCloud-Passwort nötig; das Programm arbeitet über pCloud Drive.
- Fehlerhafte OCR-Ausgaben dürfen die Originaldatei nicht überschreiben.
- Bereits durchsuchbare PDFs werden ausgelassen.
- Verschlüsselte und erkannte signierte PDFs werden ausgelassen.
- **Unbedingt beachten:** Die Erkennung digitaler Signaturen ist nicht lückenlos. Rechtlich wichtige oder signierte Dokumente nicht ungeprüft verarbeiten!
- Bei pCloud-Synchronisierung können Dateikonflikte auftreten. Deshalb erst mit Testdateien ausprobieren.
- Verarbeitungsstatus und Einstellungen unter \`%LOCALAPPDATA%\\pCloudOCRManager\`.

## Projektstatus und Kosten

**Beta-Version**, nicht auf einem echten Windows-/pCloud-System getestet. Kostenlose quelloffene Software unter MIT-Lizenz. **Noch kein Windows-Autostart**, keine vollständig eigenständige OCR-Engine. Der Windows-Build erzeugt eine EXE der Bedienoberfläche; die OCR-Tools bleiben zusätzliche Voraussetzung.

Tests: \`python -m pip install pypdf\` und \`python -m unittest discover -s tests -v\`.
