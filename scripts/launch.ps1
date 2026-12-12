# 单命令启动（Windows/PowerShell）：默认打开示例组织；其余参数原样传给 `platoon run`。
#
#   .\scripts\launch.ps1
#   .\scripts\launch.ps1 examples\demo\org.yaml --script examples\demo\turns.yaml

[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Arguments
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "_common.ps1")

$Root = Get-PlatoonRoot
$python = Ensure-Platoon -Root $Root
if (-not $Arguments -or $Arguments.Count -eq 0) {
    $Arguments = @("examples/demo/org.yaml")
}

Push-Location $Root
try {
    & $python -m platoon run @Arguments
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
