# Radar de Preço · reserva local (plano D)
# Roda no PC o mesmo que o GitHub Actions faz: preços → poda → vitrine → push.
# Use só se o Actions falhar. Precisa de: Git, Python 3 e o arquivo .env na raiz do repositório
# com ML_CLIENT_ID=... e ML_CLIENT_SECRET=... (o .env nunca sobe para o GitHub).
param([switch]$Descobrir)
$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz
$log = Join-Path $PSScriptRoot "ultimo-log.txt"
Start-Transcript -Path $log -Force | Out-Null
try {
    if (-not (Test-Path ".env")) { throw "Falta o arquivo .env em $raiz (ML_CLIENT_ID e ML_CLIENT_SECRET)." }
    Get-Content ".env" | Where-Object { $_ -match '^\s*([A-Z_]+)\s*=\s*(.+)\s*$' } | ForEach-Object {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim('"'), "Process")
    }
    git pull --rebase -X theirs origin main
    if ($Descobrir) { $env:MODO = "diario"; $env:POR_DIA = "20"; $env:PRAZO_MIN = "20"; python scripts/descobrir_produtos.py }
    python scripts/atualizar_precos.py
    python scripts/podar_catalogo.py
    python scripts/montar_vitrine.py
    git add data/
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit -m "dados: preços (reserva local) $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
        git pull --rebase -X theirs origin main
        git push
    } else { Write-Host "Nada mudou." }
} finally { Stop-Transcript | Out-Null }
