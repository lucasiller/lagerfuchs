# Erzeugt die PNG-Icons der Lagerfuchs-Bildmarke (PWA, iOS, Teams) aus derselben Geometrie wie logo.svg.
# Aufruf unter Windows:  powershell -File scripts/make-icons.ps1 -Repo .
param([Parameter(Mandatory)] [string] $Repo)
Add-Type -AssemblyName System.Drawing

function New-Icon {
    param([string] $Path, [int] $Size, [double] $Scale = 1.0, [string] $Shape = 'rounded', [switch] $Outline)
    $bmp = New-Object System.Drawing.Bitmap $Size, $Size
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = 'AntiAlias'
    $g.PixelOffsetMode = 'HighQuality'
    $g.Clear([System.Drawing.Color]::Transparent)
    $petrol = [System.Drawing.Color]::FromArgb(24, 58, 74)
    $orange = [System.Drawing.Color]::FromArgb(232, 116, 44)
    $ear = [System.Drawing.Color]::FromArgb(184, 80, 26)
    $white = [System.Drawing.Color]::White
    $k = $Size / 512.0

    if (-not $Outline) {
        $brush = New-Object System.Drawing.SolidBrush $petrol
        if ($Shape -eq 'square') {
            $g.FillRectangle($brush, 0, 0, $Size, $Size)
        } else {
            $r = [single](114 * $k * 2)
            $p = New-Object System.Drawing.Drawing2D.GraphicsPath
            $s = [single]$Size
            $p.AddArc(0, 0, $r, $r, 180, 90); $p.AddArc($s - $r, 0, $r, $r, 270, 90)
            $p.AddArc($s - $r, $s - $r, $r, $r, 0, 90); $p.AddArc(0, $s - $r, $r, $r, 90, 90)
            $p.CloseFigure(); $g.FillPath($brush, $p)
        }
    }

    # Motiv um den Mittelpunkt skalieren (Scale < 1 lässt Rand für maskierbare Icons)
    $m = { param($x, $y) New-Object System.Drawing.PointF ([single]((256 + ($x - 256) * $Scale) * $k)), ([single]((256 + ($y - 256) * $Scale) * $k)) }
    $poly = { param($color, [int[]] $xy)
        $pts = for ($i = 0; $i -lt $xy.Length; $i += 2) { & $m $xy[$i] $xy[$i + 1] }
        $g.FillPolygon((New-Object System.Drawing.SolidBrush $color), [System.Drawing.PointF[]]$pts)
    }
    $dot = { param($color, $x, $y, $r)
        $c = & $m $x $y; $rr = $r * $Scale * $k
        $g.FillEllipse((New-Object System.Drawing.SolidBrush $color), [single]($c.X - $rr), [single]($c.Y - $rr), [single](2 * $rr), [single](2 * $rr))
    }
    $head = 132, 104, 214, 184, 298, 184, 380, 104, 394, 254, 256, 418, 118, 254

    if ($Outline) {
        # Teams-Umrissicon: nur weiße Kopfform mit ausgesparten Augen
        & $poly $white $head
        $g.CompositingMode = 'SourceCopy'
        & $dot ([System.Drawing.Color]::Transparent) 204 252 24
        & $dot ([System.Drawing.Color]::Transparent) 308 252 24
    } else {
        & $poly $orange $head
        & $poly $ear @(150, 146, 196, 190, 144, 224)
        & $poly $ear @(362, 146, 316, 190, 368, 224)
        & $poly $white @(118, 254, 204, 290, 256, 338, 308, 290, 394, 254, 256, 418)
        & $poly $petrol @(232, 382, 280, 382, 256, 412)
        & $dot $petrol 204 252 15
        & $dot $petrol 308 252 15
    }

    $g.Dispose()
    New-Item -ItemType Directory -Force (Split-Path $Path) | Out-Null
    $bmp.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    "{0}  {1}x{1}" -f (Split-Path $Path -Leaf), $Size
}

$icons = Join-Path $Repo 'frontend\public\icons'
$teams = Join-Path $Repo 'deploy\teams'
New-Icon -Path "$icons\icon-192.png" -Size 192
New-Icon -Path "$icons\icon-512.png" -Size 512
New-Icon -Path "$icons\icon-maskable-512.png" -Size 512 -Shape square -Scale 0.78
New-Icon -Path "$icons\apple-touch-icon.png" -Size 180 -Shape square -Scale 0.9
New-Icon -Path "$teams\color.png" -Size 192 -Shape square -Scale 0.78
New-Icon -Path "$teams\outline.png" -Size 32 -Outline -Scale 1.15
