# Installs the windows-desktop plugin into Antigravity's global plugin directory.
# Usage: .\install.ps1

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:USERPROFILE ".gemini\config\plugins\windows-desktop"

Write-Host "Checking Python and Pillow..."
python --version | Out-Null
$hasPil = python -c "import PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing Pillow..."
    python -m pip install --user -r (Join-Path $repoRoot "requirements.txt")
}

Write-Host "Installing plugin to $dest ..."
New-Item -ItemType Directory -Path "$dest\server", "$dest\agents", "$dest\rules", "$dest\skills\windows-desktop\references" -Force | Out-Null

Copy-Item (Join-Path $repoRoot "plugin.json") "$dest\" -Force
Copy-Item (Join-Path $repoRoot "README.md") "$dest\" -Force
Copy-Item (Join-Path $repoRoot "server\windows_desktop_mcp.py") "$dest\server\" -Force
Copy-Item (Join-Path $repoRoot "server\uia_worker.ps1") "$dest\server\" -Force
Copy-Item (Join-Path $repoRoot "server\overlay.py") "$dest\server\" -Force
Copy-Item (Join-Path $repoRoot "agents\desktop.md") "$dest\agents\" -Force
Copy-Item (Join-Path $repoRoot "rules\AGENTS.md") "$dest\rules\" -Force
Copy-Item (Join-Path $repoRoot "skills\windows-desktop\SKILL.md") "$dest\skills\windows-desktop\" -Force
Copy-Item (Join-Path $repoRoot "skills\windows-desktop\references\windows_internals.md") "$dest\skills\windows-desktop\references\" -Force

$serverPath = Join-Path $dest "server\windows_desktop_mcp.py"
$mcpConfig = @{
    mcpServers = @{
        "windows-desktop-mcp" = @{
            command = "python"
            args = @("-u", $serverPath)
            env = @{
                PYTHONIOENCODING = "utf-8"
                PYTHONUNBUFFERED = "1"
            }
        }
    }
}
$mcpConfig | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $dest "mcp_config.json") -Encoding UTF8

Write-Host "Done. Toggle 'windows-desktop' in Antigravity Customizations (or restart) to load the MCP server."
