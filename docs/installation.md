# Installation

<!-- TOC -->
* [Installation](#installation)
  * [UEFI](#uefi)
  * [Windows](#windows)
  * [Arch Linux](#arch-linux)
    * [Pinned packages](#pinned-packages)
    * [mozc](#mozc)
    * [Wireshark](#wireshark)
    * [Google Chrome](#google-chrome)
    * [Android Studio](#android-studio)
    * [IntelliJ](#intellij)
    * [ChatGPT](#chatgpt)
    * [Guacamole](#guacamole)
    * [How to set up a VM for Windows 11](#how-to-set-up-a-vm-for-windows-11)
  * [Hyper-V worker host](#hyper-v-worker-host)
  * [Steam Frame](#steam-frame)
<!-- TOC -->

## UEFI

1. AI Tweaker | Precision Boost Overdrive | Precision Boost Overdrive | AMD ECO Mode
2. AI Tweaker | Ai Overclock Tuner | DOCP I
3. Advanced | Onboard Devices Configuration | LED lighting | Stealth Mode
4. Advanced | APM Configuration | Power On By PCI-E | Enabled
5. Tweak FAN settings to Silent
6. Tweak Boot Option Priorities to prioritize Linux

## Windows

1. Install Windows(Disk: 200GB)
2. Install drivers from disk
3. Disable Fast Startup at control panel
4. IME
5. Keyrepeat
6. After setting up Arch Linux, run `setup-windows.sh` there with `gh` logged in, which downloads the release `~/.tool-versions` names, the latest one for `latest`, and places the `setup/windows/*.ps1` scripts with confidant, the taurin installers and `extension/` at HEAD in `C:\hippocampus\`
7. Boot Windows, run `powershell -ExecutionPolicy Bypass -File C:\hippocampus\setup.ps1` at an elevated PowerShell, which installs the GPU driver, Steam, Google Chrome and taurin, places `extension/` under `%USERPROFILE%\hippocampus\extension`, turns off hibernation, sleep and Smart App Control, and runs confidant at sign-in with the highest privileges, then restart and run it again whenever it prints `Restart Windows and run this script again`, and again after each `setup-windows.sh` to update confidant and taurin; load `%USERPROFILE%\hippocampus\extension` with `Load unpacked` in Chrome and select the same directory with `Select Extension Directory` in its options page, which lets it update itself

## Arch Linux

```sh
$ iwctl station "$WIRELESS_NIC" connect "$SSID" --passphrase "$PASSWORD"
$ gdisk /dev/nvme0n1
# Use the rest of the disk for LVM
$ LVM_PARTITION=/dev/nvme0n1p5
$ pvcreate $LVM_PARTITION
$ vgcreate vg0 $LVM_PARTITION
$ lvcreate -L 1000G -T vg0/thinpool
$ lvcreate -V 2000G vg0/thinpool -n root
$ cryptsetup luksFormat -c aes-xts-plain64 -s 512 /dev/mapper/vg0-root
$ cryptsetup open /dev/mapper/vg0-root root
$ mkfs.btrfs /dev/mapper/root

$ mount -o compress=zstd,discard=async /dev/mapper/root /mnt
$ mkdir /mnt/boot
$ mount /dev/nvme0n1p1 /mnt/boot
$ pacman -Sy archlinux-keyring
$ pacstrap /mnt base base-devel
$ genfstab -U /mnt >> /mnt/etc/fstab
$ lvcreate -L 100G vg0 -n swap
$ mkswap /dev/vg0/swap
$ echo "/dev/vg0/swap none swap defaults 0 0" >> /mnt/etc/fstab
$ lvcreate -V 100G vg0/thinpool -n nfs
$ mkfs.xfs /dev/vg0/nfs
$ echo "/dev/vg0/nfs /srv/nfs xfs defaults 0 0" >> /mnt/etc/fstab
$ arch-chroot /mnt

$ pacman -S vim linux amd-ucode linux-firmware mkinitcpio lvm2 iwd nvidia-open git btrfs-progs
$ ln -sf /usr/share/zoneinfo/Asia/Tokyo /etc/localtime
$ hwclock --systohc --utc
$ vim /etc/locale.gen # comment out en_US.UTF-8,ja_JP.UTF-8
$ locale-gen
$ echo LANG=en_US.UTF-8 > /etc/locale.conf
$ echo arch > /etc/hostname
$ dd bs=512 count=4 if=/dev/urandom of=/etc/luks_keyfile
$ chmod 400 /etc/luks_keyfile
$ cryptsetup luksAddKey /dev/mapper/vg0-root /etc/luks_keyfile
$ vim /etc/lvm/lvm.conf # add `--auto-repair` to `thin_check_options`, uncomment `thin_pool_autoextend_threshold = 70`, `thin_pool_autoextend_percent = 20`, uncomment `issue_discards = 1`
$ vim /etc/mkinitcpio.conf # add lvm2, encrypt and resume to HOOKS before filesystems, rename to udev from systemd, remove sd-console, remove kms from HOOKS, add /etc/luks_keyfile to FILES
$ vim /etc/mkinitcpio.d/linux.preset # remove `fallback` from `PRESETS`
$ vim /etc/pacman.conf # uncomment `core-testing`, `extra-testing`, `multilib-testing`, `multilib`
$ mkinitcpio -p linux
$ passwd

$ bootctl --path=/boot install
$ bootctl update
$ vim /boot/loader/loader.conf
timeout 10
default arch
$ vim /boot/loader/entries/arch.conf
title arch
linux /vmlinuz-linux
initrd /amd-ucode.img
initrd /initramfs-linux.img
options cryptdevice=/dev/mapper/vg0-root:root:allow-discards cryptkey=rootfs:/etc/luks_keyfile resume=/dev/vg0/swap root=/dev/mapper/root rw lsm=capability,landlock,lockdown,yama,bpf,apparmor

$ git clone --recursive https://github.com/hippocampus-dev/hippocampus /opt/hippocampus
$ exit
$ reboot

$ cd /opt/hippocampus
$ bash setup.sh
```

### Pinned packages

`setup/arch/install-packages.sh` skips any installed package matching `IgnorePkg` in `/etc/pacman.conf`, so a version held with `downgrade --ignore always` survives a re-run.
`downgrade --unignore` removes that `IgnorePkg` entry so the next run upgrades the package again.

### mozc

1. Open `fcitx5-configtool`
2. Uncheck `Addons | Mozc | Configure | Configuration Tool | Configure | Suggest | Use input history`

### Wireshark

1. `Edit | Preferences | Appearance | Protocols | TLS | (Pre)-Master-Secret log filename` to `/tmp/sslkey.log`

### Google Chrome

1. Login
2. Tweak `Font size`
3. Install `extension`

### Android Studio

1. Open SDK Manager (`Tools` → `SDK Manager`)
2. Select `SDK Tools` tab
3. Check `NDK (Side by side)`
4. Click `Apply`

### IntelliJ

1. Login
2. Install Plugins
3. Change `Keymap` to `Mine`
4. Change `Appearance & Behavior | Appearance | Zoom` to `150%`
5. Change `Tools | Terminal | Terminal Engine` to `Reworked 2025`
9. Change `Tools | AI Assistant | Features | Natural Language | Receive AI Assistant chat responses in a custom language` to `Japanese`
10. Check `Tools | AI Assistant | Features | Database Permissions for MCP Tools | Read database schemas`
11. Setup `Tools | AI Assistant | Providers & API Keys | Third-party AI providers` to `https://ollama.127.0.0.1.nip.io`
12. Download `Editor | General | Inline Completion | Enable local Full Line completion suggestions`
17. Change `Editor | General | On Save | Remove trailing spaces on` to `All lines`
18. Uncheck `Editor | General | On Save | Keep trailing spaces on caret line`
19. Check `Editor | General | On Save | Remove trailing blank lines at the end of saved files`
20. Check `Editor | General | On Save | Ensure every saved file ends with a line break`
21. Change `Editor | General | Soft Wraps | Soft-wraps these files` to `*`
22. Check `Editor | General | Appearance | Show whitespaces`
14. Check `Editor | General | Code Completion | Display Suggestions For | All others`
15. Change `Editor | General | Code Completion | Behavior | Completion policy` to `Creative`
16. Check `Editor | General | Code Completion | Behavior | Synchronize inline and popup completions`
24. Change `Editor | Font | Size` to `14.0`
26. Change `Editor | Code Style | Python | Tabs and Indents | Continuation Indent` to `4`
27. Uncheck `Editor | Code Style | Python | Other | Use continuation indent for | Method declaration parameters`
28. Setup `Tools | Actions on Save | Reformat code` on `Go`, `Rust`
29. Setup `Tools | Actions on Save | Optimize imports` on `Go`, `Rust`
30. Setup `Languages & Framework | Go | GOROOT`
31. Change `Languages & Framework | Rust | External Linters | External linter` to `Clippy`
32. Add `/opt/hippocampus/.idea/crd/crd.yaml` to `Languages & Framework | Kubernetes`
33. Setup `Project Structure | Platform Settings | SDKs | Add Python SDK from disk | Virtualenv Environment | Existing environment` on `.venv/bin/python`
34. Add `target`, `.venv`, `.gradle`, `proto` to `Editor | File Types | Ignore files and folders`
35. Change `Help | Change Memory Settings | Max Heap Size` to `4096`

### ChatGPT

1. Login
2. Change `Voice` to `Himari`

### Guacamole

1. Open `https://guacamole.kaidotio.dev/guacamole/`, sign in to Cloudflare Access and then GitHub, and log in as `guacadmin` with the password `guacadmin`
2. Open `guacadmin | Settings | Connections | New Connection`, set `Name` to `xrdp`, `Protocol` to `RDP`, `Parameters | Network | Hostname` to `host.docker.internal` and `Parameters | Network | Port` to `3389`, check `Parameters | Authentication | Ignore server certificate`, and click `Save`
3. Open `guacadmin | Settings | Connections | New Connection`, set `Name` to `x11vnc`, `Protocol` to `VNC`, `Parameters | Network | Hostname` to `host.docker.internal`, `Parameters | Network | Port` to `5900` and `Parameters | Authentication | Password` to the content of `~/.secrets/X11VNC_PASSWORD`, and click `Save`

### How to set up a VM for Windows 11

1. Open virt-manager
2. Create a new VM
3. Select "Local install media (ISO image or CD-ROM)"
4. Select the ISO image
5. Memory: 32768, CPUs: 32, Disk: 200GiB
6. Select "Customize configuration before install"
7. CPU host-passthrough
8. Socket: 1, Cores: 16, Threads: 2
9. Begin Installation
10. Select Windows11 Pro
11. Press Shift+F10 to solve "This PC can't run Windows 11."
12. Enter `regedit`
13. Go to `HKEY_LOCAL_MACHINE\SYSTEM\Setup`
14. Create a new key named `LabConfig`
15. Create a new DWORD (32-bit) Value named `BypassTPMCheck` in `LabConfig`
16. Set the value to `1`
17. Create a new DWORD (32-bit) Value named `BypassSecureBootCheck` in `LabConfig`
18. Set the value to `1`
19. Create a new DWORD (32-bit) Value named `BypassRAMCheck` in `LabConfig`
20. Set the value to `1`
21. Back to the previous page
22. Resume the installation
23. Press Shift+F10 to bypass the network connection
24. Type `OOBE\BYPASSNRO`
25. Shutdown the VM

After the installation, tweak the VM settings.

1. Open virt-manager
2. Enable XML Editing
3. Select the VM
4. Rename the computer name to `win11_passthrough`
5. Select "Add Hardware"
6. Add PCI Host Device
7. Add USB Host Device
8. Change Video QXL to None
9. Add `<feature policy="disable" name="hypervisor"/>`, `<feature policy="require" name="topoext"/>` to CPU section

Then, follow the steps below.

1. Install Google Chrome
2. Install nvidia driver
3. Install Docker Desktop
4. Set Google Chrome as the default browser
5. Enable Ctrl+Space for IME
6. Disable UAC
7. Decrease key repeat
8. Tweak Taskbar and Desktop
9. Disable Fast Startup
10. `powercfg /H off` at PowerShell
11. Set Windows Terminal as the default terminal
12. Reboot
13. `wsl --install` at PowerShell
14. `generateResolvConf = false`, `generateHosts = false` to `/etc/wsl.conf`

## Hyper-V worker host

1. Install Windows 11 Pro
2. Download `setup/hyperv-host/setup.ps1`, `setup/hyperv-host/wsl.sh` and the `gpu.ps1`, `gpu-driver.ps1`, `cuda.ps1`, `power.ps1` and `apps.ps1` it calls from `setup/windows/` on GitHub into the same directory and run `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -ComputerName hyperv-host` at an elevated PowerShell with the wired NIC named `イーサネット` in `Get-NetAdapter`, then restart and run it again each time it prints `Restart Windows and run this script again`, entering the Windows and Sunshine passwords when asked; choose a unique `ComputerName` for each host (or omit the parameter to keep its current name), supply `-SwitchName` on every run when its worker registration uses a virtual switch other than `External`, and run it again after upgrading Sunshine, whose installer recreates its firewall rules without the `LocalSubnet` restriction
3. Connect with Remote Desktop, run `VDD Control.exe` in `%LOCALAPPDATA%\Microsoft\WinGet\Packages\VirtualDrivers.Virtual-Display-Driver_Microsoft.Winget.Source_8wekyb3d8bbwe` as administrator and click Install Driver, since the `VDD Control` alias winget adds cannot find the driver files (https://github.com/VirtualDrivers/Virtual-Display-Driver/issues/529)
4. Sign in to Steam in the same Remote Desktop session and install SteamVR from the library
5. Register one row per Windows host in `HYPERV_WORKERS` in `/usr/local/lib/hyperv-host/lib.sh` in the format its comment gives, using a unique worker hostname for each VM and the Windows hostname chosen above, with a teleput edge only for a host sharing the keyboard and mouse, on an edge `teleput-server.service` enables and no other row takes, and add `<Windows hostname>.local:9182` labelled `node: <Windows hostname>` to the `windows-exporter` job in `docker-compose/volumes/prometheus.yaml`
6. Run `setup-hyperv-host.sh <node>` on the Arch Linux host with `gh` logged in and `GITHUB_TOKEN` declared, which logs the Windows host's `gh` in with that token so the `self-hosted, local, Windows` Actions runners `setup.ps1` starts at boot can register on `hippocampus-dev/hippocampus`, downloads the release `~/.tool-versions` names, the latest one for `latest`, pairs teleput over SSH on the registered edge when one is assigned, runs it at sign-in with the highest privileges, installs confidant and runs it at sign-in with the highest privileges, installs taurin and starts it in the signed-in session, places `extension/` at HEAD of `/opt/hippocampus` under `%USERPROFILE%\hippocampus\extension`, and creates the Hyper-V worker with `minikube-add-hyperv-worker.sh` unless its node already exists; omit the node to set up every registered host, or supply its Windows SSH target instead; then load `%USERPROFILE%\hippocampus\extension` with `Load unpacked` in Chrome over Remote Desktop and select the same directory with `Select Extension Directory` in its options page, which lets it update itself
7. Run `setup-hyperv-host-wsl.sh <node>` on the Arch Linux host after `bin/decrypt.sh` to start ComfyUI in that host's WSL2 distribution, built on CUDA for an NVIDIA GPU and on ROCm for an AMD GPU, with ComfyUI serving autocomfy on the Arch Linux host, and again whenever its compose definition changes; omit the node to deploy to every registered host carrying `hippocampus-compose.service`
8. Wake one Windows host with `minikube-wake-worker.sh <node>` when it is off; the `Start` under `hyperv-host` in the openbox root menu selects the existing `hyperv-worker` node
9. Run `hyperv-host.sh <mode> <node>` on the Arch Linux host with one of the modes below, `off` before playing on that Windows host and `on` afterwards; omit the node to operate on every registered host, or supply its Windows SSH target instead, where `off`, `stop` and `shutdown` first relocate every pod there annotated with `relocatable-volume-controller.kaidotio.github.io/volumes` to the minikube node while its node is Ready, copying its volumes under `relocatable-volume-controller.kaidotio.github.io/method: transfer` and discarding them otherwise, and give up, leaving the VM running, when that does not finish within 20 minutes, and `minikube-worker.timer` checks every 15 seconds for such pods on the minikube node and relocates them back to the VM once its node is uncordoned and Ready, however the Windows host was woken

   | Mode | openbox root menu | What it does | The VM and the WSL2 services of step 7 at the next boot |
   |------|-------------------|--------------|---------------------------------------------------------|
   | `off` | `Off` under `hyperv-host` | Drains the VM and stops it and the WSL2 services of step 7 | Stay stopped |
   | `on` | `On` under `hyperv-host` | Starts both and uncordons the VM's node | Start |
   | `stop` | `Stop VM` under `hyperv-host` | Drains the VM and stops it and the WSL2 services of step 7, leaving Windows running | Unchanged |
   | `start` | `Start VM` under `hyperv-host` | Waits for Windows and WSL SSH, then starts both where automatic startup is enabled and uncordons the VM's node | Unchanged |
   | `shutdown` | `Shutdown` under `hyperv-host`, or `Poweroff All`, which first waits up to an hour for no `local` Actions runner to be busy, giving up otherwise, and then powers off the Arch Linux host if the shutdown succeeds | Drains the VM, shuts down the Windows host and uncordons the VM's node once it is NotReady | Start unless `off` stopped them |

   `minikube-stop.sh` calls `stop` for every registered worker whose node is Ready, before stopping minikube.
   `minikube-start.sh` calls `start` for every registered worker after waking workers, so that VMs stopped while Windows stayed running start again without overriding `off`.
   `hyperv-host.sh` runs host operations independently, waits for every selected host and returns a failure if any host operation fails.
   The openbox `On`, `Off`, `Start VM`, `Stop VM` and `Shutdown` under `hyperv-host` and `Poweroff All` select only `hyperv-worker`.

## Steam Frame

1. Switch to desktop mode, set a password for `steamos` with `passwd` in Konsole and start `sshd`
2. Run `setup-steam-frame.sh` on the Arch Linux host with `gh` logged in, which downloads teleput from the release `~/.tool-versions` names, the latest one for `latest`, and also pairs teleput on both machines over SSH so that neither asks to confirm the fingerprint
3. Log in to the desktop shown in the headset again so that it autostarts `teleput-client.sh`, and allow the RemoteDesktop dialog it raises the first time
