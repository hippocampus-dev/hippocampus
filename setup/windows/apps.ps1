$ErrorActionPreference = 'Stop'

foreach ($id in 'Valve.Steam', 'Google.Chrome') {
  winget install --id $id --exact --source winget --silent --accept-package-agreements --accept-source-agreements
}
