<#
  Builds, packages, and installs the HouseTV Dog Frame onto a Samsung Tizen TV.
  Prereqs (one-time, see INSTALL.md):
    - Tizen Studio with the `tizen` and `sdb` CLIs on PATH
    - A Samsung certificate PROFILE created in Certificate Manager (author + distributor,
      distributor tied to your TV's DUID)
    - TV in Developer Mode with this PC's IP set as the host, on the same LAN

  Usage (from the tv-app folder):
    powershell -ExecutionPolicy Bypass -File .\scripts\build-tv-app.ps1 -TvIp 192.168.1.211 -CertProfile HouseTV
    # add -DogName "Rex" to caption every slide; omit to caption from filenames
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$TvIp,
  [Parameter(Mandatory=$true)][string]$CertProfile,
  [string]$DogName = ""
)
$ErrorActionPreference = 'Stop'
$App = Split-Path -Parent $PSScriptRoot      # the tv-app folder
Set-Location $App

foreach ($cli in 'tizen','sdb') {
  if (-not (Get-Command $cli -ErrorAction SilentlyContinue)) {
    throw "$cli not found on PATH. Install Tizen Studio and add its tools/ and tools/ide/bin to PATH. See INSTALL.md."
  }
}

Write-Host "1/5  Refreshing photo manifest..." -ForegroundColor Cyan
if ($DogName) { $env:DOG_NAME = $DogName }
node scripts/make-photo-manifest.js

Write-Host "2/5  Building web project..." -ForegroundColor Cyan
tizen build-web -- $App

Write-Host "3/5  Packaging signed .wgt (profile: $CertProfile)..." -ForegroundColor Cyan
$buildDir = Join-Path $App '.buildResult'
tizen package -t wgt -s $CertProfile -- $buildDir
$wgt = Get-ChildItem -Path $buildDir -Filter *.wgt | Select-Object -First 1
if (-not $wgt) { throw "No .wgt produced in $buildDir" }
Write-Host "    packaged: $($wgt.FullName)"

Write-Host "4/5  Connecting to TV at $TvIp..." -ForegroundColor Cyan
sdb disconnect $TvIp 2>$null | Out-Null
sdb connect $TvIp
$serial = (sdb devices | Select-String $TvIp | Select-Object -First 1) -replace '\s.*',''
if (-not $serial) { $serial = "$TvIp`:26101" }

Write-Host "5/5  Installing on TV ($serial)..." -ForegroundColor Cyan
tizen install -n $wgt.Name -t $serial -- $buildDir

Write-Host ""
Write-Host "Done. Launch it from the TV's Apps row, or run:" -ForegroundColor Green
Write-Host "    sdb -s $serial shell 0 was_execute HtvDogFrm1.HouseTVDogFrame" -ForegroundColor Green
