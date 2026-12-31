# Universal zero-API installer for wdesk (Windows Desktop Control MCP + CLI + Skills).
# Auto-detects installed AI environments and installs MCP config + Skill + Subagent
# so every client works out-of-the-box just like Antigravity.
#
# Usage:
#   .\install.cmd                           (auto-detects all installed clients)
#   .\install.cmd -Client all               (installs into all supported clients)
#   .\install.cmd -Client antigravity       (Antigravity plugin)
#   .\install.cmd -Client claude-code       (Claude Code: ~/.claude.json + skill + subagent)
#   .\install.cmd -Client claude            (Claude Desktop: claude_desktop_config.json)
#   .\install.cmd -Client codex             (Codex: ~/.codex/config.toml + skill)
#   .\install.cmd -Client cursor            (Cursor: ~/.cursor/mcp.json + skill + agent)
#   .\install.cmd -Client opencode          (OpenCode: ~/.config/opencode/opencode.json + skill)
#   .\install.cmd -Client windsurf          (Windsurf: ~/.codeium/windsurf/mcp_config.json)
#   .\install.cmd -Client print             (prints standalone MCP JSON snippet without modifying files)

param(
    [ValidateSet("auto", "all", "antigravity", "claude-code", "claude", "claude-desktop", "codex", "cursor", "opencode", "windsurf", "print")]
    [string]$Client = "auto",
    [ValidateSet("lean", "full")]
    [string]$Profile = "lean",
    [switch]$NoPath
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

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

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

function ConvertTo-HashtableDeep {
    param($Obj)
    if ($null -eq $Obj) { return $null }
    if ($Obj -is [System.Management.Automation.PSCustomObject]) {
        $ht = [ordered]@{}
        foreach ($p in $Obj.PSObject.Properties) {
            $ht[$p.Name] = ConvertTo-HashtableDeep $p.Value
        }
        return $ht
    }
    if ($Obj -is [System.Collections.IDictionary]) {
        $ht = [ordered]@{}
        foreach ($k in $Obj.Keys) {
            $ht[$k] = ConvertTo-HashtableDeep $Obj[$k]
        }
        return $ht
    }
    if ($Obj -is [System.Collections.IEnumerable] -and -not ($Obj -is [string])) {
        $arr = @()
        foreach ($item in $Obj) {
            $arr += ,(ConvertTo-HashtableDeep $item)
        }
        return $arr
    }
    return $Obj
}

function Read-JsonConfig {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return [ordered]@{} }
    $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
    if (-not $raw -or -not $raw.Trim()) { return [ordered]@{} }
    $parsed = $raw | ConvertFrom-Json
    return (ConvertTo-HashtableDeep $parsed)
}

function Merge-StandardMcpJson {
    param(
        [string]$ConfigPath,
        [string]$PyExe,
        [string]$ServerPath,
        [string]$ProfileName,
        [string]$ServerKey = "windows-desktop-mcp"
    )
    $cfg = Read-JsonConfig -Path $ConfigPath
    if (-not $cfg.Contains("mcpServers") -or $null -eq $cfg["mcpServers"]) {
        $cfg["mcpServers"] = [ordered]@{}
    }
    $cfg["mcpServers"][$ServerKey] = [ordered]@{
        command = $PyExe
        args = @("-u", $ServerPath)
        env = [ordered]@{
            PYTHONIOENCODING = "utf-8"
            PYTHONUNBUFFERED = "1"
            WINDOWS_DESKTOP_MCP_PROFILE = $ProfileName
        }
    }
    Write-Utf8NoBom -Path $ConfigPath -Content ($cfg | ConvertTo-Json -Depth 10)
}

