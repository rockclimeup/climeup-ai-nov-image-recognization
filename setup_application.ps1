param([switch]$DownloadModels, [string]$PythonVersion = "3.11")
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    & py "-$PythonVersion" -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Python $PythonVersion is not installed. Install it or supply -PythonVersion 3.13 for the locally tested runtime." }
}
& '.\.venv\Scripts\python.exe' -m pip install -r requirements_application.lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
if ($DownloadModels) {
    & '.\.venv\Scripts\python.exe' prepare_models.py --download-photo --download-detector
    if ($LASTEXITCODE -ne 0) { throw 'Model preparation failed.' }
    & '.\.venv\Scripts\python.exe' prepare_independent_model.py
    if ($LASTEXITCODE -ne 0) { throw 'Independent model preparation failed.' }
    & '.\.venv\Scripts\python.exe' prepare_ocr.py
    if ($LASTEXITCODE -ne 0) { throw 'OCR model preparation failed.' }
}
& '.\.venv\Scripts\python.exe' check_environment.py
if ($LASTEXITCODE -ne 0) { throw 'Environment check failed. Keep the supplied cache, or rerun with -DownloadModels.' }
Write-Host 'Ready. Run Start_Steel_Product_AI.cmd.'
