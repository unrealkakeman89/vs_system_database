<#
.SYNOPSIS
Finds and crops the artwork for one set, for build_sets.py to put on the cards.

.DESCRIPTION
OCTGN has a small scan of every card. Each file in Database/original_arts is
compared with those scans; when one is clearly the printed picture it is cropped
the way the real card was. Next choice is art from a finished <SET>.mse-set* file
in the MSE folder. Whatever is left gets the art cut from the scan.

Run from the repository root with PowerShell 7:
    pwsh tools/mse/match_art.ps1 DOR -Mse "C:/path/to/MSE"
    python tools/mse/build_sets.py DOR

To choose a picture yourself, add the card to tools/mse/art_overrides.json:
    {"DOR005": "Project EA Finds/Some File.jpg", "DOR006": "scan", "DOR007": "finished"}
To cut lettering off the bottom of a picture, say how much of it to lose:
    {"DOR008": {"file": "Project EA Finds/Other File.jpg", "trimBottom": 0.06}}
To choose the part yourself, give left, top and width in the picture's pixels:
    {"DOR009": {"file": "Project EA Finds/Framed.jpg", "area": [6, 66, 300]}}
To take out white lettering that stands on black, box it in (left, top, width, height):
    {"DOR009": {"file": "Project EA Finds/Comic Panel.jpg", "erase": [339, 1601, 130, 92]}}
Add "colors": "scan" to give a faded picture the printed card's colors.
A picture cut from a scan loses a sliver at each side; to keep all of it:
    {"DOR010": {"file": "scan", "inset": 0}}
"area" works for "scan" too, in the scan's pixels, when a strip of the printed frame shows.
After changing a few cards here, redo only those (seconds instead of a minute):
    ./tools/mse/match_art.ps1 DOR -Cards DOR009, DOR010
