# 本地验收（Windows/PowerShell）：测试 + lint + 类型检查 + 可追溯性。
#
#   .\scripts\check.ps1

[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "_common.ps1")

$Root = Get-PlatoonRoot
$python = Ensure-Platoon -Root $Root
$scriptsDir = Join-Path $Root ".venv\Scripts"

function Resolve-Tool {
    param([string]$Name)
    $candidate = Join-Path $scriptsDir "$Name.exe"
    if (Test-Path -LiteralPath $candidate) {
        return $candidate
    }
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $command) {
        throw "找不到 $Name；请先执行 .\install.ps1 -Dev"
    }
    return $command.Source
}

$ruff = Resolve-Tool -Name "ruff"
$mypy = Resolve-Tool -Name "mypy"

Push-Location $Root
try {
    & $ruff check .
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $ruff format --check .
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $mypy
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python -m pytest -q
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python tools\check_trace.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python tools\check_docs.py --verify-count
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python tools\check_health.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python tools\check_cli_examples.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python tools\cli_reference.py --check
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python tools\acceptance_matrix.py --check
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
