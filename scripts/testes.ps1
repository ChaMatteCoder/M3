# Executa a campanha automatizada (domínio, API, rede entre processos) e grava o relatório em evidencias\.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONIOENCODING = 'utf-8'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
New-Item -ItemType Directory -Force 'evidencias' | Out-Null
.\.venv\Scripts\python.exe -m pytest tests -v -W ignore::DeprecationWarning --junitxml "evidencias\testes-$stamp.xml" @args
$code = $LASTEXITCODE
.\.venv\Scripts\python.exe scripts\relatorio_testes.py "evidencias\testes-$stamp.xml" "evidencias\relatorio-testes-$stamp.md"
exit $code
