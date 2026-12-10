param(
  # The compiler and headers the Windows jobs of .github/workflows/20_taurin.yaml build the CUDA build of taurin with
  [switch]$Toolkit,
  [switch]$AddToPath
)

$ErrorActionPreference = 'Stop'
$CudaVersion = '13.5'

$cuda = Join-Path $env:ProgramFiles "NVIDIA GPU Computing Toolkit\CUDA\v$CudaVersion"
# The libraries the CUDA build of taurin links
$components = 'cudart', 'cublas', 'curand', 'nvrtc'
$probe = 'bin\x64\cudart64_13.dll'
if ($Toolkit) {
  $components += 'nvcc', 'crt', 'nvvm', 'cccl', 'cublas_dev', 'curand_dev', 'nvrtc_dev', 'visual_studio_integration'
  $probe = 'bin\nvcc.exe'
}
if (-not (Test-Path -Path (Join-Path $cuda $probe))) {
  $package = Join-Path $env:TEMP "cuda_$($CudaVersion).0_windows_x86_64_network.exe"
  curl.exe -fsSL --retry 5 --retry-all-errors -o $package "https://developer.download.nvidia.com/compute/cuda/$CudaVersion.0/network_installers/cuda_$($CudaVersion).0_windows_x86_64_network.exe"
  # https://docs.nvidia.com/cuda/cuda-installation-guide-microsoft-windows/index.html
  $process = Start-Process -FilePath $package -ArgumentList (@('-s') + ($components | ForEach-Object { "$($_)_$CudaVersion" })) -Wait -PassThru
  Remove-Item $package
  if ($process.ExitCode -ne 0) {
    throw "CUDA installer exited with $($process.ExitCode)"
  }
}
if ($AddToPath) {
  # https://learn.microsoft.com/en-us/windows/win32/dlls/dynamic-link-library-search-order
  $environment = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
  # [Environment]::SetEnvironmentVariable writes REG_SZ, which would leave the %SystemRoot% entries of Path expanded for good
  $value = (Get-Item -Path $environment).GetValue('Path', '', 'DoNotExpandEnvironmentNames')
  if (($value -split ';') -notcontains (Join-Path $cuda 'bin\x64')) {
    Set-ItemProperty -Path $environment -Name Path -Type ExpandString -Value "$value;$(Join-Path $cuda 'bin\x64')"
  }
}
