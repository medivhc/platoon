# 单命令演示（Windows/PowerShell）：跑完示例组织 → 导出录制 → 立刻确定性回放。
#
#   .\scripts\demo.ps1
#   $env:PLATOON_DEMO_OUT = "D:\tmp\demo"; .\scripts\demo.ps1

[CmdletBinding()]
param(
    [string]$Out = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "_common.ps1")

$Root = Get-PlatoonRoot
$python = Ensure-Platoon -Root $Root
if (-not $Out) {
    if ($env:PLATOON_DEMO_OUT) {
        $Out = $env:PLATOON_DEMO_OUT
    } else {
        $Out = Join-Path $Root "recordings\demo"
    }
}
$Out = [System.IO.Path]::GetFullPath($Out)
$recording = Join-Path $Out "run.json"
New-Item -ItemType Directory -Force -Path $Out | Out-Null

Push-Location $Root
try {
    Write-Host "== 1/2 运行示例组织：人类 -> PM -> dev / qa =="
    & $python -m platoon run (Join-Path $Root "examples\demo\org.yaml") `
        --script (Join-Path $Root "examples\demo\turns.yaml") `
        --record-dir $Out `
        --submit "交付登录功能" `
        --acceptance "可以登录" `
        --to pm `
        --wait 10 `
        --wait-state succeeded `
        --export $recording `
        --json
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    Write-Host ""
    Write-Host "== 2/2 确定性回放同一份录制（不调用模型） =="
    & $python -m platoon replay $recording --task t1
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }

    Write-Host ""
    Write-Host "录制已保存：$recording"
    Write-Host "也可以手动回放：$python -m platoon replay $recording"
} finally {
    Pop-Location
}
