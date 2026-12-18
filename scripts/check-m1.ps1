# Run from a clean checkout on Windows with Edge installed and port 18000 free.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
function Invoke-RelayCheck {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program $Arguments failed with code $LASTEXITCODE" }
}

Invoke-RelayCheck uv @('sync', '--locked')
Invoke-RelayCheck uv @('run', '--locked', 'python', '-c',
    "import sys; sys.path.insert(0, 'apps/api'); from relay.audio.stretch import available; sys.exit(0 if available() else 'Full M1 verification requires FFmpeg with Rubber Band.')")
Invoke-RelayCheck uv @('run', '--locked', 'ruff', 'check', 'apps/api', 'tests')
Invoke-RelayCheck uv @('run', '--locked', 'ruff', 'format', '--check', 'apps/api', 'tests')
Invoke-RelayCheck uv @('run', '--locked', 'pytest', '-q', '-s')
Invoke-RelayCheck npm.cmd @('--prefix', 'apps/web', 'ci', '--no-fund', '--no-audit')
foreach ($step in 'test', 'lint', 'build', 'e2e') {
    Invoke-RelayCheck npm.cmd @('--prefix', 'apps/web', 'run', $step)
}
Write-Host 'Automated checks passed. See docs/M1.md for the listening checklist.'
