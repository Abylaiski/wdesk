# Persistent Windows UI Automation + Native WinRT OCR Worker (v5.0)
# - Per-Monitor DPI Awareness V2 (100% physical pixels)
# - Bulk 1-call CacheRequest (TreeScope.Subtree) with Document-first prioritization
# - Tracks content_count separately from titlebar chrome so blind UIA windows auto-fallback
# - Captures named clickable Text/Group/Custom/Image controls inside Document/content
# - Native Windows 10/11 WinRT OCR (Windows.Media.Ocr) with word & line bounding boxes

$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Runtime.WindowsRuntime

Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class Win32UiaWorkerV5 {
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")]
    public static extern bool SetProcessDpiAwarenessContext(IntPtr value);
}
"@

try { [Win32UiaWorkerV5]::SetProcessDpiAwarenessContext([IntPtr](-4)) | Out-Null } catch {}

# Load WinRT OCR types once at startup (zero per-call overhead)
$script:OcrReady = $false
$script:OcrEngines = @{}
try {
    [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
    [Windows.Storage.FileAccessMode, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
    [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
    [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
    [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
    [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
    [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null

    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]

    function Await-WinRT {
        param($WinRtTask, [Type]$ResultType)
        $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
        $netTask.Wait(-1) | Out-Null
        return $netTask.Result
    }

    $script:DefaultOcrEngine = $null
    try {
        $script:DefaultOcrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    } catch {}
    foreach ($lang in [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages) {
        $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
        if ($null -ne $eng) {
            $script:OcrEngines[$lang.LanguageTag.ToLowerInvariant()] = $eng
        }
    }
    if ($null -eq $script:DefaultOcrEngine -and $script:OcrEngines.Count -gt 0) {
        if ($script:OcrEngines.ContainsKey("en-us")) {
            $script:DefaultOcrEngine = $script:OcrEngines["en-us"]
        } else {
            $script:DefaultOcrEngine = ($script:OcrEngines.Values | Select-Object -First 1)
        }
    }
    $script:OcrReady = ($null -ne $script:DefaultOcrEngine -or $script:OcrEngines.Count -gt 0)
} catch {
    $script:OcrReady = $false
}

function Invoke-WinOcr {
    param(
        [string]$ImagePath,
        [string]$Lang = "auto",
        [string]$Filter = "",
        [bool]$IncludeWords = $false
    )
    if (-not $script:OcrReady) {
        return @{ ok = $false; error = "Windows.Media.Ocr unavailable"; lines = @(); words = @() }
    }
    if (-not (Test-Path -LiteralPath $ImagePath)) {
        return @{ ok = $false; error = "Image file not found: $ImagePath"; lines = @(); words = @() }
    }

    # Pick best OCR engine: explicit lang if requested, else Windows user profile default, else en-us / first
    $engine = $null
    $langLow = if ($Lang) { $Lang.ToLowerInvariant() } else { "auto" }
    if ($langLow -ne "auto" -and $script:OcrEngines.ContainsKey($langLow)) {
        $engine = $script:OcrEngines[$langLow]
    } elseif ($null -ne $script:DefaultOcrEngine) {
        $engine = $script:DefaultOcrEngine
    } elseif ($script:OcrEngines.ContainsKey("en-us")) {
        $engine = $script:OcrEngines["en-us"]
    } else {
        $engine = ($script:OcrEngines.Values | Select-Object -First 1)
    }

    $sf = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
    $stream = Await-WinRT ($sf.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    try {
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        try {
            $ocrRes = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $filterLower = if ($Filter) { $Filter.ToLowerInvariant() } else { "" }
            $linesOut = New-Object System.Collections.Generic.List[object]
            $wordsOut = New-Object System.Collections.Generic.List[object]

            foreach ($line in $ocrRes.Lines) {
                $lText = $line.Text.Trim()
                if ($lText.Length -eq 0) { continue }
                $minX = 999999.0; $minY = 999999.0; $maxX = 0.0; $maxY = 0.0
                foreach ($w in $line.Words) {
                    $br = $w.BoundingRect
                    if ($br.X -lt $minX) { $minX = $br.X }
                    if ($br.Y -lt $minY) { $minY = $br.Y }
                    if (($br.X + $br.Width) -gt $maxX) { $maxX = $br.X + $br.Width }
                    if (($br.Y + $br.Height) -gt $maxY) { $maxY = $br.Y + $br.Height }

                    if ($IncludeWords) {
                        $wText = $w.Text.Trim()
                        if ($filterLower.Length -eq 0 -or $wText.ToLowerInvariant().Contains($filterLower)) {
                            $wordsOut.Add([PSCustomObject]@{
                                text = $wText
                                rect = @([int][Math]::Round($br.X), [int][Math]::Round($br.Y), [int][Math]::Round($br.X + $br.Width), [int][Math]::Round($br.Y + $br.Height))
                                center = @([int][Math]::Round($br.X + $br.Width / 2.0), [int][Math]::Round($br.Y + $br.Height / 2.0))
                            })
                        }
                    }
                }
                if ($maxX -gt $minX -and $maxY -gt $minY) {
                    if ($filterLower.Length -eq 0 -or $lText.ToLowerInvariant().Contains($filterLower)) {
                        $linesOut.Add([PSCustomObject]@{
                            text = $lText
                            rect = @([int][Math]::Round($minX), [int][Math]::Round($minY), [int][Math]::Round($maxX), [int][Math]::Round($maxY))
                            center = @([int][Math]::Round(($minX + $maxX) / 2.0), [int][Math]::Round(($minY + $maxY) / 2.0))
                        })
                    }
                }
            }
            return @{
                ok = $true
                lang = $engine.RecognizerLanguage.LanguageTag
                line_count = $linesOut.Count
                word_count = $wordsOut.Count
                lines = $linesOut
                words = $wordsOut
            }
        } finally {
            $bitmap.Dispose()
        }
    } finally {
        $stream.Dispose()
    }
}

$notSupported = [System.Windows.Automation.AutomationElement]::NotSupported
$docCondition = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Document
)
$strictInteractiveTypes = @(
    "Button", "Edit", "ComboBox", "CheckBox", "RadioButton",
    "TabItem", "MenuItem", "Hyperlink", "ListItem", "TreeItem", "Slider", "SplitButton"
)
$softClickableTypes = @("Text", "Group", "Custom", "Image")

$subtreeCache = New-Object System.Windows.Automation.CacheRequest
$subtreeCache.TreeScope = [System.Windows.Automation.TreeScope]::Subtree
$subtreeCache.AutomationElementMode = [System.Windows.Automation.AutomationElementMode]::None
$subtreeCache.TreeFilter = [System.Windows.Automation.Automation]::ControlViewCondition
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::NameProperty)
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::ControlTypeProperty)
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::BoundingRectangleProperty)
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::IsOffscreenProperty)
$subtreeCache.Add([System.Windows.Automation.AutomationElement]::IsPasswordProperty)
$subtreeCache.Add([System.Windows.Automation.ValuePattern]::ValueProperty)

function Find-CachedDocument {
    param([System.Windows.Automation.AutomationElement]$RootEl, [int]$MaxVisit = 400)
    $q = New-Object System.Collections.Generic.Queue[System.Windows.Automation.AutomationElement]
    $q.Enqueue($RootEl)
    $seen = 0
    while ($q.Count -gt 0 -and $seen -lt $MaxVisit) {
        $cur = $q.Dequeue()
        $seen++
        try {
            $ct = $cur.Cached.ControlType
            if ($null -ne $ct -and $ct.ProgrammaticName -eq "ControlType.Document") {
                return $cur
            }
            $ch = $cur.CachedChildren
            if ($null -ne $ch) {
                for ($i = 0; $i -lt $ch.Count; $i++) {
                    $q.Enqueue($ch[$i])
                }
            }
        } catch {}
    }
    return $null
}

function Collect-CachedSubtree {
    param(
        [System.Windows.Automation.AutomationElement]$StartEl,
        [System.Windows.Rect]$ClipRect,
        [string]$FilterLower,
        [int]$MaxNodes,
        [int]$MaxDepth,
        [bool]$InteractiveOnly,
        [bool]$IncludeSoftClickable,
        [System.Collections.Generic.List[object]]$Results,
        [System.Collections.Generic.HashSet[string]]$SeenKeys,
        [System.Windows.Automation.AutomationElement]$SkipEl = $null
    )
    $queue = New-Object System.Collections.Generic.Queue[object]
    $queue.Enqueue(@{ el = $StartEl; depth = 0 })

    $visited = 0
    $maxVisit = 3200

    while ($queue.Count -gt 0 -and $Results.Count -lt $MaxNodes -and $visited -lt $maxVisit) {
        $item = $queue.Dequeue()
        $el = $item.el
        if ($null -ne $SkipEl -and [object]::ReferenceEquals($el, $SkipEl)) {
            continue
        }
        $depth = $item.depth
        $visited++

        try {
            $c = $el.Cached
            $name = if ($c.Name) { $c.Name.Trim() } else { "" }
            $ctype = if ($c.ControlType) { $c.ControlType.ProgrammaticName -replace '^ControlType\.', '' } else { "" }
            $rect = $c.BoundingRectangle
            $offscreen = $c.IsOffscreen
            $isPassword = $false
            try { $isPassword = [bool]$c.IsPassword } catch {}

            $hasBounds = (-not $offscreen) -and (-not [double]::IsInfinity($rect.Width)) -and ($rect.Width -gt 4) -and ($rect.Height -gt 4)
            $isStrict = $ctype -in $strictInteractiveTypes
            $isSoft = $IncludeSoftClickable -and ($ctype -in $softClickableTypes) -and ($name.Length -gt 0) -and ($rect.Width -lt 600) -and ($rect.Height -lt 140)

            if ($hasBounds) {
                $l = [Math]::Max($rect.Left, $ClipRect.Left)
                $t = [Math]::Max($rect.Top, $ClipRect.Top)
                $r = [Math]::Min($rect.Right, $ClipRect.Right)
                $b = [Math]::Min($rect.Bottom, $ClipRect.Bottom)

                if (($r - $l) -gt 4 -and ($b - $t) -gt 4) {
                    $val = ""
                    if ($isPassword) {
                        $val = "***"
                    } else {
                        try {
                            $rawVal = $el.GetCachedPropertyValue([System.Windows.Automation.ValuePattern]::ValueProperty, $true)
                            if ($null -ne $rawVal -and $rawVal -ne $notSupported) {
                                $val = [string]$rawVal
                                if ($val.Length -gt 100) { $val = $val.Substring(0, 100) + "..." }
                            }
                        } catch {}
                    }

                    $include = if ($InteractiveOnly) {
                        ($isStrict -and (($name.Length -gt 0) -or ($ctype -in @("Edit", "Button", "ComboBox")))) -or $isSoft
                    } else {
                        ($name.Length -gt 0) -or ($val.Length -gt 0) -or $isStrict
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
                                    is_password = $isPassword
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

function Merge-AdjacentTextRuns {
    param([System.Collections.Generic.List[object]]$Nodes)
    if ($null -eq $Nodes -or $Nodes.Count -lt 2) { return $Nodes }
    $merged = New-Object System.Collections.Generic.List[object]
    foreach ($n in $Nodes) {
        if ($merged.Count -gt 0 -and $n.type -eq "Text" -and -not $n.is_password -and -not $n.value) {
            $prev = $merged[$merged.Count - 1]
            if ($prev.type -eq "Text" -and -not $prev.is_password -and -not $prev.value) {
                $dy = [Math]::Abs($n.center[1] - $prev.center[1])
                $dx = $n.rect[0] - $prev.rect[2]
                if ($dy -le 8 -and $dx -ge -4 -and $dx -le 14 -and ($prev.name.Length + $n.name.Length + 1) -le 140) {
                    $joiner = if ($dx -le 1) { "" } else { " " }
                    $newName = "$($prev.name)$joiner$($n.name)".Trim()
                    $nl = [Math]::Min($prev.rect[0], $n.rect[0])
                    $nt = [Math]::Min($prev.rect[1], $n.rect[1])
                    $nr = [Math]::Max($prev.rect[2], $n.rect[2])
                    $nb = [Math]::Max($prev.rect[3], $n.rect[3])
                    $merged[$merged.Count - 1] = [PSCustomObject]@{
                        type = "Text"
                        name = $newName
                        value = ""
                        is_password = $false
                        rect = @($nl, $nt, $nr, $nb)
                        center = @([int][Math]::Round(($nl + $nr) / 2.0), [int][Math]::Round(($nt + $nb) / 2.0))
                    }
                    continue
                }
            }
        }
        $merged.Add($n)
    }
    return $merged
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
        $targetPtr = [Win32UiaWorkerV5]::GetForegroundWindow()
    } else {
        $targetPtr = [IntPtr]$Hwnd
    }
    if ($targetPtr -eq [IntPtr]::Zero) {
        return @{ window = ""; mode = "none"; count = 0; content_count = 0; nodes = @() }
    }

    $filterLower = if ($Filter) { $Filter.ToLowerInvariant() } else { "" }
    $results = New-Object System.Collections.Generic.List[object]
    $seenKeys = New-Object System.Collections.Generic.HashSet[string]

    try {
        # Single-call CacheRequest (TreeScope.Subtree) eliminates double-caching of huge Document trees
        $cachedRoot = $null
        $subtreeCache.Push()
        try {
            $cachedRoot = [System.Windows.Automation.AutomationElement]::FromHandle($targetPtr)
        } finally {
            $subtreeCache.Pop()
        }
        if ($null -eq $cachedRoot) {
            return @{ window = ""; mode = "none"; count = 0; content_count = 0; nodes = @() }
        }

        $winName = try { $cachedRoot.Cached.Name } catch { "" }
        $clipRect = try { $cachedRoot.Cached.BoundingRectangle } catch { New-Object System.Windows.Rect(0, 0, 10000, 10000) }
        if ([double]::IsInfinity($clipRect.Width) -or $clipRect.Width -le 0) {
            $clipRect = New-Object System.Windows.Rect(0, 0, 10000, 10000)
        }

        $docEl = Find-CachedDocument -RootEl $cachedRoot
        if ($null -ne $docEl) {
            $docBudget = [Math]::Max(20, [int]($MaxNodes * 0.8))
            Collect-CachedSubtree -StartEl $docEl -ClipRect $clipRect -FilterLower $filterLower -MaxNodes $docBudget -MaxDepth $MaxDepth -InteractiveOnly $InteractiveOnly -IncludeSoftClickable $true -Results $results -SeenKeys $seenKeys
        }

        if ($results.Count -lt $MaxNodes) {
            Collect-CachedSubtree -StartEl $cachedRoot -ClipRect $clipRect -FilterLower $filterLower -MaxNodes $MaxNodes -MaxDepth ([Math]::Min(8, $MaxDepth)) -InteractiveOnly $InteractiveOnly -IncludeSoftClickable $false -Results $results -SeenKeys $seenKeys -SkipEl $docEl
        }

        # Merge fragmented Chromium/Electron same-line Text word runs into compact lines
        $results = Merge-AdjacentTextRuns -Nodes $results

        # Count real content elements below the window titlebar (top 60px) so titlebar-only windows trigger visual fallback
        $chromeCutoff = $clipRect.Top + 60
        $contentCount = 0
        foreach ($n in $results) {
            if ($n.center[1] -gt $chromeCutoff) { $contentCount++ }
        }

        return @{
            window = $winName
            mode = if ($null -ne $docEl) { "cache_document_first" } else { "cache_request" }
            count = $results.Count
            content_count = $contentCount
            nodes = $results
        }
    } catch {
        return @{ window = ""; mode = "error"; error = $_.Exception.Message; count = 0; content_count = 0; nodes = @() }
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
        content_count = $data.content_count
        text = ($lines -join "`n")
    }
}

function Invoke-UiaPattern {
    param(
        [int]$X,
        [int]$Y,
        [string]$Pattern = "invoke",
        [string]$Value = ""
    )
    try {
        $pt = New-Object System.Windows.Point([double]$X, [double]$Y)
        $el = [System.Windows.Automation.AutomationElement]::FromPoint($pt)
        if ($null -eq $el) {
            return @{ ok = $false; fallback_click = $true; error = "No UIA element at point" }
        }
        $elName = try { $el.Current.Name } catch { "" }
        $patLow = $Pattern.ToLowerInvariant()
        $patObj = $null
        if ($patLow -eq "invoke") {
            if ($el.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$patObj)) {
                $patObj.Invoke()
                return @{ ok = $true; pattern = "invoke"; element = $elName }
            }
            return @{ ok = $false; fallback_click = $true; element = $elName; error = "InvokePattern unsupported" }
        } elseif ($patLow -eq "toggle") {
            if ($el.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$patObj)) {
                $patObj.Toggle()
                $state = try { $patObj.Current.ToggleState.ToString() } catch { "" }
                return @{ ok = $true; pattern = "toggle"; element = $elName; toggle_state = $state }
            }
            return @{ ok = $false; fallback_click = $true; element = $elName; error = "TogglePattern unsupported" }
        } elseif ($patLow -eq "set_value") {
            if ($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$patObj)) {
                if ($patObj.Current.IsReadOnly) {
                    return @{ ok = $false; fallback_click = $true; element = $elName; error = "ValuePattern is read-only" }
                }
                $patObj.SetValue($Value)
                return @{ ok = $true; pattern = "set_value"; element = $elName; length = $Value.Length }
            }
            return @{ ok = $false; fallback_click = $true; element = $elName; error = "ValuePattern unsupported" }
        }
        return @{ ok = $false; fallback_click = $true; error = "Unknown pattern: $Pattern" }
    } catch {
        return @{ ok = $false; fallback_click = $true; error = $_.Exception.Message }
    }
}

Write-Output (@{ ready = $true; version = "6.0"; ocr_ready = $script:OcrReady; ocr_langs = @($script:OcrEngines.Keys) } | ConvertTo-Json -Compress)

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
        elseif ($op -eq "ocr") {
            $imgPath = [string]$req.image_path
            $lang = if ($req.lang) { [string]$req.lang } else { "auto" }
            $filter = if ($req.filter) { [string]$req.filter } else { "" }
            $incWords = if ($null -ne $req.include_words) { [bool]$req.include_words } else { $false }
            $res = Invoke-WinOcr -ImagePath $imgPath -Lang $lang -Filter $filter -IncludeWords $incWords
            Write-Output ($res | ConvertTo-Json -Depth 5 -Compress)
        }
        elseif ($op -eq "pattern") {
            $px = if ($null -ne $req.x) { [int]$req.x } else { 0 }
            $py = if ($null -ne $req.y) { [int]$req.y } else { 0 }
            $pat = if ($req.pattern) { [string]$req.pattern } else { "invoke" }
            $pval = if ($null -ne $req.value) { [string]$req.value } else { "" }
            $res = Invoke-UiaPattern -X $px -Y $py -Pattern $pat -Value $pval
            Write-Output ($res | ConvertTo-Json -Depth 4 -Compress)
        }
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
