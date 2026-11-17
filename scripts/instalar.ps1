# Prepara o ambiente do M3 nesta máquina: ambiente virtual Python, dependências fixadas e interface web.
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
if (-not (Test-Path $py)) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $py) { throw 'Python 3.13 não encontrado. Instale com: winget install -e --id Python.Python.3.13 --scope user' }

if (-not (Test-Path '.venv\Scripts\python.exe')) {
    Write-Host '== Criando ambiente virtual .venv'
    & $py -m venv .venv
}
Write-Host '== Instalando dependências Python (versões do requirements.lock.txt)'
.\.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements.lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependências Python' }

& (Join-Path $PSScriptRoot 'build.ps1')
Write-Host ''
Write-Host 'Pronto. Demonstração:  powershell -ExecutionPolicy Bypass -File scripts\demo.ps1'
