# EVIDENCE-X local Windows development launcher. Run in PowerShell:
# powershell -ExecutionPolicy Bypass -File .\start_windows.ps1
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    Write-Error 'Python launcher (py) not found. Install Python 3.11 or newer.'
}
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    py -3 -m venv .venv
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
$env:EVIDENCE_X_API_KEY = & $python -c 'import secrets;print(secrets.token_urlsafe(40))'
Write-Host 'EVIDENCE-X local UI: http://127.0.0.1:8018'
Write-Host 'Swagger API documentation: http://127.0.0.1:8018/docs'
Write-Host ('Temporary X-Evidence-Key for this process: ' + $env:EVIDENCE_X_API_KEY)
Write-Host 'This local development API key is NOT persisted. Do not expose port 8018 to the internet.'
& $python -m uvicorn app.api:app --host 127.0.0.1 --port 8018
