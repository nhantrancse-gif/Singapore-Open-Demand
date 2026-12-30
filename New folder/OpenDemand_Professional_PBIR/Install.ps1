param([string]$ProjectPath)
$ErrorActionPreference = 'Stop'
try {
    $patchPages = Join-Path $PSScriptRoot 'definition\pages'
    $manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'manifest.json') -Raw | ConvertFrom-Json
    if (-not (Test-Path -LiteralPath (Join-Path $patchPages 'pages.json'))) {
        throw 'Upgrade pages are missing. Extract the entire ZIP before running this script.'
    }
    if ([string]::IsNullOrWhiteSpace($ProjectPath)) {
        Write-Host 'Open the original PBIX, choose File > Save As > Power BI Project (.pbip), and close Power BI Desktop.' -ForegroundColor Cyan
        $ProjectPath = Read-Host 'Paste the path of the .pbip file or its .Report folder'
    }
    $ProjectPath = $ProjectPath.Trim().Trim('"')
    $item = Get-Item -LiteralPath $ProjectPath
    if ($item.PSIsContainer) {
        $reportFolder = $item.FullName
    }
    elseif ($item.Extension -ieq '.pbip') {
        $projectJson = Get-Content -LiteralPath $item.FullName -Raw | ConvertFrom-Json
        $artifacts = @($projectJson.artifacts | Where-Object { $_.report -and $_.report.path })
        if ($artifacts.Count -ne 1) { throw 'Expected exactly one report artifact in the PBIP. Select its .Report folder instead.' }
        $reportFolder = [IO.Path]::GetFullPath((Join-Path $item.DirectoryName $artifacts[0].report.path))
    } else { throw 'Select a .pbip or .Report directory, not a PBIX. The PBIX is not modified directly.' }
    $definition = Join-Path $reportFolder 'definition'
    $existingPages = Join-Path $definition 'pages'
    $existingPagesMeta = Join-Path $existingPages 'pages.json'
    if (-not (Test-Path -LiteralPath $existingPagesMeta)) {
        throw 'Enhanced report format (PBIR) is required. Enable Save reports using enhanced metadata format (PBIR) in Power BI Desktop and save as PBIP again.'
    }
    $existingMeta = Get-Content -LiteralPath $existingPagesMeta -Raw | ConvertFrom-Json
    $required = @($manifest.requiredSourcePages)
    foreach ($id in $required) {
        if ($existingMeta.pageOrder -notcontains $id) {
            throw 'This does not appear to be the original Open Demand report. No changes were made.'
        }
    }
    # Do not replace a project containing additional pages or a previously upgraded copy.
    if (@($existingMeta.pageOrder).Count -ne $required.Count) {
        throw 'The project has additional or previously upgraded pages. To protect your changes, apply this upgrade to a fresh Save As copy of the original report.'
    }
    $reportJson = Join-Path $definition 'report.json'
    if (-not (Test-Path -LiteralPath $reportJson)) { throw 'Report definition is missing.' }
    $reportText = Get-Content -LiteralPath $reportJson -Raw
    if ($reportText -notmatch 'Planning Window') {
        throw 'The original Planning Window filter was not found. No changes were made.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $reportFolder 'definition.pbir'))) {
        throw 'The existing model link (definition.pbir) was not found.'
    }
    Write-Host 'Target Report:' $reportFolder -ForegroundColor Cyan
    Write-Host 'The installer replaces the report PAGES ONLY. Report-level filters, SQL/data model, source PBIX, and model link remain untouched.'
    Write-Host 'A backup is retained outside the report folder.'
    $confirm = Read-Host 'Type APPLY to confirm'
    if ($confirm -cne 'APPLY') { Write-Host 'Cancelled. No changes were made.'; exit 0 }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    $backup = Join-Path (Split-Path $reportFolder -Parent) ("OpenDemand_Pages_Backup_" + $stamp)
    $stage = Join-Path (Split-Path $reportFolder -Parent) ("OpenDemand_Pages_Staged_" + $stamp)
    Copy-Item -LiteralPath $patchPages -Destination $stage -Recurse
    $stagedMeta = Get-Content -LiteralPath (Join-Path $stage 'pages.json') -Raw | ConvertFrom-Json
    foreach($id in $stagedMeta.pageOrder) {
        if (-not (Test-Path -LiteralPath (Join-Path $stage "$id\page.json"))) {
            Remove-Item -LiteralPath $stage -Recurse -Force
            throw "Missing page $id in staging. No changes were made."
        }
    }
    Move-Item -LiteralPath $existingPages -Destination $backup
    try {
        Move-Item -LiteralPath $stage -Destination $existingPages
    } catch {
        if (-not (Test-Path -LiteralPath $existingPages)) { Move-Item -LiteralPath $backup -Destination $existingPages }
        throw
    }
    Write-Host 'Upgrade applied. Open the PBIP in Power BI Desktop, check the result, then Save As PBIX if desired.' -ForegroundColor Green
    Write-Host 'Backup:' $backup
    Write-Host 'If you need to undo: close Power BI, replace its definition\pages folder with that backup.'
} catch {
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
