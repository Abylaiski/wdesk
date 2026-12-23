# One-line zero-clone Windows installer for wdesk:
#   irm https://raw.githubusercontent.com/Abylaiski/wdesk/main/bootstrap.ps1 | iex
#
# Optional overrides via environment variables:
#   $env:WDESK_CLIENT  = "auto"   # auto | all | antigravity | claude-code | claude | codex | cursor | opencode | windsurf
#   $env:WDESK_PROFILE = "lean"   # lean | full
#   $env:WDESK_REF     = "main"   # branch or tag

$ErrorActionPreference = "Stop"

if ($PSVersionTable.PSEdition -eq "Desktop") {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
}

$ref = if ($env:WDESK_REF) { $env:WDESK_REF } else { "main" }
$client = if ($env:WDESK_CLIENT) { $env:WDESK_CLIENT } else { "auto" }
$profileName = if ($env:WDESK_PROFILE) { $env:WDESK_PROFILE } else { "lean" }

$zipUrl = "https://github.com/Abylaiski/wdesk/archive/refs/heads/$ref.zip"
if ($ref -match '^v\d+\.') {
    $zipUrl = "https://github.com/Abylaiski/wdesk/archive/refs/tags/$ref.zip"
}

$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("wdesk-bootstrap-" + [System.Guid]::NewGuid().ToString("N"))
$zipPath = Join-Path $tmpRoot "wdesk.zip"
$extractDir = Join-Path $tmpRoot "src"

try {
    New-Item -ItemType Directory -Path $extractDir -Force | Out-Null
    Write-Host "Downloading wdesk ($ref) from GitHub..."
    Invoke-WebRequest -Uri $zipUrl -OutFile $zipPath -UseBasicParsing

    Write-Host "Extracting..."
    Expand-Archive -Path $zipPath -DestinationPath $extractDir -Force

    $repoDir = Get-ChildItem -Path $extractDir -Directory | Select-Object -First 1
    if (-not $repoDir) {
        throw "Failed to extract wdesk archive."
    }

    $installScript = Join-Path $repoDir.FullName "install.ps1"
    if (-not (Test-Path -LiteralPath $installScript)) {
        throw "install.ps1 not found in extracted archive."
    }

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $installScript -Client $client -Profile $profileName
    if ($LASTEXITCODE -ne 0) {
        throw "wdesk installer exited with code $LASTEXITCODE."
    }
} finally {
    if (Test-Path -LiteralPath $tmpRoot) {
        Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
