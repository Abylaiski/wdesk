# Persistent Windows UI Automation Worker (v4.1 — Pinpoint Accuracy Edition)
# Fixes missed clicks by:
#   1. Setting Per-Monitor DPI Awareness V2 before UIA queries (100% physical pixels)
#   2. Prioritizing Web/App Document content subtrees FIRST so browser tabs/bookmarks
#      never starve page buttons, links, and inputs out of the [1..N] ref budget
#   3. Bulk 1-call CacheRequest (TreeScope.Subtree) + strict window-rect clamping

$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class Win32UiaWorkerV41 {
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")]
    public static extern bool SetProcessDpiAwarenessContext(IntPtr value);
}
"@

try { [Win32UiaWorkerV41]::SetProcessDpiAwarenessContext([IntPtr](-4)) | Out-Null } catch {}

$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$notSupported = [System.Windows.Automation.AutomationElement]::NotSupported
$docCondition = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Document
)
$interactiveTypes = @(
    "Button", "Edit", "ComboBox", "CheckBox", "RadioButton",
    "TabItem", "MenuItem", "Hyperlink", "ListItem", "TreeItem", "Slider", "SplitButton"
)

$subtreeCache = New-Object System.Windows.Automation.CacheRequest
$subtreeCache.TreeScope = [System.Windows.Automation.TreeScope]::Subtree
$subtreeCache.AutomationElementMode = [System.Windows.Automation.AutomationElementMode]::None
$subtreeCache.TreeFilter = [System.Windows.Automation.Automation]::ControlViewCondition
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::NameProperty)
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::ControlTypeProperty)
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::BoundingRectangleProperty)
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::IsOffscreenProperty)
$subtreeCache.Add([System.Windows.Automation.ValuePattern]::ValueProperty)

function Collect-CachedSubtree {
    param(
        [System.Windows.Automation.AutomationElement]$StartEl,
        [System.Windows.Rect]$ClipRect,
        [string]$FilterLower,
        [int]$MaxNodes,
        [int]$MaxDepth,
        [bool]$InteractiveOnly,
        [System.Collections.Generic.List[object]]$Results,
        [System.Collections.Generic.HashSet[string]]$SeenKeys
    )
    $queue = New-Object System.Collections.Generic.Queue[object]
    $queue.Enqueue(@{ el = $StartEl; depth = 0 })

    $visited = 0
    $maxVisit = 3000

    while ($queue.Count -gt 0 -and $Results.Count -lt $MaxNodes -and $visited -lt $maxVisit) {
        $item = $queue.Dequeue()
        $el = $item.el
        $depth = $item.depth
        $visited++

        try {
            $c = $el.Cached
            $name = if ($c.Name) { $c.Name.Trim() } else { "" }
            $ctype = if ($c.ControlType) { $c.ControlType.ProgrammaticName -replace '^ControlType\.', '' } else { "" }
            $rect = $c.BoundingRectangle
            $offscreen = $c.IsOffscreen

            $hasBounds = (-not $offscreen) -and (-not [double]::IsInfinity($rect.Width)) -and ($rect.Width -gt 4) -and ($rect.Height -gt 4)
            $isInteractive = $ctype -in $interactiveTypes

            if ($hasBounds) {
                # Clamp to visible window bounds so scrolled-out elements are never clicked
                $l = [Math]::Max($rect.Left, $ClipRect.Left)
                $t = [Math]::Max($rect.Top, $ClipRect.Top)
                $r = [Math]::Min($rect.Right, $ClipRect.Right)
                $b = [Math]::Min($rect.Bottom, $ClipRect.Bottom)

                if (($r - $l) -gt 4 -and ($b - $t) -gt 4) {
                    $val = ""
                    try {
                        $rawVal = $el.GetCachedPropertyValue([System.Windows.Automation.ValuePattern]::ValueProperty, $true)
                        if ($null -ne $rawVal -and $rawVal -ne $notSupported) {
                            $val = [string]$rawVal
                            if ($val.Length -gt 100) { $val = $val.Substring(0, 100) + "..." }
                        }
                    } catch {}

                    $include = if ($InteractiveOnly) {
                        $isInteractive -and (($name.Length -gt 0) -or ($ctype -in @("Edit", "Button", "ComboBox")))
                    } else {
                        ($name.Length -gt 0) -or ($val.Length -gt 0) -or $isInteractive
                    }

                    if ($include) {
                        $matches = $true
                        if ($FilterLower.Length -gt 0) {
                            $hay = ($name + " " + $val + " " + $ctype).ToLowerInvariant()
                            $matches = $hay.Contains($FilterLower)
                        }
                        if ($matches) {
                            $cx = [int][Math]::Round(($l + $r) / 2.0)
                            $cy = [int][Math]::Round(($t + $b) / 2.0)
                            $dedupKey = "$ctype|$name|$cx|$cy"
                            if ($SeenKeys.Add($dedupKey)) {
                                $Results.Add([PSCustomObject]@{
                                    type = $ctype
                                    name = if ($name.Length -gt 120) { $name.Substring(0, 120) + "..." } else { $name }
                                    value = $val
                                    rect = @([int][Math]::Round($l), [int][Math]::Round($t), [int][Math]::Round($r), [int][Math]::Round($b))
                                    center = @($cx, $cy)
                                })
                            }
                        }
                    }
                }
            }

            if ($depth -lt $MaxDepth) {
                $children = $el.CachedChildren
                if ($null -ne $children) {
                    for ($i = 0; $i -lt $children.Count -and $visited -lt $maxVisit; $i++) {
                        $queue.Enqueue(@{ el = $children[$i]; depth = $depth + 1 })
                    }
                }
            }
        } catch {}
    }
}

