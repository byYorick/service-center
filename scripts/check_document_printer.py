"""Проверка встроенного PDF-движка Windows на двух страницах без физического принтера."""

import io
import subprocess
from pathlib import Path

from PIL import Image

CHECK = r"""
$buffer = [System.IO.MemoryStream]::new()
$pdf = Read-DocumentPdf $buffer
if ($pdf.PageCount -ne 2) { throw 'Expected two pages.' }
$state = @{ Index = 0 }
$bitmap = [System.Drawing.Bitmap]::new(800, 1100)
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$eventArgs = [pscustomobject]@{
    PageSettings = @{ PrintableArea = [System.Drawing.RectangleF]::new(0,0,800,1100) }
    Graphics = $graphics
    HasMorePages = $false
}
foreach ($color in @('Red','Blue')) {
    Write-DocumentPage $eventArgs $pdf $state
    $pixel = $bitmap.GetPixel(400,550)
    $channel = $color.Substring(0, 1)
    if ($pixel.$channel -lt 200 -or $pixel.G -gt 50) { throw "Wrong page color: $pixel" }
    if ($eventArgs.HasMorePages -ne ($color -eq 'Red')) { throw 'Incorrect pagination.' }
}
if ($state.Index -ne 2) { throw 'Incomplete PDF.' }
Write-Output 'PDF pages rendered in order.'
"""


def main() -> None:
    script = Path("backend/apps/printing/services/print_document.ps1").read_text(encoding="utf-8")
    data = io.BytesIO()
    first = Image.new("RGB", (595, 842), "red")
    second = Image.new("RGB", (420, 595), "blue")
    first.save(data, "PDF", save_all=True, append_images=[second])
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script + CHECK],
        input=data.getvalue(),
        check=True,
        timeout=60,
    )


if __name__ == "__main__":
    main()