#>
param(
    [Parameter(Mandatory)][string]$Set,
    [string]$Mse,                  # optional folder with finished .mse-set files
    [string[]]$Cards,              # only these cards; the rest stay as they are
    [double]$MinScore = 0.85,      # when only the picture agrees
    [double]$MinNamedScore = 0.6,  # when the file name agrees too
    [double]$MinLabelScore = 0.5,  # when a finished card's name agrees
    [string]$Octgn = "$env:LOCALAPPDATA\Programs\OCTGN\Data",
    [string]$Out = "$PSScriptRoot\..\..\build\mse\art"
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem, System.Drawing
$Set = $Set.ToUpper()
$libraries = @(
    'System.Drawing.Common', 'System.Drawing.Primitives', 'System.Collections', 'System.Collections.Concurrent', 'System.Linq',
    'System.Runtime', 'System.Runtime.InteropServices', 'System.Threading.Tasks.Parallel',
    'System.Threading', 'System.Numerics.Vectors',
    'System.Private.Windows.Core', 'System.Private.Windows.GdiPlus'   # newer PowerShell only
) | Where-Object { Test-Path "$PSHOME\$_.dll" }
Add-Type -Path "$PSScriptRoot\MatchArt.cs" -ReferencedAssemblies $libraries -CompilerOptions '/optimize+' -IgnoreWarnings -WarningAction SilentlyContinue

$repo = (Resolve-Path "$PSScriptRoot\..\..").Path
$artRoot = Join-Path $repo 'Database\original_arts'
$game = '76114574-5252-4C4C-4A4A-423116452450'

# Card number -> scan, from OCTGN's own card list.
$scans = [ordered]@{}
$names = @{}
foreach ($xmlFile in Get-ChildItem "$Octgn\GameDatabase\$game\Sets\*\set.xml") {
    $xml = [xml](Get-Content -LiteralPath $xmlFile -Raw)
    foreach ($card in $xml.set.cards.card) {
        $number = ($card.property | Where-Object name -eq 'Card Number').value
        if ($number -notmatch "^\s*$Set-?0*(\d+)\s*$") { continue }
        $scan = "$Octgn\ImageDatabase\$game\Sets\$($xmlFile.Directory.Name)\Cards\$($card.id).jpg"
        if (Test-Path -LiteralPath $scan) {
            $code = '{0}{1:d3}' -f $Set, [int]$number.Trim().Substring($Set.Length).Trim('-')
            $scans[$code] = $scan
            $names[$code] = $card.name
        }
    }
}
if (-not $scans.Count) { throw "OCTGN has no scans for $Set in $Octgn" }

function Save-Mirrored($file, $name) {
    $folder = New-Item -ItemType Directory -Force "$Out\..\mirrored"
    $image = [Drawing.Image]::FromFile($file)
    $image.RotateFlip('RotateNoneFlipX')
    $image.Save("$folder\$name.png", [Drawing.Imaging.ImageFormat]::Png)
    $image.Dispose()
    "$folder\$name.png"
}

# Blackens what has no color inside the box (white letters and their gray edges); colored parts stay.
function Save-Erased($file, $box, $name) {
    $folder = New-Item -ItemType Directory -Force "$Out\..\erased"
    $image = [Drawing.Bitmap]::new($file)
    $black = $image.GetPixel($box[0], $box[1])   # the box starts on the black around the letters
    foreach ($y in $box[1]..($box[1] + $box[3] - 1)) {
        foreach ($x in $box[0]..($box[0] + $box[2] - 1)) {
            $c = $image.GetPixel($x, $y)
            $most = [Math]::Max($c.R, [Math]::Max($c.G, $c.B)); $least = [Math]::Min($c.R, [Math]::Min($c.G, $c.B))
            if ($most - $least -lt 30) { $image.SetPixel($x, $y, $black) }
        }
    }
    $image.Save("$folder\$name.png", [Drawing.Imaging.ImageFormat]::Png)
    $image.Dispose()
    "$folder\$name.png"
}

$bordered = New-Item -ItemType Directory -Force "$Out\..\bordered"
# OCTGN's World's Finest scans are photos of real cards, each lying a little differently: lay them over the repository's.
if ($Set -in 'DWF') {
    $jobs = @($scans.Keys | ForEach-Object { [pscustomobject]@{ Code = $_; Scan = $scans[$_]; Guide = "$repo\Database\card_images\original\$Set\$_.jpg" } } | Where-Object { Test-Path -LiteralPath $_.Guide })
    [MatchArt]::LineUpAll([string[]]$jobs.Scan, [string[]]$jobs.Guide, [string[]]($jobs.Code | ForEach-Object { "$bordered\$_-straight.png" })) |
        ForEach-Object { $n = 0 } { $scans[$jobs[$n++].Code] = $_ }
}
foreach ($code in @($scans.Keys)) { $scans[$code] = [MatchArt]::WithBorder($scans[$code], "$bordered\$code.png") }
# OCTGN's scans of these sets are worse than the repository's own: too blue and contrasty (MFF) or blurred (EHB).
if ($Set -in 'MFF', 'EHB') {
    foreach ($code in @($scans.Keys)) {
        $own = "$repo\Database\card_images\original\$Set\$code.jpg"
        if (Test-Path -LiteralPath $own) { $scans[$code] = $own }
    }
}

# OCTGN's scans of these sets are sharper but too vivid (MTU) or faded (DWF), so they get the colors of the repository's.
if ($Set -in 'MTU', 'DWF') {
    foreach ($code in @($scans.Keys)) {
        $own = "$repo\Database\card_images\original\$Set\$code.jpg"
        if (Test-Path -LiteralPath $own) { $scans[$code] = [MatchArt]::Recolor($scans[$code], $own, "$bordered\$code-recolored.png") }
    }
}

# A card printed as a mirror image is turned round first; build_sets.py mirrors
# the finished card again.
$fixes = Get-Content "$PSScriptRoot\overrides.json" -Raw | ConvertFrom-Json -AsHashtable
foreach ($code in @($scans.Keys | Where-Object { $fixes[$_].Mirrored })) {
    $scans[$code] = Save-Mirrored $scans[$code] "$code-scan"
}

$overrides = @{}
$overrideFile = "$PSScriptRoot\art_overrides.json"
if (Test-Path $overrideFile) { $overrides = Get-Content $overrideFile -Raw | ConvertFrom-Json -AsHashtable }

# Scans are not all framed alike, so measure where each kind of card has its picture.
# Fewer than 8 cards give an unsure answer, so those keep the usual box.
# Two-team cards of Justice League have a narrower picture, to make room for the
# second name; later sets print both names on the left (see TEAM_ON_RIGHT_SETS).
$kinds = @{}
$twoTeams = @{}
$extended = @{}   # printed with a taller picture; overrides.json gives these their own frame
$mutants = @{}   # these have a strip with their trait over the bottom of the picture
$renumbered = Get-Content "$PSScriptRoot\renumbered.json" -Raw | ConvertFrom-Json -AsHashtable
Get-Content "$repo\Database\Card Database.json" -Raw | ConvertFrom-Json | Where-Object 'Set Code' -eq $Set | ForEach-Object {
    $code = $renumbered[$_.'Card Code'].printed ?? $_.'Card Code'   # scans go by the printed number
    $twoTeams[$code] = $Set -eq 'DJL' -and $_.Type -eq 'Character' -and ($fixes[$code].Team ?? $_.Team) -like '*/*'
    $mutants[$code] = [bool]($fixes[$code].'Mutant Trait' ?? $_.'Mutant Trait')
    $extended[$code] = $fixes[$code].Style -eq 'standard-ea'
    $kinds[$code] = $_.Type + ($twoTeams[$code] ? ' of two teams' : '') + ($extended[$code] ? ' with extended art' : '')
}
$windows = @{}
foreach ($group in $scans.Keys | Where-Object { -not $mutants[$_] } | Group-Object { "$($kinds[$_])" }) {
    if ($group.Count -ge 8) { $windows[$group.Name] = [MatchArt]::Window([string[]]@($group.Group | ForEach-Object { $scans[$_] }), $group.Name -like '* of two teams') }
}

$codes = @($scans.Keys | Sort-Object)
if ($Cards) {
    $unknown = @($Cards | Where-Object { $_ -notin $codes })
    if ($unknown) { throw "No scan for $($unknown -join ', ')" }
    $codes = @($codes | Where-Object { $_ -in $Cards })
}
# Nothing to look for when every card's picture is already chosen.
$search = @($codes | Where-Object { -not $overrides[$_] }).Count -gt 0
$art = @(if ($search) {
    Get-ChildItem $artRoot -Recurse -File | Where-Object Extension -in '.jpg', '.jpeg', '.png', '.gif' | ForEach-Object FullName
})
$unreadable = [Collections.Generic.List[string]]::new()
$scanList = [string[]]@($codes | ForEach-Object { $scans[$_] })
$nameList = [string[]]@($codes | ForEach-Object { $names[$_] })
$rightList = [double[]]@($codes | ForEach-Object { $twoTeams[$_] ? 0.83 : [MatchArt]::Inner[2] })
$timer = [Diagnostics.Stopwatch]::StartNew()
$found = [MatchArt]::Find($scanList, $nameList, [string[]]$art, 3, $unreadable, $rightList)
"compared $($codes.Count) cards with $($art.Count) pictures in $([int]$timer.Elapsed.TotalSeconds)s"
if ($unreadable.Count) { "could not read $($unreadable.Count) art files"; $unreadable | Select-Object -First 5 }

# The template's art box (74,104 to 474,427 on a 500x700 card) as fractions of a
# scan, lining the scan's visible window up with the template's.
# On a two-team card the box is 350 wide instead of 400.
$oneTeamBox = [double[]]@(0.1195, 0.1210, 0.9701, 0.6135)
$twoTeamBox = [double[]]@(0.1195, 0.1210, 0.8638, 0.6135)
# With extended art the box is 395 x 445, at (58,103).
$extendedBox = [double[]]@(0.1145, 0.1480, 0.9025, 0.7820)
$inset = 0.02   # trims the frame's edge out of pictures cut from a scan
function Get-Inside($box, $by) { , [double[]]@(($box[0] + $by), ($box[1] + $by / 2), ($box[2] - $by), ($box[3] - $by / 2)) }

# Art from finished sets, saved under the name on its card. It is matched by
# picture too, because some of those cards hold the wrong name.
$finished = $null
if ($Mse) {
    $folder = "$Out\..\finished-cards\$Set"
    New-Item -ItemType Directory -Force "$folder\wide" | Out-Null
    $count = 0
    $pictures = foreach ($file in Get-ChildItem -LiteralPath $Mse -File | Where-Object Name -like "$Set.mse-set*") {
        $zip = [IO.Compression.ZipFile]::OpenRead($file.FullName)
        $reader = [IO.StreamReader]::new($zip.GetEntry('set').Open())
        $blocks = $reader.ReadToEnd() -split '(?m)^card:'
        $reader.Dispose()
        foreach ($block in $blocks) {
            if ($block -notmatch '(?m)^\timage: (\S+)') { continue }
            $entry = $zip.GetEntry($Matches[1])
            if (-not $entry) { continue }
            $words = foreach ($key in 'name', 'identity', 'version') {
                if ($block -match "(?m)^\t${key}: (.+?)\r?$") { $Matches[1] }
            }
            $label = "$(++$count) " + ($words -join ' ' -replace '<[^>]*>|[^\w ]')
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, "$folder\$label.jpg", $true)
            [MatchArt]::Stretch("$folder\$label.jpg", 400 / 321, "$folder\wide\$label.png")
            "$folder\$label.jpg", "$folder\wide\$label.png"
        }
        $zip.Dispose()
    }
    if ($pictures) { $finished = [MatchArt]::Find($scanList, $nameList, [string[]]$pictures, 1, $unreadable, $rightList) }
}