function Upsert-CodexToml {
    param(
        [string]$ConfigPath,
        [string]$PyExe,
        [string]$ServerPath,
        [string]$ProfileName
    )
    $lines = @()
    if (Test-Path -LiteralPath $ConfigPath) {
        $raw = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8
        if ($raw) {
            $lines = $raw -split "\r?\n"
        }
    }

    $kept = New-Object System.Collections.Generic.List[string]
    $skip = $false
    foreach ($line in $lines) {
        if ($line -match '^\s*\[([^\]]+)\]\s*$') {
            $sec = $Matches[1].Trim()
            if ($sec -eq "mcp_servers.wdesk" -or $sec -eq "mcp_servers.wdesk.env") {
                $skip = $true
                continue
            } else {
                $skip = $false
            }
        }
        if (-not $skip) {
            $kept.Add($line)
        }
    }

    # Trim trailing blank lines
    while ($kept.Count -gt 0 -and $kept[$kept.Count - 1].Trim() -eq "") {
        $kept.RemoveAt($kept.Count - 1)
    }

    $escapedPy = $PyExe.Replace("\", "\\")
    $escapedSrv = $ServerPath.Replace("\", "\\")
    if ($kept.Count -gt 0) {
        $kept.Add("")
    }
    $kept.Add("[mcp_servers.wdesk]")
    $kept.Add("command = `"$escapedPy`"")
    $kept.Add("args = [`"-u`", `"$escapedSrv`"]")
    $kept.Add("")
    $kept.Add("[mcp_servers.wdesk.env]")
    $kept.Add("PYTHONIOENCODING = `"utf-8`"")
    $kept.Add("PYTHONUNBUFFERED = `"1`"")
    $kept.Add("WINDOWS_DESKTOP_MCP_PROFILE = `"$ProfileName`"")
    $kept.Add("")

    Write-Utf8NoBom -Path $ConfigPath -Content ($kept -join "`r`n")
}

function Merge-OpenCodeJson {
    param(
        [string]$ConfigPath,
        [string]$PyExe,
        [string]$ServerPath,
        [string]$ProfileName
    )
    $cfg = Read-JsonConfig -Path $ConfigPath
    if (-not $cfg.Contains("mcp") -or $null -eq $cfg["mcp"]) {
        $cfg["mcp"] = [ordered]@{}
    }
    $cfg["mcp"]["wdesk"] = [ordered]@{
        type = "local"
        command = @($PyExe, "-u", $ServerPath)
        environment = [ordered]@{
            PYTHONIOENCODING = "utf-8"
            PYTHONUNBUFFERED = "1"
            WINDOWS_DESKTOP_MCP_PROFILE = $ProfileName
        }
        enabled = $true
    }
    Write-Utf8NoBom -Path $ConfigPath -Content ($cfg | ConvertTo-Json -Depth 10)
}

function Copy-RuntimeBundle {
    param([string]$TargetDir)
    New-Item -ItemType Directory -Path `
        "$TargetDir\server", `
        "$TargetDir\cli", `
        "$TargetDir\agents", `
        "$TargetDir\rules", `
        "$TargetDir\assets", `
        "$TargetDir\skills\windows-desktop\references" -Force | Out-Null

    Copy-Item (Join-Path $repoRoot "plugin.json") "$TargetDir\" -Force
    Copy-Item (Join-Path $repoRoot "README.md") "$TargetDir\" -Force
    Copy-Item (Join-Path $repoRoot "server\windows_desktop_mcp.py") "$TargetDir\server\" -Force
    Copy-Item (Join-Path $repoRoot "server\uia_worker.ps1") "$TargetDir\server\" -Force
    Copy-Item (Join-Path $repoRoot "server\ocr_worker.ps1") "$TargetDir\server\" -Force
    Copy-Item (Join-Path $repoRoot "server\overlay.py") "$TargetDir\server\" -Force
    Copy-Item (Join-Path $repoRoot "cli\wdesk.py") "$TargetDir\cli\" -Force
    Copy-Item (Join-Path $repoRoot "cli\router.py") "$TargetDir\cli\" -Force
    Copy-Item (Join-Path $repoRoot "cli\macros.py") "$TargetDir\cli\" -Force
    Copy-Item (Join-Path $repoRoot "cli\hud.py") "$TargetDir\cli\" -Force
    Copy-Item (Join-Path $repoRoot "cli\__init__.py") "$TargetDir\cli\" -Force
    Copy-Item (Join-Path $repoRoot "wdesk.cmd") "$TargetDir\" -Force
    Copy-Item (Join-Path $repoRoot "agents\desktop.md") "$TargetDir\agents\" -Force
    Copy-Item (Join-Path $repoRoot "rules\AGENTS.md") "$TargetDir\rules\" -Force
    Copy-Item (Join-Path $repoRoot "skills\windows-desktop\SKILL.md") "$TargetDir\skills\windows-desktop\" -Force
    Copy-Item (Join-Path $repoRoot "skills\windows-desktop\references\windows_internals.md") "$TargetDir\skills\windows-desktop\references\" -Force
    $logoSrc = Join-Path $repoRoot "assets\logo.svg"
    if (Test-Path $logoSrc) {
        Copy-Item $logoSrc "$TargetDir\assets\" -Force
    }
}

function Copy-SkillTo {
    param([string]$SkillRoot)
    $skillDir = Join-Path $SkillRoot "windows-desktop"
    $refDir = Join-Path $skillDir "references"
    New-Item -ItemType Directory -Path $refDir -Force | Out-Null
    Copy-Item (Join-Path $repoRoot "skills\windows-desktop\SKILL.md") "$skillDir\" -Force
    Copy-Item (Join-Path $repoRoot "skills\windows-desktop\references\windows_internals.md") "$refDir\" -Force
}

function Install-PortableSubagent {
    param([string]$AgentsDir)
    New-Item -ItemType Directory -Path $AgentsDir -Force | Out-Null
    $srcPath = Join-Path $repoRoot "agents\desktop.md"
    $raw = Get-Content -LiteralPath $srcPath -Raw -Encoding UTF8
    # Strip Antigravity-only frontmatter fields so Claude Code / Cursor load it cleanly
    $clean = [regex]::Replace($raw, '(?m)^(tools:\r?\n(?:\s+-\s+.*\r?\n)+|subagent:\s*.*\r?\n|inheritMcp:\s*.*\r?\n)', '')
    Write-Utf8NoBom -Path (Join-Path $AgentsDir "desktop.md") -Content $clean
}

function Ensure-Pillow {
    param([string]$PyExe)
    Write-Host "Checking Pillow..."
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $PyExe -c "import PIL" 2>$null | Out-Null
    $pilExit = $LASTEXITCODE
    $inVenvOut = (& $PyExe -c "import sys; print('1' if sys.prefix != sys.base_prefix else '0')" 2>$null | Select-Object -First 1)
    $inVenv = ($inVenvOut -and $inVenvOut.Trim() -eq "1")
    $ErrorActionPreference = $prevEap
    if ($pilExit -ne 0) {
        Write-Host "Installing Pillow..."
        $reqPath = Join-Path $repoRoot "requirements.txt"
        $prevEap2 = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        if ($inVenv) {
            & $PyExe -m pip install -r $reqPath
        } else {
            & $PyExe -m pip install --user -r $reqPath
            if ($LASTEXITCODE -ne 0) {
                & $PyExe -m pip install -r $reqPath
            }
        }
        $pipExit = $LASTEXITCODE
        $ErrorActionPreference = $prevEap2
        if ($pipExit -ne 0) {
            throw "Failed to install Pillow via pip (exit code $pipExit). Check internet/proxy or run: `"$PyExe`" -m pip install Pillow"
        }
    }
}

function Add-ToUserPath {
    param([string]$Dir)
    try {
        $current = [Environment]::GetEnvironmentVariable("Path", "User")
        $parts = @()
        if ($current) { $parts = $current -split ";" | Where-Object { $_ -and $_.Trim() } }
        $normTarget = $Dir.TrimEnd("\").ToLowerInvariant()
        $already = $false
        foreach ($p in $parts) {
            if ($p.TrimEnd("\").ToLowerInvariant() -eq $normTarget) { $already = $true; break }
        }
        if (-not $already) {
            $newPath = ($parts + $Dir) -join ";"
            [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
            Write-Host "Added $Dir to User PATH (restart terminal to run 'wdesk' globally)."
        }
    } catch {
        Write-Host "Note: Could not update User PATH automatically ($($_.Exception.Message))."
    }
}

$pyExe = Resolve-RealPython

# Standalone print mode (no file modifications, fast JSON snippet)
if ($Client -eq "print") {
    $serverPath = Join-Path $repoRoot "server\windows_desktop_mcp.py"
    $snippet = [ordered]@{
        mcpServers = [ordered]@{
            "windows-desktop-mcp" = [ordered]@{
                command = $pyExe
                args = @("-u", $serverPath)
                env = [ordered]@{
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
Ensure-Pillow -PyExe $pyExe

# Always install a stable local runtime in %LOCALAPPDATA%\wdesk so moving/deleting the repo never breaks any client
$runtimeDir = Join-Path $env:LOCALAPPDATA "wdesk"
$runtimeServer = Join-Path $runtimeDir "server\windows_desktop_mcp.py"
Write-Host "Installing wdesk runtime to $runtimeDir ..."
Copy-RuntimeBundle -TargetDir $runtimeDir
if (-not $NoPath) {
    Add-ToUserPath -Dir $runtimeDir
}

# Determine target clients
$targets = New-Object System.Collections.Generic.List[string]
if ($Client -eq "all") {
    foreach ($c in @("antigravity", "claude-code", "claude-desktop", "codex", "cursor", "opencode", "windsurf")) {
        $targets.Add($c)
    }
} elseif ($Client -eq "auto") {
    if (Test-Path (Join-Path $env:USERPROFILE ".gemini")) { $targets.Add("antigravity") }
    if ((Test-Path (Join-Path $env:USERPROFILE ".claude")) -or (Test-Path (Join-Path $env:USERPROFILE ".claude.json")) -or (Get-Command claude -ErrorAction SilentlyContinue)) { $targets.Add("claude-code") }
    if (Test-Path (Join-Path $env:APPDATA "Claude")) { $targets.Add("claude-desktop") }
    if ((Test-Path (Join-Path $env:USERPROFILE ".codex")) -or (Get-Command codex -ErrorAction SilentlyContinue)) { $targets.Add("codex") }
    if ((Test-Path (Join-Path $env:USERPROFILE ".cursor")) -or (Get-Command cursor -ErrorAction SilentlyContinue)) { $targets.Add("cursor") }
    if ((Test-Path (Join-Path $env:USERPROFILE ".config\opencode")) -or (Get-Command opencode -ErrorAction SilentlyContinue)) { $targets.Add("opencode") }
    if (Test-Path (Join-Path $env:USERPROFILE ".codeium\windsurf")) { $targets.Add("windsurf") }
} elseif ($Client -eq "claude") {
    $targets.Add("claude-desktop")
} else {
    $targets.Add($Client)
}

# Only write ~/.agents/skills/windows-desktop when Antigravity plugin is NOT installed
# (Antigravity loads both ~/.gemini/config/plugins/* and ~/.agents/skills/*, which causes duplicate /windows-desktop).
$universalSkillsDir = Join-Path $env:USERPROFILE ".agents\skills"
$universalSkillCopy = Join-Path $universalSkillsDir "windows-desktop"
$hasAntigravity = ($targets.Contains("antigravity")) -or (Test-Path (Join-Path $env:USERPROFILE ".gemini\config\plugins\windows-desktop"))
if ($hasAntigravity) {
    if (Test-Path -LiteralPath $universalSkillCopy) {
        Remove-Item -LiteralPath $universalSkillCopy -Recurse -Force -ErrorAction SilentlyContinue
    }
} else {
    Copy-SkillTo -SkillRoot $universalSkillsDir
}

$installed = New-Object System.Collections.Generic.List[string]

foreach ($t in $targets) {
    switch ($t) {
        "antigravity" {
            $agDest = Join-Path $env:USERPROFILE ".gemini\config\plugins\windows-desktop"
            Copy-RuntimeBundle -TargetDir $agDest
            $agServer = Join-Path $agDest "server\windows_desktop_mcp.py"
            Merge-StandardMcpJson -ConfigPath (Join-Path $agDest "mcp_config.json") -PyExe $pyExe -ServerPath $agServer -ProfileName $Profile
            $installed.Add("Antigravity ($agDest)")
        }
        "claude-code" {
            $ccCfg = Join-Path $env:USERPROFILE ".claude.json"
            Merge-StandardMcpJson -ConfigPath $ccCfg -PyExe $pyExe -ServerPath $runtimeServer -ProfileName $Profile
            Copy-SkillTo -SkillRoot (Join-Path $env:USERPROFILE ".claude\skills")
            Install-PortableSubagent -AgentsDir (Join-Path $env:USERPROFILE ".claude\agents")
            $installed.Add("Claude Code ($ccCfg + ~/.claude/skills + ~/.claude/agents/desktop.md)")
        }
        "claude-desktop" {
            $cdCfg = Join-Path $env:APPDATA "Claude\claude_desktop_config.json"
            Merge-StandardMcpJson -ConfigPath $cdCfg -PyExe $pyExe -ServerPath $runtimeServer -ProfileName $Profile
            $installed.Add("Claude Desktop ($cdCfg)")
        }
        "codex" {
            $codexCfg = Join-Path $env:USERPROFILE ".codex\config.toml"
            Upsert-CodexToml -ConfigPath $codexCfg -PyExe $pyExe -ServerPath $runtimeServer -ProfileName $Profile
            Copy-SkillTo -SkillRoot (Join-Path $env:USERPROFILE ".codex\skills")
            $installed.Add("Codex ($codexCfg + ~/.codex/skills)")
        }
        "cursor" {
            $cursorCfg = Join-Path $env:USERPROFILE ".cursor\mcp.json"
            Merge-StandardMcpJson -ConfigPath $cursorCfg -PyExe $pyExe -ServerPath $runtimeServer -ProfileName $Profile
            Copy-SkillTo -SkillRoot (Join-Path $env:USERPROFILE ".cursor\skills")
            Install-PortableSubagent -AgentsDir (Join-Path $env:USERPROFILE ".cursor\agents")
            $installed.Add("Cursor ($cursorCfg + ~/.cursor/skills + ~/.cursor/agents/desktop.md)")
        }
        "opencode" {
            $ocCfg = Join-Path $env:USERPROFILE ".config\opencode\opencode.json"
            Merge-OpenCodeJson -ConfigPath $ocCfg -PyExe $pyExe -ServerPath $runtimeServer -ProfileName $Profile
            Copy-SkillTo -SkillRoot (Join-Path $env:USERPROFILE ".config\opencode\skills")
            $installed.Add("OpenCode ($ocCfg + ~/.config/opencode/skills)")
        }
        "windsurf" {
            $wsCfg = Join-Path $env:USERPROFILE ".codeium\windsurf\mcp_config.json"
            Merge-StandardMcpJson -ConfigPath $wsCfg -PyExe $pyExe -ServerPath $runtimeServer -ProfileName $Profile
            $installed.Add("Windsurf ($wsCfg)")
        }
    }
}

Write-Host ""
Write-Host "=== wdesk installation complete (profile: $Profile, zero API keys required) ==="
Write-Host "Runtime:         $runtimeDir"
if (-not $hasAntigravity) {
    Write-Host "Universal Skill: $universalSkillCopy"
}
if ($installed.Count -gt 0) {
    Write-Host "Configured clients:"
    foreach ($item in $installed) {
        Write-Host "  [OK] $item"
    }
    Write-Host ""
    Write-Host "Restart your AI client(s) (or toggle 'windows-desktop' in Antigravity Customizations) to activate."
} else {
    Write-Host "No supported AI clients auto-detected. Run with an explicit target, e.g.:"
    Write-Host "  .\install.cmd -Client codex"
    Write-Host "  .\install.cmd -Client claude-code"
    Write-Host "  .\install.cmd -Client claude"
    Write-Host "  .\install.cmd -Client cursor"
    Write-Host "  .\install.cmd -Client opencode"
    Write-Host "  .\install.cmd -Client windsurf"
    Write-Host "  .\install.cmd -Client print"
}
