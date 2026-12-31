param([string]$Python, [switch]$SkipTests)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (!$Python) {
    $Python = '.\.venv\Scripts\python.exe'
    if (!(Test-Path $Python)) {
        py -3.14 -m venv .venv
        if ($LASTEXITCODE) {throw 'Python 3.14 required'}
    }
    & $Python -m pip install -r requirements.txt
    if ($LASTEXITCODE) {throw 'Dependency install failed'}
}
$env:QT_API='pyqt6'
if (!$SkipTests) {
    & $Python -m unittest -q downloader.test_core editor.test_core editor.test_queue test_engine test_glossary publisher.test_core test_updates
    if ($LASTEXITCODE) {throw 'Core tests failed'}
    & $Python main.py --self-test
    if ($LASTEXITCODE) {throw 'Combined UI check failed'}
}
& $Python -m PyInstaller --clean --noconfirm --onefile --windowed --name RanobeStudio --icon studio.ico --add-data "studio.ico;." --add-data "scenes;scenes" --add-data "changes;changes" --add-data "ART.md;." --add-data "prompts;prompts" --add-data "moon.jpg;." --collect-data qtawesome --collect-data opencc --collect-data certifi --hidden-import PyQt6.QtSvg --exclude-module tkinter --exclude-module PyQt6.QtWebEngineCore --exclude-module PyQt6.QtWebEngineWidgets --exclude-module PyQt6.QtQml --exclude-module PyQt6.QtQuick main.py
if ($LASTEXITCODE) {throw 'Packaging failed'}
$test=Start-Process -FilePath '.\dist\RanobeStudio.exe' -WindowStyle Hidden -ArgumentList '--self-test' -PassThru
if (!$test.WaitForExit(90000)) {throw 'EXE test timeout'}
if ($test.ExitCode) {throw "EXE test failed with status $($test.ExitCode)"}
Get-Item '.\dist\RanobeStudio.exe'