function Get-UiaNodes {
    param(
        [long]$Hwnd = 0,
        [string]$Filter = "",
        [int]$MaxNodes = 100,
        [int]$MaxDepth = 12,
        [bool]$InteractiveOnly = $false
    )

    if ($Hwnd -eq 0) {
        $targetPtr = [Win32UiaWorkerV41]::GetForegroundWindow()
    } else {
        $targetPtr = [IntPtr]$Hwnd
    }
    if ($targetPtr -eq [IntPtr]::Zero) {
        return @{ window = ""; mode = "none"; count = 0; nodes = @() }
    }

    $filterLower = if ($Filter) { $Filter.ToLowerInvariant() } else { "" }
    $results = New-Object System.Collections.Generic.List[object]
    $seenKeys = New-Object System.Collections.Generic.HashSet[string]

    try {
        $liveRoot = [System.Windows.Automation.AutomationElement]::FromHandle($targetPtr)
        $winName = try { $liveRoot.Current.Name } catch { "" }
        $clipRect = try { $liveRoot.Current.BoundingRectangle } catch { New-Object System.Windows.Rect(0, 0, 10000, 10000) }
        if ([double]::IsInfinity($clipRect.Width) -or $clipRect.Width -le 0) {
            $clipRect = New-Object System.Windows.Rect(0, 0, 10000, 10000)
        }

        # PRIORITY 1: If this is a browser / Electron / WebView2 window, prefetch its Document content FIRST!
        # That guarantees webpage buttons/links/inputs get refs [1..N] instead of being crowded out by 40 tabs/bookmarks.
        $docEl = $null
        try {
            $subtreeCache.Push()
            try {
                $docEl = $liveRoot.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $docCondition)
            } finally {
                $subtreeCache.Pop()
            }
        } catch {}

        if ($null -ne $docEl) {
            $docBudget = [Math]::Max(20, [int]($MaxNodes * 0.8))
            Collect-CachedSubtree -StartEl $docEl -ClipRect $clipRect -FilterLower $filterLower -MaxNodes $docBudget -MaxDepth $MaxDepth -InteractiveOnly $InteractiveOnly -Results $results -SeenKeys $seenKeys
        }

        # PRIORITY 2: Also include top-level window controls (address bar, tabs, toolbar) with remaining budget
        if ($results.Count -lt $MaxNodes) {
            $cachedRoot = $null
            $subtreeCache.Push()
            try {
                $cachedRoot = [System.Windows.Automation.AutomationElement]::FromHandle($targetPtr)
            } finally {
                $subtreeCache.Pop()
            }
            if ($null -ne $cachedRoot) {
                Collect-CachedSubtree -StartEl $cachedRoot -ClipRect $clipRect -FilterLower $filterLower -MaxNodes $MaxNodes -MaxDepth ([Math]::Min(8, $MaxDepth)) -InteractiveOnly $InteractiveOnly -Results $results -SeenKeys $seenKeys
            }
        }

        return @{
            window = $winName
            mode = if ($null -ne $docEl) { "cache_document_first" } else { "cache_request" }
            count = $results.Count
            nodes = $results
        }
    } catch {
        return @{ window = ""; mode = "error"; error = $_.Exception.Message; count = 0; nodes = @() }
    }
}

function Get-WindowText {
    param([long]$Hwnd = 0, [int]$MaxItems = 250)
    $data = Get-UiaNodes -Hwnd $Hwnd -Filter "" -MaxNodes $MaxItems -MaxDepth 14 -InteractiveOnly $false
    $lines = New-Object System.Collections.Generic.List[string]
    $seen = New-Object System.Collections.Generic.HashSet[string]
    foreach ($n in $data.nodes) {
        $t = if ($n.value) { "$($n.name): $($n.value)" } else { "$($n.name)" }
        $t = $t.Trim()
        if ($t.Length -gt 0 -and $seen.Add($t)) {
            $lines.Add($t)
        }
    }
    return @{
        window = $data.window
        mode = $data.mode
        line_count = $lines.Count
        text = ($lines -join "`n")
    }
}

Write-Output '{"ready":true,"version":"4.1"}'

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $line = $line.Trim()
    if ($line.Length -eq 0) { continue }
    try {
        $req = $line | ConvertFrom-Json
        $op = if ($req.op) { $req.op } else { "tree" }
        $hwnd = if ($null -ne $req.hwnd) { [long]$req.hwnd } else { 0 }
        if ($op -eq "quit") { break }
        elseif ($op -eq "text") {
            $maxItems = if ($null -ne $req.max_items) { [int]$req.max_items } else { 250 }
            $res = Get-WindowText -Hwnd $hwnd -MaxItems $maxItems
            Write-Output ($res | ConvertTo-Json -Depth 4 -Compress)
        } else {
            $filter = if ($req.filter) { [string]$req.filter } else { "" }
            $maxNodes = if ($null -ne $req.max_nodes) { [int]$req.max_nodes } else { 100 }
            $maxDepth = if ($null -ne $req.max_depth) { [int]$req.max_depth } else { 12 }
            $interOnly = if ($null -ne $req.interactive_only) { [bool]$req.interactive_only } else { $false }
            $res = Get-UiaNodes -Hwnd $hwnd -Filter $filter -MaxNodes $maxNodes -MaxDepth $maxDepth -InteractiveOnly $interOnly
            Write-Output ($res | ConvertTo-Json -Depth 4 -Compress)
        }
    } catch {
        $errObj = @{ error = $_.Exception.Message; nodes = @() }
        Write-Output ($errObj | ConvertTo-Json -Compress)
    }
}
