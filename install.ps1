# Installs wdesk into Antigravity, Claude Desktop, Codex CLI, Cursor/VS Code, or prints MCP JSON.
# Usage:
#   .\install.cmd                   (recommended: bypasses Restricted PowerShell ExecutionPolicy)
#   .\install.cmd -Client codex     (prints ready-to-run Codex CLI mcp add + config.toml snippet)
#   .\install.cmd -Client claude    (writes/merges into Claude Desktop config)
#   .\install.cmd -Client cursor    (prints Cursor / VS Code MCP JSON snippet)
#   .\install.cmd -Client print     (prints standalone MCP JSON snippet)

param(
    [ValidateSet("antigravity", "claude", "codex", "cursor", "print")]
    [string]$Client = "antigravity",
    [ValidateSet("lean", "full")]
    [string]$Profile = "lean"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:USERPROFILE ".gemini\config\plugins\windows-desktop"

function Test-PythonCandidate {
    param([string]$ExePath, [string]$PrefixArg = "")
    if (-not $ExePath) { return $null }
    if ($ExePath -like "*\Microsoft\WindowsApps\*") { return $null }
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $probe = "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')"
        if ($PrefixArg) {
            $lines = & $ExePath $PrefixArg "-c" $probe 2>$null
        } else {
            $lines = & $ExePath "-c" $probe 2>$null
        }
        $code = $LASTEXITCODE
        $out = ($lines | Select-Object -First 1)
        if ($code -eq 0 -and $out) {
            $trimmed = ([string]$out).Trim()
            if ($trimmed -and (Test-Path -LiteralPath $trimmed)) { return $trimmed }
        }
    } catch {} finally {
        $ErrorActionPreference = $prev
    }
    return $null
}

function Resolve-RealPython {
    # 1. Try 'python' and 'python3' on PATH (skipping Microsoft Store App Execution Alias stubs)
    foreach ($cmdName in @("python", "python3")) {
        $pyCmd = Get-Command $cmdName -ErrorAction SilentlyContinue
        if ($pyCmd) {
            $res = Test-PythonCandidate -ExePath $pyCmd.Source
            if ($res) { return $res }
        }
    }
    # 2. Try the Windows Python Launcher ('py -3')
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        $res = Test-PythonCandidate -ExePath $pyLauncher.Source -PrefixArg "-3"
        if ($res) { return $res }
    }
    # 3. Probe standard Windows Python install directories (newest version first)
    $patterns = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python3*\python.exe"),
        "C:\Python3*\python.exe",
        "C:\Program Files\Python3*\python.exe"
    )
    foreach ($pat in $patterns) {
        $candidates = Get-Item -Path $pat -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
        foreach ($c in $candidates) {
            $res = Test-PythonCandidate -ExePath $c.FullName
            if ($res) { return $res }
        }
    }
    throw "Python 3.10+ not found (or only Microsoft Store stub / Python <3.10 detected). Install Python 3.10+ from https://python.org and re-run .\install.cmd."
}

$pyExe = Resolve-RealPython

if ($Client -eq "codex") {
    $serverPath = Join-Path $repoRoot "server\windows_desktop_mcp.py"
    Write-Host "=== Option 1: Add wdesk to Codex CLI in one command ==="
    Write-Host "codex mcp add wdesk --env PYTHONIOENCODING=utf-8 --env PYTHONUNBUFFERED=1 --env WINDOWS_DESKTOP_MCP_PROFILE=$Profile -- `"$pyExe`" -u `"$serverPath`""
    Write-Host ""
    Write-Host "=== Option 2: Paste into ~/.codex/config.toml ==="
    $escapedPy = $pyExe.Replace("\", "\\")
    $escapedSrv = $serverPath.Replace("\", "\\")
    Write-Host "[mcp_servers.wdesk]"
    Write-Host "command = `"$escapedPy`""
    Write-Host "args = [`"-u`", `"$escapedSrv`"]"
    Write-Host "[mcp_servers.wdesk.env]"
    Write-Host "PYTHONIOENCODING = `"utf-8`""
    Write-Host "PYTHONUNBUFFERED = `"1`""
    Write-Host "WINDOWS_DESKTOP_MCP_PROFILE = `"$Profile`""
    exit 0
}

if ($Client -eq "print" -or $Client -eq "cursor") {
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
$inVenvOut = (& $pyExe -c "import sys; print('1' if sys.prefix != sys.base_prefix else '0')" 2>$null | Select-Object -First 1)
$inVenv = ($inVenvOut -and $inVenvOut.Trim() -eq "1")
$ErrorActionPreference = $prevEap
if ($pilExit -ne 0) {
    Write-Host "Installing Pillow..."
    $reqPath = Join-Path $repoRoot "requirements.txt"
    $prevEap2 = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    if ($inVenv) {
        & $pyExe -m pip install -r $reqPath
    } else {
        & $pyExe -m pip install --user -r $reqPath
        if ($LASTEXITCODE -ne 0) {
            & $pyExe -m pip install -r $reqPath
        }
    }
    $pipExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap2
    if ($pipExit -ne 0) {
        throw "Failed to install Pillow via pip (exit code $pipExit). Check internet/proxy or run: `"$pyExe`" -m pip install Pillow"
    }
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
