$ErrorActionPreference = 'Stop'

powercfg.exe /hibernate off
powercfg.exe /change standby-timeout-ac 0
powercfg.exe /change monitor-timeout-ac 0
# Smart App Control blocks the unsigned teleput, confidant and taurin that the setup scripts install: https://support.microsoft.com/en-us/topic/what-is-smart-app-control-285ea03d-fa88-4d56-882e-6698afdb7003
# https://learn.microsoft.com/en-us/windows/security/application-security/application-control/app-control-for-business/appcontrol
if ((Get-ItemProperty -Path HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy).VerifiedAndReputablePolicyState -ne 0) {
  Set-ItemProperty -Path HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy -Name VerifiedAndReputablePolicyState -Value 0
  CiTool.exe -r | Out-Null
}
