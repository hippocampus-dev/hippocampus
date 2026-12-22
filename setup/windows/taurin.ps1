param([switch]$Cuda)

$ErrorActionPreference = 'Stop'

Get-Process -Name taurin -ErrorAction SilentlyContinue | Stop-Process -Force -PassThru | Wait-Process
# The NSIS bundle installs per user under %LOCALAPPDATA%\taurin, and /S runs it without a window: https://v2.tauri.app/distribute/windows-installer/
$installer = if ($Cuda) { 'taurin-cuda-setup.exe' } else { 'taurin-setup.exe' }
$process = Start-Process -FilePath "$PSScriptRoot\$installer" -ArgumentList '/S' -Wait -PassThru
if ($process.ExitCode -ne 0) {
  throw "taurin installer exited with $($process.ExitCode)"
}
Remove-Item "$PSScriptRoot\taurin-*setup.exe"
# A process started over SSH has no desktop, so the task starts it in the signed-in session instead; the Auto Start setting covers sign-in
# The task also keeps taurin from inheriting the integrity level of the elevated session that runs this script
$action = New-ScheduledTaskAction -Execute (Join-Path $env:LOCALAPPDATA 'taurin\taurin.exe')
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 4
Register-ScheduledTask -Force -TaskName taurin -Action $action -Principal $principal -Settings $settings | Out-Null
if (Get-Process -Name explorer -ErrorAction SilentlyContinue) { Start-ScheduledTask -TaskName taurin }
