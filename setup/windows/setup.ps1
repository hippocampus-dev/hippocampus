#Requires -RunAsAdministrator

$ErrorActionPreference = 'Stop'
$Nvidia = & "$PSScriptRoot\gpu.ps1"
& "$PSScriptRoot\power.ps1"
if (& "$PSScriptRoot\gpu-driver.ps1" -Nvidia:$Nvidia) {
  'Restart Windows and run this script again'
  exit
}
if ($Nvidia) {
  & "$PSScriptRoot\cuda.ps1" -AddToPath
}
& "$PSScriptRoot\apps.ps1"

& "$PSScriptRoot\confidant.ps1"
& "$PSScriptRoot\taurin.ps1" -Cuda:$Nvidia
& "$PSScriptRoot\extension.ps1"
