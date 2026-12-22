param([switch]$Nvidia)

$ErrorActionPreference = 'Stop'
# The R620 branch that the CUDA version of cuda.ps1 needs, which the CUDA build of taurin is compiled with: https://docs.nvidia.com/cuda/cuda-toolkit-release-notes/index.html
$NvidiaDriverVersion = '621.24'
$RadeonDriverVersion = '26.10.1'
# https://www.amd.com/en/resources/support-articles/release-notes/RN-RAD-WIN-26-10-1.html
$RadeonDriverStoreVersion = '32.0.32015.7029'
$RadeonRdna2DriverStoreVersion = '32.0.21045.16010'

# The caller reads what this script outputs as whether Windows has to restart, so winget writes to the host instead
if ($Nvidia) {
  # nvidia-smi.exe prints "Failed to initialize NVML: Unknown Error" over OpenSSH
  $installed = (Get-CimInstance Win32_VideoController | Where-Object Name -like 'NVIDIA*').DriverVersion
  # https://www.nvidia.com/en-gb/drivers/drivers-faq/
  if (-not $installed -or [version](($installed -replace '\D', '') -replace '^\d*(\d{3})(\d{2})$', '$1.$2') -lt [version]$NvidiaDriverVersion) {
    winget install --id 7zip.7zip --exact --source winget --silent --accept-package-agreements --accept-source-agreements | Out-Host
    $package = Join-Path $env:TEMP "$NvidiaDriverVersion.exe"
    $directory = Join-Path $env:TEMP $NvidiaDriverVersion
    curl.exe -fsSL --retry 5 --retry-all-errors -o $package "https://us.download.nvidia.com/Windows/Quadro_Certified/$NvidiaDriverVersion/$NvidiaDriverVersion-quadro-rtx-desktop-notebook-win10-win11-64bit-international-dch-whql.exe"
    & "$env:ProgramFiles\7-Zip\7z.exe" x -y "-o$directory" $package | Out-Null
    # https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/windows.html
    $process = Start-Process -FilePath "$directory\setup.exe" -ArgumentList '-s', '-n', 'Display.Driver' -Wait -PassThru
    Remove-Item -Recurse $package, $directory
    if ($process.ExitCode -eq 1) {
      return $true
    }
    if ($process.ExitCode -ne 0) {
      throw "NVIDIA driver installer exited with $($process.ExitCode)"
    }
  }
} else {
  $controller = Get-CimInstance Win32_VideoController | Where-Object Name -like 'AMD Radeon RX*'
  $required = if ($controller.Name -match 'RX [56]\d{3}') { $RadeonRdna2DriverStoreVersion } else { $RadeonDriverStoreVersion }
  if (-not $controller -or [version]$controller.DriverVersion -lt [version]$required) {
    winget install --id 7zip.7zip --exact --source winget --silent --accept-package-agreements --accept-source-agreements | Out-Host
    $package = Join-Path $env:TEMP "$RadeonDriverVersion.exe"
    $directory = Join-Path $env:TEMP $RadeonDriverVersion
    # drivers.amd.com redirects a request without this Referer away from the file
    curl.exe -fsSL --retry 5 --retry-all-errors -H 'Referer: https://www.amd.com/' -o $package "https://drivers.amd.com/drivers/whql-amd-software-adrenalin-edition-$RadeonDriverVersion-win11-c.exe"
    & "$env:ProgramFiles\7-Zip\7z.exe" x -y "-o$directory" $package | Out-Null
    # https://drivers.amd.com/relnotes/command-line-installation.pdf
    $process = Start-Process -FilePath "$directory\Bin64\ATISetup.exe" -ArgumentList '-INSTALL', '-OUTPUT', 'screen' -NoNewWindow -Wait -PassThru
    Remove-Item -Recurse $package, $directory
    if ($process.ExitCode -ne 0) {
      throw "AMD driver installer exited with $($process.ExitCode)"
    }
  }
}
$false
