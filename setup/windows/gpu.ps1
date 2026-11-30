$ErrorActionPreference = 'Stop'

# https://pci-ids.ucw.cz/v2.2/pci.ids
$vendors = Get-CimInstance Win32_VideoController | Where-Object { $_.PNPDeviceID -like 'PCI\VEN_*' -and $_.Name -ne 'AMD Radeon(TM) Graphics' } | ForEach-Object { $_.PNPDeviceID.Substring(8, 4) } | Sort-Object -Unique
$nvidia = $vendors -contains '10DE'
if ($nvidia -eq ($vendors -contains '1002')) {
  throw "Expected either an NVIDIA or an AMD GPU, found PCI vendors: $($vendors -join ', ')"
}
$nvidia
