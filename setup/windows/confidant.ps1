$ErrorActionPreference = 'Stop'

# Kept where only an elevated process can write, since the task runs it with the highest privileges
$directory = Join-Path $env:ProgramFiles 'confidant'
New-Item -ItemType Directory -Force $directory | Out-Null
if (Get-ScheduledTask -TaskName confidant -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName confidant }
Get-Process -Name confidant -ErrorAction SilentlyContinue | Stop-Process -Force -PassThru | Wait-Process
# Move-Item would keep the ACL of the directory this script was copied into, while a copy inherits the destination's
Copy-Item -Force "$PSScriptRoot\confidant.exe" $directory
Remove-Item "$PSScriptRoot\confidant.exe"
# VK_F13 (0x7C)
$action = New-ScheduledTaskAction -Execute (Join-Path $directory 'confidant.exe') -Argument '--linear --confine-key 124 --confine-modifier control'
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# SendInput cannot reach a window of a higher integrity level: https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
# ExecutionTimeLimit defaults to 72 hours and Priority to 7, a below-normal priority class: https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-priority
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 4
Register-ScheduledTask -Force -TaskName confidant -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
# An Interactive task runs only while the user is signed in, and the AtLogOn trigger starts it otherwise: https://learn.microsoft.com/en-us/windows/win32/taskschd/principal-logontype
if (Get-Process -Name explorer -ErrorAction SilentlyContinue) { Start-ScheduledTask -TaskName confidant }
