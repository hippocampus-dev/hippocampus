---
paths:
  - "setup/hyperv-host/setup.ps1"
  - "setup/hyperv-host/wsl.sh"
  - "files/usr/local/bin/setup-hyperv-host.sh"
---

* Read the Windows SSH targets from `HYPERV_WORKERS` in `files/usr/local/lib/hyperv-host/lib.sh` and suggest `scp setup/hyperv-host/setup.ps1 setup/hyperv-host/wsl.sh <scripts> <target>: && ssh -t <target> 'chcp 65001 >NUL && powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1' && ssh <target> 'chcp 65001 >NUL && powershell -NoProfile -NonInteractive -Command "Remove-Item setup.ps1, wsl.sh, <script names>"'` for each target, replacing `<target>` with its registered value and `<scripts>` with every `setup/windows/` script the `& "$PSScriptRoot\..."` lines of `setup/hyperv-host/setup.ps1` call, after changing `setup/hyperv-host/setup.ps1`, `setup/hyperv-host/wsl.sh` or a `setup/windows/` script it calls, all of which `setup.ps1` runs from its own directory, as `.claude/rules/files.md`'s `## Workflow` does with its `Suggest to user` column, rather than running it - the script stops at `Read-Host -AsSecureString` for a password only the user may type, and only a host that already ran it once from the console takes it this way, since the script is what installs the OpenSSH server
* Suggest running `setup-hyperv-host.sh` rather than running it after changing `files/usr/local/bin/setup-hyperv-host.sh` or a `setup/windows/` script it sends over `scp` - the host keeps the copy the last run sent, so an edit reaches it only once the script runs again
* Follow the shared Windows provisioning rules in `.claude/rules/setup/windows.md` when changing anything shared with the dual-boot Windows setup in `setup/hyperv-host/setup.ps1` or `files/usr/local/bin/setup-hyperv-host.sh`
