# Persistent Windows.Media.Ocr Worker (stdin/stdout JSON-lines, zero cold-start)
# Uses built-in WinRT Windows.Media.Ocr on Windows 10/11 (no external packages).

$ErrorActionPreference = 'SilentlyContinue'
[Console]::InputEncoding  = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

Add-Type -AssemblyName System.Runtime.WindowsRuntime

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Storage.FileAccessMode, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]

$ocrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$ready = @{ ready = ($null -ne $ocrEngine); lang = if ($ocrEngine) { $ocrEngine.RecognizerLanguage.LanguageTag } else { "" } }
[Console]::Out.WriteLine(($ready | ConvertTo-Json -Compress))
[Console]::Out.Flush()

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $line = $line.Trim()
    if (-not $line) { continue }

    try {
        $req = $line | ConvertFrom-Json
    } catch {
        [Console]::Out.WriteLine('{"error":"invalid_json","lines":[]}')
        [Console]::Out.Flush()
        continue
    }

    if ($req.op -eq 'quit') { break }

    if ($null -eq $ocrEngine) {
        [Console]::Out.WriteLine('{"error":"ocr_engine_unavailable","lines":[]}')
        [Console]::Out.Flush()
        continue
    }

    $imgPath = [string]$req.image_path
    if (-not $imgPath -or -not (Test-Path -LiteralPath $imgPath)) {
        [Console]::Out.WriteLine('{"error":"image_not_found","lines":[]}')
        [Console]::Out.Flush()
        continue
    }

    $ox = if ($null -ne $req.origin_x) { [int]$req.origin_x } else { 0 }
    $oy = if ($null -ne $req.origin_y) { [int]$req.origin_y } else { 0 }
    $maxItems = if ($null -ne $req.max_items) { [int]$req.max_items } else { 90 }
    $filter = if ($null -ne $req.filter) { ([string]$req.filter).ToLowerInvariant() } else { "" }

    try {
        $file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)) ([Windows.Storage.StorageFile])
        $stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $ocrRes = Await-WinRT ($ocrEngine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $stream.Dispose()
        $bitmap.Dispose()

        $outLines = New-Object System.Collections.Generic.List[object]
        foreach ($ln in $ocrRes.Lines) {
            $txt = ([string]$ln.Text).Trim()
            if (-not $txt) { continue }
            if ($filter -and -not $txt.ToLowerInvariant().Contains($filter)) { continue }

            $minX = [double]::MaxValue
            $minY = [double]::MaxValue
            $maxX = [double]::MinValue
            $maxY = [double]::MinValue
            foreach ($w in $ln.Words) {
                $r = $w.BoundingRect
                if ($r.X -lt $minX) { $minX = $r.X }
                if ($r.Y -lt $minY) { $minY = $r.Y }
                if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
                if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
            }
            if ($minX -eq [double]::MaxValue) { continue }
            $x1 = $ox + [int][Math]::Round($minX)
            $y1 = $oy + [int][Math]::Round($minY)
            $x2 = $ox + [int][Math]::Round($maxX)
            $y2 = $oy + [int][Math]::Round($maxY)
            $cx = [int][Math]::Round(($x1 + $x2) / 2.0)
            $cy = [int][Math]::Round(($y1 + $y2) / 2.0)

            $outLines.Add(@{
                text   = $txt
                rect   = @($x1, $y1, $x2, $y2)
                center = @($cx, $cy)
            })
            if ($outLines.Count -ge $maxItems) { break }
        }

        $resp = @{
            ok    = $true
            lang  = $ocrEngine.RecognizerLanguage.LanguageTag
            count = $outLines.Count
            lines = $outLines
        }
        [Console]::Out.WriteLine(($resp | ConvertTo-Json -Compress -Depth 5))
    } catch {
        $err = @{ ok = $false; error = $_.Exception.Message; count = 0; lines = @() }
        [Console]::Out.WriteLine(($err | ConvertTo-Json -Compress))
    }
    [Console]::Out.Flush()
}
