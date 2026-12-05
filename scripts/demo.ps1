# Demonstração local do M3 com todos os papéis externos SIMULADOS (cada um em processo separado).
#   powershell -ExecutionPolicy Bypass -File scripts\demo.ps1            sobe tudo e abre o navegador
#   powershell -ExecutionPolicy Bypass -File scripts\demo.ps1 -SemCep    sem o gerador CEP do M5
#   powershell -ExecutionPolicy Bypass -File scripts\demo.ps1 -M6TR06    chave Q1 num atuador no formato TR-06
#   powershell -ExecutionPolicy Bypass -File scripts\parar.ps1           encerra tudo
# Logs de cada processo: evidencias\demo\*.log
param(
    [switch]$SemCep,
    [switch]$SemNavegador,
    [switch]$M6TR06,
    [int]$Mus = 3,
    [double]$Hz = 20
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Ambiente não preparado: execute scripts\instalar.ps1' }
if (-not (Test-Path 'frontend\dist\index.html')) { Write-Warning 'Interface não compilada: execute scripts\build.ps1' }

$logs = Join-Path $root 'evidencias\demo'
New-Item -ItemType Directory -Force $logs | Out-Null
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$pids = @()

function Start-Role([string]$name, [string[]]$arguments) {
    $p = Start-Process -FilePath $py -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logs "$name.log") -RedirectStandardError (Join-Path $logs "$name.err.log")
    Write-Host ("  {0,-8} pid {1}" -f $name, $p.Id)
    return $p.Id
}

Write-Host '== Supervisório M3 (backend + interface)'
$backendArgs = @('-m', 'backend')
if ($M6TR06) { $backendArgs += @('--m6-tr06', 'g1-q-001=CH-01') }
$pids += Start-Role 'backend' $backendArgs
$ok = $false
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 250
    try { Invoke-WebRequest 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 2 | Out-Null; $ok = $true; break } catch {}
}
if (-not $ok) { Write-Warning "Backend não respondeu; veja $logs\backend.err.log" }

Write-Host '== Papéis externos simulados'
$m6Args = @('-m', 'simulators.m6_chaves')
$m2Args = @('-m', 'simulators.m2_protecao')
$m1Args = @('-m', 'simulators.m1_mu', '--mus', "$Mus", '--hz', "$Hz", '--seguir-chaves', '53016', '--silencioso')
if ($M6TR06) {
    $m6Args += @('--excluir', 'g1-q-001')
    $m2Args += @('--tr06-mu', 'g1-mu-001=MU-01')
    $m1Args += @('--seguir-tr06', '53026:g1-q-001')
    $pids += Start-Role 'm6tr06' @('-m', 'simulators.m6_tr06', '--id-chave', 'CH-01', '--id-mu', 'MU-01', '--broadcast')
}
$pids += Start-Role 'm6' $m6Args
$pids += Start-Role 'm4' @('-m', 'simulators.m4_consumidor', '--log', (Join-Path $logs 'm4_recebido.jsonl'))
$pids += Start-Role 'm2' $m2Args
Start-Sleep -Milliseconds 500
$pids += Start-Role 'm1' $m1Args
if (-not $SemCep) { $pids += Start-Role 'm5' @('-m', 'simulators.m5_cep') }

$pids | Set-Content -Encoding ascii (Join-Path $logs 'pids.txt')
Write-Host ''
Write-Host 'Interface: http://127.0.0.1:8000/   (encerrar: scripts\parar.ps1)'
Write-Host 'Sugestões: abrir/fechar chaves no unifilar; em Proteção, pickup_F51 = 25 A na g1-mu-003 -> TRIP 51 em ~1,5 s -> M6 abre Q3; FECHAR fica recusado até o FIM_EVENTO.'
if ($M6TR06) { Write-Host 'TR-06: Q1 é o atuador TR-06. pickup_F51 = 5 A na g1-mu-001 -> TRIP -> Q1 aberta e BLOQUEADA; corrente cai a 0 -> TRIP FIM libera.' }
if (-not $SemNavegador) { Start-Process 'http://127.0.0.1:8000/' }
