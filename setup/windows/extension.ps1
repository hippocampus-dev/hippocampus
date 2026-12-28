$ErrorActionPreference = 'Stop'

# The directory picker of extension/options.js refuses anything under %LOCALAPPDATA%: https://chromium.googlesource.com/chromium/src/+/refs/heads/main/chrome/browser/file_system_access/chrome_file_system_access_permission_context.cc
$directory = Join-Path $HOME 'hippocampus\extension'
New-Item -ItemType Directory -Force $directory | Out-Null
Expand-Archive -Force -Path "$PSScriptRoot\extension.zip" -DestinationPath $directory
Remove-Item "$PSScriptRoot\extension.zip"
