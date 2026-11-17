# Compila a interface web (frontend\dist), servida pelo próprio backend em http://127.0.0.1:8000/.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$node = Join-Path $env:LOCALAPPDATA 'Programs\nodejs'
if (Test-Path (Join-Path $node 'node.exe')) { $env:Path = "$node;$env:Path" }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw 'Node.js/npm não encontrado. Instale o Node.js LTS (winget install -e --id OpenJS.NodeJS.LTS).'
}
Push-Location (Join-Path $root 'frontend')
try {
    Write-Host '== Instalando dependências da interface (package-lock.json)'
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'npm ci falhou' }
    Write-Host '== Compilando a interface'
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'npm run build falhou' }
} finally {
    Pop-Location
}
