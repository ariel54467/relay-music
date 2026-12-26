$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
foreach ($program in "uv", "node", "npm.cmd") {
    if (!(Get-Command $program -ErrorAction SilentlyContinue)) {
        throw "Install uv and Node.js 22.12+ first. Missing $program"
    }
}
uv sync --locked
if ($LASTEXITCODE) { throw "Python environment setup failed" }
npm.cmd --prefix apps/web ci --no-fund --no-audit
if ($LASTEXITCODE) { throw "Web dependency setup failed" }
npm.cmd --prefix apps/web run build
if ($LASTEXITCODE) { throw "Studio build failed" }
& .\.venv\Scripts\python.exe .\scripts\serve.py
if ($LASTEXITCODE) { throw "Relay exited with code $LASTEXITCODE. See the error above." }
