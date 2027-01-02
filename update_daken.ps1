# Cryto fork: external updater for daken.
# Started by the app after you press "Update now". It closes the app first, then
# downloads, checks and installs the new version, and restarts the app, so the
# update does not compete with a running app for CPU, disk and files.
# Nothing in the app folder is touched until the download has been verified.
param(
    [Parameter(Mandatory = $true)][string]$AppDir,
    [Parameter(Mandatory = $true)][string]$Exe,
    [Parameter(Mandatory = $true)][int]$ProcessId,
    [Parameter(Mandatory = $true)][string]$Url,
    [Parameter(Mandatory = $true)][string]$Tag,
    [string]$Digest = ''
)
$ErrorActionPreference = 'Stop'
$Log = Join-Path $AppDir 'update_install.log'
$Tmp = Join-Path $AppDir 'tmp'
$Zip = Join-Path $Tmp 'update.zip'
$Source = Join-Path $Tmp 'inf_daken_counter'

function Say($message) {
    $line = "{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $message
    Write-Host $line
    Add-Content -Path $Log -Value $line -Encoding UTF8
}

try {
    Set-Content -Path $Log -Value '' -Encoding UTF8
    Say "Updating to $Tag in $AppDir"

    # 1. Close the app first. Give it 30 s to close by itself, then end it.
    $app = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if ($app) {
        Say 'Waiting for daken to close...'
        if (-not $app.WaitForExit(30000)) {
            Say 'Daken did not close in 30 s; ending it.'
            Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
            $app.WaitForExit(10000) | Out-Null
        }
    }
    $exePath = Join-Path $AppDir $Exe
    Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exePath } | ForEach-Object {
        Say "Ending leftover process $($_.Id)"
        Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 1

    # 2. Download (curl.exe ships with Windows 10 and later and shows progress).
    if (Test-Path $Tmp) { Remove-Item -Recurse -Force $Tmp }
    New-Item -ItemType Directory -Path $Tmp | Out-Null
    Say 'Downloading...'
    & curl.exe -L --fail --retry 3 --retry-delay 2 -o $Zip $Url
    if ($LASTEXITCODE -ne 0) { throw "Download failed (curl exit code $LASTEXITCODE)." }

    # 3. Check the download against GitHub's SHA-256 when it gave one.
    if ($Digest -match '^sha256:(?<hash>[0-9a-fA-F]{64})$') {
        Say 'Checking SHA-256...'
        $actual = (Get-FileHash -Algorithm SHA256 -Path $Zip).Hash
        if ($actual -ne $Matches['hash']) { throw 'The downloaded file does not match GitHub''s SHA-256. Nothing was installed.' }
    } else {
        Say 'No SHA-256 from GitHub; skipping the check.'
    }

    # 4. Extract (tar.exe reads zip files and is much faster than Expand-Archive).
    Say 'Extracting...'
    & tar.exe -xf $Zip -C $Tmp
    if ($LASTEXITCODE -ne 0) { throw "Extract failed (tar exit code $LASTEXITCODE)." }
    foreach ($required in @($Exe, 'version.txt', 'lib')) {
        if (-not (Test-Path (Join-Path $Source $required))) { throw "The update is missing $required. Nothing was installed." }
    }
    $packaged = (Get-Content -Path (Join-Path $Source 'version.txt') -TotalCount 1).Trim().TrimStart('v', '.')
    $selected = $Tag.Trim().TrimStart('v', '.')
    if ($packaged -ne $selected) { throw "The update says version $packaged but the release is $selected. Nothing was installed." }

    # 5. Install. Same copy as before: everything except version.txt first, then version.txt last.
    Say 'Installing...'
    & robocopy.exe $Source $AppDir /E /COPY:DAT /IS /IT /R:5 /W:2 /XF version.txt /NFL /NDL /NP /LOG+:$Log
    if ($LASTEXITCODE -ge 8) { throw "Copying files failed (robocopy exit code $LASTEXITCODE). Close daken and run this again." }
    Copy-Item -Path (Join-Path $Source 'version.txt') -Destination (Join-Path $AppDir 'version.txt') -Force
    Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue

    # 6. Restart.
    Say "Updated to $selected. Starting daken..."
    Start-Process -FilePath $exePath -WorkingDirectory $AppDir
}
catch {
    Say "UPDATE FAILED: $($_.Exception.Message)"
    Write-Host ''
    Write-Host 'The update did not finish. Details are in update_install.log.'
    Write-Host 'Your settings and play history were not changed.'
    Read-Host 'Press Enter to close'
    exit 1
}
