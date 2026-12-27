<#
  Builds, signs and installs the Spyglass TV app (the loader that shows the game table
  served by the HouseTVs PC). Game changes do NOT need this: only edits under tv-spyglass/.
  Usage (from anywhere):
    powershell -ExecutionPolicy Bypass -File tv-spyglass\scripts\build-spyglass.ps1 -TvIp 192.168.1.211 -CertProfile CasperTV
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$TvIp,
  [Parameter(Mandatory=$true)][string]$CertProfile,
  [string]$TizenRoot = 'C:\tizen-studio',
  [string]$OutDir = 'C:\tizentmp-spyglass'
)
$ErrorActionPreference = 'Stop'
$App = Split-Path -Parent $PSScriptRoot
$env:Path = "$TizenRoot\tools;$TizenRoot\tools\ide\bin;" + $env:Path

# Clean folder with ONLY the app files (a reused folder nests the old wgt)
if (Test-Path $OutDir) { Remove-Item -Recurse -Force $OutDir -Confirm:$false }
New-Item -ItemType Directory -Force "$OutDir\js", "$OutDir\css" | Out-Null
Copy-Item "$App\config.xml", "$App\index.html", "$App\icon.png" $OutDir
Copy-Item "$App\js\*.js" "$OutDir\js"
Copy-Item "$App\css\*.css" "$OutDir\css"

Write-Host "Packaging (profile: $CertProfile)..." -ForegroundColor Cyan
tizen package -t wgt -s $CertProfile -- $OutDir
$wgt = Get-ChildItem $OutDir -Filter *.wgt | Select-Object -First 1
if (-not $wgt) { throw "No .wgt produced" }
Rename-Item $wgt.FullName 'Spyglass.wgt'

Write-Host "Installing on $TvIp..." -ForegroundColor Cyan
sdb connect $TvIp | Out-Null
tizen install -n Spyglass.wgt -s "$TvIp`:26101" -- $OutDir

Write-Host "Launch: sdb -s $TvIp`:26101 shell 0 was_execute HtvSpyg001.Spyglass" -ForegroundColor Green
