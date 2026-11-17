# Encerra os processos iniciados por scripts\demo.ps1.
$root = Split-Path -Parent $PSScriptRoot
$file = Join-Path $root 'evidencias\demo\pids.txt'
if (Test-Path $file) {
    foreach ($id in Get-Content $file) {
        try { Stop-Process -Id ([int]$id) -Force -ErrorAction Stop; Write-Host "encerrado pid $id" } catch {}
    }
    Remove-Item $file
} else {
    Write-Host 'Nenhum registro de demonstração em execução.'
}