function Test-Match($match, $named = $MinNamedScore) { $match.Score -ge ($match.Named ? $named : $MinScore) }

New-Item -ItemType Directory -Force $Out | Out-Null
$report = [ordered]@{}
$kept = $Cards -and (Test-Path "$Out\$Set.json") ? (Get-Content "$Out\$Set.json" -Raw | ConvertFrom-Json -AsHashtable) : @{}
foreach ($code in $kept.Keys | Sort-Object) { $report[$code] = $kept[$code] }
for ($i = 0; $i -lt $codes.Count; $i++) {
    $code = $codes[$i]
    $box = $extended[$code] ? $extendedBox : $twoTeams[$code] ? $twoTeamBox : $oneTeamBox
    $aspect = $extended[$code] ? 395 / 445 : ($twoTeams[$code] ? 350 : 400) / 321
    $scanBox = Get-Inside $box $inset
    $best = $found[$i] | Where-Object { Test-Match $_ } | Select-Object -First 1
    $forced = $overrides[$code]
    $trim = 0; $mirror = $false; $area = $null; $erase = $null; $colorsFrom = $null; $cut = $scanBox; $ownInset = $false
    if ($forced -is [Collections.IDictionary]) {
        if ($forced.trimBottom) { $trim = $forced.trimBottom }
        if ($forced.colors -eq 'scan') { $colorsFrom = $scans[$code] }
        $area = $forced.area; $erase = $forced.erase
        $mirror = $forced.mirror   # the card is printed backwards but its drawing is not
        if ($null -ne $forced.inset) { $ownInset = $true; $cut = Get-Inside $box $forced.inset }
        $forced = $forced.file
    }
    if ($forced -and $forced -notin 'scan', 'finished') {
        $file = (Resolve-Path -LiteralPath (Join-Path $artRoot $forced)).Path
        if ($mirror) { $file = Save-Mirrored $file "$code-art" }
        if ($erase) { $file = Save-Erased $file $erase "$code-art" }
        $best = [MatchArt]::Find([string[]]@($scans[$code]), [string[]]@($names[$code]), [string[]]@($file), 1, $unreadable, [double[]]@($rightList[$i]))[0][0]
        $best.X += $best.W * $trim / 2   # stay centered and keep the shape
        $best.W *= 1 - $trim
        $best.H *= 1 - $trim
        if ($area) {   # the match that makes Crop's box land on this area
            $in = [MatchArt]::Inner
            $sx = $area[2] / ($box[2] - $box[0]); $sy = $area[2] / $aspect / ($box[3] - $box[1])
            $best.X = $area[0] + ($in[0] - $box[0]) * $sx; $best.W = ($best.Right - $in[0]) * $sx
            $best.Y = $area[1] + ($in[1] - $box[1]) * $sy; $best.H = ($in[3] - $in[1]) * $sy
        }
    }
    if ($best -and $forced -notin 'scan', 'finished') {
        $rect = [MatchArt]::Crop($best, $box, $aspect, "$Out\$code.jpg", $colorsFrom, $mutants[$code])
        $source = [IO.Path]::GetRelativePath($artRoot, $best.File).Replace('\', '/')
        if ($mirror -or $erase) { $source = $forced }
    } elseif ($forced -ne 'scan' -and $finished -and ($forced -eq 'finished' -or (Test-Match $finished[$i][0] $MinLabelScore))) {
        $best = $finished[$i][0]
        # These pictures are faded, so take the colors from the scan.
        $rect = [MatchArt]::Crop($best, $scanBox, $aspect, "$Out\$code.jpg", $scans[$code], $mutants[$code])
        $source = 'finished set'
    } else {
        $size = [Drawing.Image]::FromFile($scans[$code]); $w = $size.Width; $h = $size.Height; $size.Dispose()
        $in = [MatchArt]::Inner
        $whole = [ArtMatch]@{ File = $scans[$code]; X = $in[0] * $w; Y = $in[1] * $h; W = ($in[2] - $in[0]) * $w; H = ($in[3] - $in[1]) * $h }
        $window = $windows["$($kinds[$code])"]
        if ($area) {
            $cut = [double[]]@(($area[0] / $w), ($area[1] / $h), (($area[0] + $area[2]) / $w), (($area[1] + $area[2] / $aspect) / $h))
        } elseif ($window -and -not $ownInset -and ($window[1] -gt $cut[1] -or $window[3] -lt $cut[3])) {
            # Stay clear of the printed frame above and below. The template hides the
            # sides, so the width just follows from the height and nothing is stretched.
            $top = [Math]::Max($cut[1], $window[1] + 1 / 480); $bottom = [Math]::Min($cut[3], $window[3] - 1 / 480)
            $half = ($bottom - $top) * $h * $aspect / $w / 2; $middle = ($window[0] + $window[2]) / 2
            $cut = [double[]]@(($middle - $half), $top, ($middle + $half), $bottom)
        }
        $rect = $mutants[$code] ?
            [MatchArt]::CropMutant($scans[$code], $cut[1], ($cut[0] + $cut[2]) / 2, $aspect, "$Out\$code.jpg") :
            [MatchArt]::Crop($whole, $cut, $aspect, "$Out\$code.jpg")
        $source = 'scan'
    }
    $report[$code] = [ordered]@{
        source = $source; score = $source -eq 'scan' ? $null : [Math]::Round($best.Score, 3); rect = $rect
        finished = $finished ? [Math]::Round($finished[$i][0].Score, 3) : $null
        candidates = @($found[$i] | ForEach-Object { '{0:n3}{1} {2}' -f $_.Score, ($_.Named ? '*' : ' '), [IO.Path]::GetRelativePath($artRoot, $_.File).Replace('\', '/') })
    }
}
$report | ConvertTo-Json -Depth 4 | Set-Content "$Out\$Set.json" -Encoding utf8
"$Set`: " + (($report.Values | Group-Object { $_.source -in 'scan', 'finished set' ? $_.source : 'original art' } |
    ForEach-Object { "$($_.Count) from $($_.Name)" }) -join ', ')
