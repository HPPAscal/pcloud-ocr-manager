$ErrorActionPreference = 'Stop'
try {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw 'Bitte Microsoft App Installer aus dem Microsoft Store installieren.' }
    foreach ($id in @('Python.Python.3.12','UB-Mannheim.TesseractOCR','ArtifexSoftware.GhostScript')) {
        winget list --id $id --exact --accept-source-agreements | Out-Host
        if ($LASTEXITCODE -ne 0) {
            winget install --id $id --exact --accept-package-agreements --accept-source-agreements
            if ($LASTEXITCODE -ne 0) { throw "Installation fehlgeschlagen: $id" }
        }
    }
    $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
    $python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    if (-not (Test-Path $python)) {
        $python = & py -3.12 -c "import sys; print(sys.executable)"
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 nicht gefunden.' }
    }
    & $python -m pip install ocrmypdf
    if ($LASTEXITCODE -ne 0) { throw 'OCRmyPDF Installation fehlgeschlagen.' }
    $scripts = & $python -c "import sysconfig; print(sysconfig.get_path('scripts'))"
    $tess = Join-Path $env:ProgramFiles 'Tesseract-OCR'
    if (-not (Test-Path "$tess\tesseract.exe")) { throw 'Tesseract nicht am Standardort gefunden.' }
    foreach ($lang in @('deu','eng')) {
        if (-not (Test-Path "$tess\tessdata\$lang.traineddata")) {
            Invoke-WebRequest "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/$lang.traineddata" -OutFile "$tess\tessdata\$lang.traineddata"
        }
    }
    $gs = Get-ChildItem "$env:ProgramFiles\gs" -Directory | Sort-Object Name -Descending | Select-Object -First 1
    if (-not $gs) { throw 'Ghostscript nicht gefunden.' }
    $extra = @($scripts,$tess,(Join-Path $gs.FullName 'bin'))
    $old = [Environment]::GetEnvironmentVariable('Path','User')
    $new = (($old -split ';' | Where-Object { $_ }) + $extra | Select-Object -Unique) -join ';'
    [Environment]::SetEnvironmentVariable('Path',$new,'User')
    $env:Path += ';' + ($extra -join ';')
    & "$scripts\ocrmypdf.exe" --version
    if ($LASTEXITCODE -ne 0) { throw 'OCRmyPDF Prüfung fehlgeschlagen.' }
    & "$tess\tesseract.exe" --list-langs
    if ($LASTEXITCODE -ne 0) { throw 'Tesseract Prüfung fehlgeschlagen.' }
    Write-Host 'Installation abgeschlossen. Bitte OCR Manager neu starten.' -ForegroundColor Green
} catch {
    Write-Host $_ -ForegroundColor Red
    exit 1
}
