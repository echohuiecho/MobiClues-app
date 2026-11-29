<#
.SYNOPSIS
  Windows stand-in for the server Makefile.

.EXAMPLE
  ./scripts/server.ps1 setup     # uv sync, migrate, seed
  ./scripts/server.ps1 dev       # FastAPI on 0.0.0.0:8000 with reload
  ./scripts/server.ps1 openapi   # export contracts/openapi.yaml, then regenerate mobile types
#>
param(
  [Parameter(Position = 0)]
  [ValidateSet('setup', 'dev', 'migrate', 'seed', 'test', 'check', 'openapi', 'smoke', 'purge', 'verify-models')]
  [string]$Command = 'dev'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$server = Join-Path $root 'server'
$mobile = Join-Path $root 'mobile'

function Invoke-Uv {
  param([string[]]$UvArgs)
  & uv @UvArgs
  if ($LASTEXITCODE -ne 0) { throw "uv $($UvArgs -join ' ') failed with exit code $LASTEXITCODE" }
}

Push-Location $server
try {
  switch ($Command) {
    'setup' {
      if (-not (Test-Path '.env')) {
        Copy-Item '.env.example' '.env'
        Write-Host 'Created server/.env. Set MOBICLUES_JWT_SECRET, MOBICLUES_ADMIN_NAME and MOBICLUES_ADMIN_PASSWORD before seeding.'
      }
      # MLX (the "local" extra) needs Apple Silicon, so Windows skips it.
      Invoke-Uv @('sync')
      Invoke-Uv @('run', 'alembic', 'upgrade', 'head')
      Invoke-Uv @('run', 'python', '-m', 'scripts.seed')
    }
    'dev' { Invoke-Uv @('run', 'uvicorn', 'app.main:app', '--reload', '--host', '0.0.0.0', '--port', '8000') }
    'migrate' { Invoke-Uv @('run', 'alembic', 'upgrade', 'head') }
    'seed' { Invoke-Uv @('run', 'python', '-m', 'scripts.seed') }
    'test' { Invoke-Uv @('run', 'pytest') }
    'check' {
      # Same steps as `make check`: providers, ruff, mypy (strict), pytest. The config is restored afterwards.
      $config = 'config/default.toml'
      Copy-Item $config "$config.checkbak" -Force
      try {
        Invoke-Uv @('run', 'python', '-m', 'scripts.check_providers')
        Invoke-Uv @('run', 'ruff', 'check', 'app', 'tests')
        Invoke-Uv @('run', 'ruff', 'format', '--check', 'app', 'tests')
        Invoke-Uv @('run', 'mypy', 'app')
        Invoke-Uv @('run', 'pytest')
        # The same suite again, on Postgres through the Supabase Data API driver.
        Invoke-Uv @('run', 'pytest', '--data-api', '-p', 'no:warnings')
      }
      finally {
        Move-Item "$config.checkbak" $config -Force
      }
    }
    'openapi' {
      Invoke-Uv @('run', 'python', '-m', 'scripts.export_openapi')
      Push-Location $mobile
      try {
        npm run gen:api
        if ($LASTEXITCODE -ne 0) { throw 'npm run gen:api failed' }
      }
      finally { Pop-Location }
      Write-Host 'Updated contracts/openapi.yaml and mobile/src/api/schema.d.ts. Add a line to contracts/CHANGELOG.md.'
    }
    'smoke' { Invoke-Uv @('run', 'python', '-m', 'scripts.smoke') }
    'purge' { Invoke-Uv @('run', 'python', '-m', 'scripts.purge') }
    'verify-models' { Invoke-Uv @('run', 'python', '-m', 'scripts.verify_models') }
  }
}
finally {
  Pop-Location
}
