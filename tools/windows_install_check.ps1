#requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$StartStack
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$File,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$File $($Arguments -join ' ') failed with exit code $LASTEXITCODE."
    }
}

foreach ($commandName in @("git", "python", "docker")) {
    if (-not (Get-Command $commandName -ErrorAction SilentlyContinue)) {
        throw "Required command '$commandName' was not found. Install it and reopen PowerShell."
    }
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example."
}

Invoke-Checked -File "python" -Arguments @("tools/generate_secrets.py")

$ignoreOutput = & git check-ignore ".env" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw ".env is not ignored by Git. Stop and fix .gitignore before continuing."
}

$envValues = @{}
foreach ($line in Get-Content ".env") {
    if ($line -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        $envValues[$Matches[1]] = $Matches[2]
    }
}

foreach ($keyName in @("POSTGRES_PASSWORD", "EVIDENCE_X_API_KEY", "EVIDENCE_X_EVIDENCE_KEY")) {
    if (-not $envValues.ContainsKey($keyName) -or [string]::IsNullOrWhiteSpace($envValues[$keyName])) {
        throw "Required environment variable '$keyName' is missing or empty in .env."
    }
}

if ($envValues["POSTGRES_PASSWORD"] -like "REPLACE_WITH_*" -or
    $envValues["EVIDENCE_X_API_KEY"] -like "REPLACE_WITH_*" -or
    $envValues["EVIDENCE_X_EVIDENCE_KEY"] -like "REPLACE_WITH_*") {
    throw "One or more required secrets still contain an example placeholder."
}

if ($envValues["EVIDENCE_X_API_KEY"].Length -lt 32) {
    throw "EVIDENCE_X_API_KEY must contain at least 32 characters."
}

try {
    $fernetBase64 = $envValues["EVIDENCE_X_EVIDENCE_KEY"].Replace("-", "+").Replace("_", "/")
    $fernetBytes = [Convert]::FromBase64String($fernetBase64)
}
catch {
    throw "EVIDENCE_X_EVIDENCE_KEY is not valid Base64."
}
if ($fernetBytes.Length -ne 32) {
    throw "EVIDENCE_X_EVIDENCE_KEY must decode to exactly 32 bytes."
}

Invoke-Checked -File "docker" -Arguments @("compose", "config", "--quiet")
$services = & docker compose config --services
if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose could not enumerate the services."
}
$requiredServices = @("postgres", "migrate", "api", "worker", "discovery-worker")
foreach ($serviceName in $requiredServices) {
    if ($services -notcontains $serviceName) {
        throw "Docker Compose configuration is missing service '$serviceName'."
    }
}

Write-Host "PASS: Git, Python, Docker CLI and Docker Compose commands are available."
Write-Host "PASS: .env was generated without printing secret values and is excluded from Git."
Write-Host "PASS: API key and Fernet key have valid formats."
Write-Host "PASS: Docker Compose configuration contains all five required services."

if (-not $StartStack) {
    Write-Host "Windows preflight passed. For the full local runtime test, run:"
    Write-Host "  .\tools\windows_install_check.ps1 -StartStack"
    return
}

$dockerOs = (& docker info --format '{{.OSType}}' 2>$null)
if ($LASTEXITCODE -ne 0) {
    throw "Docker Engine is not reachable. Start Docker Desktop and retry."
}
$dockerOs = ($dockerOs | Out-String).Trim().ToLowerInvariant()
if ($dockerOs -ne "linux") {
    throw "EVIDENCE-X uses Linux containers. Switch Docker Desktop to Linux containers, then retry."
}

$envValues.GetEnumerator() | ForEach-Object {
    [Environment]::SetEnvironmentVariable($_.Key, $_.Value, "Process")
}

Invoke-Checked -File "docker" -Arguments @("compose", "up", "--build", "-d")

& python tools/smoke_compose.py --timeout 600
$smokeExit = $LASTEXITCODE
if ($smokeExit -ne 0) {
    Write-Warning "Smoke test failed. Recent service logs follow; no volumes will be deleted."
    & docker compose logs --no-color --tail=300 api discovery-worker worker migrate postgres
    throw "Windows Docker Compose smoke test failed with exit code $smokeExit."
}

Write-Host "PASS: Windows-hosted Docker Compose stack passed the API, database, authentication and Discovery Worker smoke test."
Write-Host "The stack remains running. The PostgreSQL volume was not removed."
