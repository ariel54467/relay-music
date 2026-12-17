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
Write-Host "Open http://127.0.0.1:8000 and press Play demo."
# Windows browsers routinely cancel media requests when switching previews.
uv run --locked uvicorn relay.main:app --app-dir apps/api --loop asyncio:SelectorEventLoop --host 127.0.0.1 --port 8000
if ($LASTEXITCODE) { throw "Could not start Relay. Check that port 8000 is available." }
