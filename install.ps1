# Installs the windows-desktop plugin into Antigravity's global plugin directory,
# or prints / writes standalone MCP config for Claude Desktop or Cursor.
# Usage:
#   .\install.ps1                   (default: installs Antigravity plugin)
#   .\install.ps1 -Client print     (prints standalone MCP JSON snippet)
#   .\install.ps1 -Client claude    (writes/merges into Claude Desktop config)

param(
    [ValidateSet("antigravity", "claude", "print")]
    [string]$Client = "antigravity",
    [ValidateSet("lean", "full")]
    [string]$Profile = "lean"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:USERPROFILE ".gemini\config\plugins\windows-desktop"

function Resolve-RealPython {
    # 1. Try 'python' on PATH, skipping the Microsoft Store App Execution Alias stub
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pyCmd -and ($pyCmd.Source -notlike "*\Microsoft\WindowsApps\*")) {
        try {
            $exe = (& $pyCmd.Source -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1).Trim()
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe)) { return $exe }
        } catch {}
    }
    # 2. Try the Windows Python Launcher ('py -3')
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $exe = (& $pyLauncher.Source -3 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1).Trim()
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe)) { return $exe }
        } catch {}
    }
    # 3. Probe standard Windows Python install directories (newest version first)
    $patterns = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python3*\python.exe"),
        "C:\Python3*\python.exe",
        "C:\Program Files\Python3*\python.exe"
    )
    foreach ($pat in $patterns) {
        $found = Get-Item -Path $pat -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    throw "Python 3.10+ not found (or only Microsoft Store stub detected). Install Python from https://python.org and re-run .\install.ps1."
}

$pyExe = Resolve-RealPython

if ($Client -eq "print") {
    $serverPath = Join-Path $repoRoot "server\windows_desktop_mcp.py"
    $snippet = @{
        mcpServers = @{
            "windows-desktop-mcp" = @{
                command = $pyExe
                args = @("-u", $serverPath)
                env = @{
                    PYTHONIOENCODING = "utf-8"
                    PYTHONUNBUFFERED = "1"
                    WINDOWS_DESKTOP_MCP_PROFILE = $Profile
                }
            }
        }
    }
    $snippet | ConvertTo-Json -Depth 5
    exit 0
}

Write-Host "Using Python: $pyExe"
Write-Host "Checking Pillow..."
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $pyExe -c "import PIL" 2>$null | Out-Null
$pilExit = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($pilExit -ne 0) {
    Write-Host "Installing Pillow..."
    & $pyExe -m pip install --user -r (Join-Path $repoRoot "requirements.txt")
}

if ($Client -eq "claude") {
    $claudeDir = Join-Path $env:APPDATA "Claude"
    $claudeCfg = Join-Path $claudeDir "claude_desktop_config.json"
    New-Item -ItemType Directory -Path $claudeDir -Force | Out-Null
    $serverPath = Join-Path $repoRoot "server\windows_desktop_mcp.py"
    $cfgObj = @{}
    if (Test-Path $claudeCfg) {
        $raw = Get-Content -Path $claudeCfg -Raw -Encoding UTF8
        if ($raw.Trim()) {
            $parsed = $raw | ConvertFrom-Json
            foreach ($p in $parsed.PSObject.Properties) { $cfgObj[$p.Name] = $p.Value }
        }
    }
    $servers = @{}
    if ($cfgObj.ContainsKey("mcpServers") -and $null -ne $cfgObj["mcpServers"]) {
        foreach ($p in $cfgObj["mcpServers"].PSObject.Properties) { $servers[$p.Name] = $p.Value }
    }
    $servers["windows-desktop-mcp"] = @{
        command = $pyExe
        args = @("-u", $serverPath)
        env = @{
            PYTHONIOENCODING = "utf-8"
            PYTHONUNBUFFERED = "1"
            WINDOWS_DESKTOP_MCP_PROFILE = $Profile
        }
    }
    $cfgObj["mcpServers"] = $servers
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($claudeCfg, ($cfgObj | ConvertTo-Json -Depth 6), $utf8NoBom)
    Write-Host "Registered windows-desktop-mcp in $claudeCfg. Restart Claude Desktop to load it."
    exit 0
}

Write-Host "Installing plugin to $dest ..."
New-Item -ItemType Directory -Path "$dest\server", "$dest\cli", "$dest\agents", "$dest\rules", "$dest\skills\windows-desktop\references" -Force | Out-Null

Copy-Item (Join-Path $repoRoot "plugin.json") "$dest\" -Force
Copy-Item (Join-Path $repoRoot "README.md") "$dest\" -Force
Copy-Item (Join-Path $repoRoot "server\windows_desktop_mcp.py") "$dest\server\" -Force
Copy-Item (Join-Path $repoRoot "server\uia_worker.ps1") "$dest\server\" -Force
Copy-Item (Join-Path $repoRoot "server\ocr_worker.ps1") "$dest\server\" -Force
Copy-Item (Join-Path $repoRoot "server\overlay.py") "$dest\server\" -Force
Copy-Item (Join-Path $repoRoot "cli\wdesk.py") "$dest\cli\" -Force
Copy-Item (Join-Path $repoRoot "cli\router.py") "$dest\cli\" -Force
Copy-Item (Join-Path $repoRoot "cli\macros.py") "$dest\cli\" -Force
Copy-Item (Join-Path $repoRoot "cli\hud.py") "$dest\cli\" -Force
Copy-Item (Join-Path $repoRoot "cli\__init__.py") "$dest\cli\" -Force
Copy-Item (Join-Path $repoRoot "wdesk.cmd") "$dest\" -Force
Copy-Item (Join-Path $repoRoot "agents\desktop.md") "$dest\agents\" -Force
Copy-Item (Join-Path $repoRoot "rules\AGENTS.md") "$dest\rules\" -Force
Copy-Item (Join-Path $repoRoot "skills\windows-desktop\SKILL.md") "$dest\skills\windows-desktop\" -Force
Copy-Item (Join-Path $repoRoot "skills\windows-desktop\references\windows_internals.md") "$dest\skills\windows-desktop\references\" -Force

$serverPath = Join-Path $dest "server\windows_desktop_mcp.py"
$mcpConfig = @{
    mcpServers = @{
        "windows-desktop-mcp" = @{
            command = $pyExe
            args = @("-u", $serverPath)
            env = @{
                PYTHONIOENCODING = "utf-8"
                PYTHONUNBUFFERED = "1"
                WINDOWS_DESKTOP_MCP_PROFILE = $Profile
            }
        }
    }
}
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $dest "mcp_config.json"), ($mcpConfig | ConvertTo-Json -Depth 5), $utf8NoBom)

Write-Host "Done. Toggle 'windows-desktop' in Antigravity Customizations (or restart) to load the MCP server."
