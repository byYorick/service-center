# Windows PowerShell 5.1, Windows 10/11. No temporary copies of client documents.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType=WindowsRuntime]
$null = [Windows.Data.Pdf.PdfPageRenderOptions, Windows.Data.Pdf, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]

function Read-DocumentPdf($buffer) {
    [Console]::OpenStandardInput().CopyTo($buffer)
    $buffer.Position = 0
    $source = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($buffer)
    $load = [Windows.Data.Pdf.PdfDocument]::LoadFromStreamAsync($source)
    $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1
    $pdf = $asTask.MakeGenericMethod([Windows.Data.Pdf.PdfDocument]).Invoke($null, @($load)).GetAwaiter().GetResult()
    if ($pdf.PageCount -lt 1) { throw 'Empty PDF.' }
    return $pdf
}

function Write-DocumentPage {
    param($eventArgs, $pdf, $state)
    $page = $pdf.GetPage([uint32]$state.Index)
    $stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
    $inputStream = $null
    $image = $null
    try {
        $options = [Windows.Data.Pdf.PdfPageRenderOptions]::new()
        $options.DestinationWidth = [uint32]($page.Size.Width * 300 / 96)
        $options.DestinationHeight = [uint32]($page.Size.Height * 300 / 96)
        $render = $page.RenderToStreamAsync($stream, $options)
        $asAction = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
            $_.Name -eq 'AsTask' -and -not $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
            $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction'
        } | Select-Object -First 1
        $asAction.Invoke($null, @($render)).GetAwaiter().GetResult() | Out-Null
        $stream.Seek(0)
        $inputStream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
        $image = [System.Drawing.Image]::FromStream($inputStream)
        # PDF units are 1/96 inch. PrintDocument uses hundredths of an inch.
        $area = $eventArgs.PageSettings.PrintableArea
        $scale = [Math]::Min(100.0 / 96, [Math]::Min([double]$area.Width / $page.Size.Width, [double]$area.Height / $page.Size.Height))
        $width = $page.Size.Width * $scale
        $height = $page.Size.Height * $scale
        $rect = [System.Drawing.RectangleF]::new(($area.Width - $width) / 2, ($area.Height - $height) / 2, $width, $height)
        $eventArgs.Graphics.DrawImage($image, $rect)
        $state.Index++
        $eventArgs.HasMorePages = $state.Index -lt $pdf.PageCount
    } finally {
        if ($image) { $image.Dispose() }
        if ($inputStream) { $inputStream.Dispose() }
        $stream.Dispose()
        $page.Dispose()
    }
}

function Send-Document {
    $queue = $env:SC_DOCUMENT_QUEUE
    $printer = @(Get-Printer | Where-Object { $_.Name -eq $queue })
    if ($printer.Count -ne 1 -or
        $printer[0].DriverName -match 'GP[ -]*1224[ -]*T' -or
        $printer[0].PortName -in @('FILE:', 'PORTPROMPT:', 'NUL:', 'FAX:')) {
        throw 'The document printer is unavailable.'
    }

    $job = [System.Drawing.Printing.PrintDocument]::new()
    try {
        $job.PrinterSettings.PrinterName = $queue
        if (-not $job.PrinterSettings.IsValid -or $job.PrinterSettings.PrinterName -ne $queue) {
            throw 'Invalid printer.'
        }
        $job.PrinterSettings.PrintToFile = $false
        $job.PrinterSettings.Copies = 1
        $job.DocumentName = 'Service Center'
        $job.PrintController = [System.Drawing.Printing.StandardPrintController]::new()
        $job.DefaultPageSettings.Landscape = $false
        $buffer = [System.IO.MemoryStream]::new()
        $pdf = Read-DocumentPdf $buffer
        $state = @{ Index = 0 }
        $job.add_PrintPage({
            param($sender, $eventArgs)
            Write-DocumentPage $eventArgs $pdf $state
        })
        $job.Print()
        if ($state.Index -ne $pdf.PageCount) { throw 'Incomplete print job.' }
    } finally {
        $job.Dispose()
        if ($buffer) { $buffer.Dispose() }
    }
}
