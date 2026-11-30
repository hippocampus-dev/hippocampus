---
paths:
  - "setup/windows/*.ps1"
  - "files/usr/local/bin/setup-windows.sh"
---

* Suggest running `setup-windows.sh` on the Arch Linux host and then `powershell -ExecutionPolicy Bypass -File C:\hippocampus\setup.ps1` at an elevated PowerShell after booting Windows, after changing `setup/windows/*.ps1` or `files/usr/local/bin/setup-windows.sh`, rather than running either, and what `.claude/rules/setup/hyperv-host.md` suggests for its caller as well after changing a script other than `setup/windows/setup.ps1` - `setup-windows.sh` copies the scripts onto the Windows partition rather than linking them, so an edit reaches `C:\hippocampus\` only once it runs again, and `setup.ps1` runs only on the Windows that dual-boots with this host
* Put any provisioning both Windows hosts run in a script of its own under `setup/windows/` that reads its inputs from `$PSScriptRoot`, and call it from `setup/windows/setup.ps1` and from `setup/hyperv-host/setup.ps1` or `files/usr/local/bin/setup-hyperv-host.sh`, rather than writing it into each - the callers stay separate because the dual-boot host has no SSH from Arch Linux while the Hyper-V host splits OS bootstrap from SSH app deployment, and a copy in each drifts apart without anything reporting it
