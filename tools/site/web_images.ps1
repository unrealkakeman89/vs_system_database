# Turns card images into small JPEGs for the website. Reads "<png><tab><jpg>" lines.
$ErrorActionPreference = 'Stop'
$jobs = @([Console]::In.ReadToEnd().TrimStart([char]0xFEFF) -split "`r?`n" | Where-Object { $_ })
$jobs | ForEach-Object { Split-Path ($_ -split "`t")[1] } | Sort-Object -Unique |
    ForEach-Object { $null = New-Item -ItemType Directory -Force $_ }

$groups = $jobs | Group-Object { [math]::Floor([array]::IndexOf($jobs, $_) / 200) }
$groups | ForEach-Object -ThrottleLimit 6 -Parallel {
    Add-Type -AssemblyName System.Drawing
    $jpeg = [Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object MimeType -eq 'image/jpeg'
    $quality = [Drawing.Imaging.EncoderParameters]::new(1)
    $quality.Param[0] = [Drawing.Imaging.EncoderParameter]::new([Drawing.Imaging.Encoder]::Quality, [long]80)
    foreach ($job in $_.Group) {
        $from, $to = $job -split "`t"
        $image = [Drawing.Image]::FromFile($from)
        try { $image.Save($to, $jpeg, $quality) } finally { $image.Dispose() }
    }
}
$size = ($jobs | ForEach-Object { (Get-Item -LiteralPath ($_ -split "`t")[1]).Length } | Measure-Object -Sum).Sum
"$($jobs.Count) pictures, $([math]::Round($size / 1MB)) MB"
