# Jerry fork: copy one file to the camera's SD card over USB MTP (camera USB Connection = MTP).
# Uses Windows' own MTP driver through the Shell, so no card reader and no Zadig driver is involved.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File mtp_copy.ps1 -Source <file> [-Folder ZVC] [-Device ILCE-7C] [-List]
param(
    [string]$Source = "",
    [string]$Folder = "ZVC",
    [string]$Device = "ILCE-7C",
    [switch]$List
)
$ErrorActionPreference = "Stop"
$sh = New-Object -ComObject Shell.Application
$pc = $sh.NameSpace(17)  # This PC

$cam = $pc.Items() | Where-Object { $_.Name -like "*$Device*" } | Select-Object -First 1
if (-not $cam) {
    Write-Output "[mtp] Camera '$Device' not found under This PC. Set camera MENU > USB Connection = MTP, plug in, unlock, retry."
    exit 3
}
Write-Output "[mtp] Found camera: $($cam.Name)"

# Storage = first folder under the device (e.g. "Memory Card" / "SD")
$storages = @($cam.GetFolder.Items() | Where-Object { $_.IsFolder })
if ($storages.Count -lt 1) {
    Write-Output "[mtp] Camera shows no storage. Is a card inserted?"
    exit 4
}
$store = $storages[0]
Write-Output "[mtp] Storage: $($store.Name)"
$root = $store.GetFolder

if ($List) {
    $root.Items() | ForEach-Object { "  {0}{1}" -f $_.Name, $(if ($_.IsFolder) { "\" } else { "" }) }
    $z = $root.Items() | Where-Object { $_.Name -eq $Folder } | Select-Object -First 1
    if ($z) { Write-Output "[mtp] $Folder\:"; $z.GetFolder.Items() | ForEach-Object { "  {0}  {1}" -f $_.Name, $_.Size } }
    exit 0
}

if (-not (Test-Path -LiteralPath $Source)) { Write-Output "[mtp] Source not found: $Source"; exit 2 }
$src = Get-Item -LiteralPath $Source
$name = $src.Name

$zvcItem = $root.Items() | Where-Object { $_.Name -eq $Folder } | Select-Object -First 1
if (-not $zvcItem) {
    Write-Output "[mtp] Creating $Folder folder on the card..."
    $root.NewFolder($Folder)
    for ($i = 0; $i -lt 20 -and -not $zvcItem; $i++) {
        Start-Sleep -Milliseconds 500
        $zvcItem = $root.Items() | Where-Object { $_.Name -eq $Folder } | Select-Object -First 1
    }
    if (-not $zvcItem) { Write-Output "[mtp] Could not create $Folder (camera may refuse writes over MTP)."; exit 5 }
}
$zvc = $zvcItem.GetFolder

$old = $zvc.Items() | Where-Object { $_.Name -eq $name } | Select-Object -First 1
if ($old) { Write-Output "[mtp] $name already exists; Windows may ask to Replace. Choose Replace." }

# CopyHere is asynchronous on MTP: start it, then wait for the file to appear with the right size.
$zvc.CopyHere($src.FullName, 16)
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Milliseconds 500
    $it = $zvc.Items() | Where-Object { $_.Name -eq $name } | Select-Object -First 1
    if ($it -and [int64]$it.Size -eq $src.Length) { $ok = $true; break }
}
if (-not $ok) { Write-Output "[mtp] Copy did not finish or size differs (camera may refuse writes over MTP)."; exit 6 }
Write-Output "[mtp] Copied $name to $($store.Name)\$Folder ($($src.Length) bytes)."
exit 0
