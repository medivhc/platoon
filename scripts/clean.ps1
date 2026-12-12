# 单命令清理（Windows/PowerShell）。默认保留 .venv，-All 连虚拟环境一起删。
#
#   .\scripts\clean.ps1
#   .\scripts\clean.ps1 -All

[CmdletBinding()]
param(
    [switch]$All,
    [string]$Root = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "_common.ps1")

$Root = Get-PlatoonRoot -Root $Root
$targets = @("recordings", "build", "dist", ".pytest_cache", ".mypy_cache", ".ruff_cache", "report.xml")
if ($All) {
    $targets += ".venv"
}

$found = $false
foreach ($relative in $targets) {
    $path = Join-Path $Root $relative
    if (Test-Path -LiteralPath $path) {
        Remove-Item -LiteralPath $path -Recurse -Force
        Write-Host "removed $relative"
        $found = $true
    }
}

foreach ($directory in @("src", "tests", "tools")) {
    $base = Join-Path $Root $directory
    if (-not (Test-Path -LiteralPath $base)) {
        continue
    }
    Get-ChildItem -LiteralPath $base -Directory -Recurse -Force |
        Where-Object { $_.Name -eq "__pycache__" } |
        ForEach-Object {
            $relative = $_.FullName.Substring($Root.Length).TrimStart("\", "/")
            Remove-Item -LiteralPath $_.FullName -Recurse -Force
            Write-Host "removed $relative"
            $script:found = $true
        }
}

$eggInfo = Join-Path $Root "src\*.egg-info"
Get-ChildItem -Path $eggInfo -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $relative = $_.FullName.Substring($Root.Length).TrimStart("\", "/")
    Remove-Item -LiteralPath $_.FullName -Recurse -Force
    Write-Host "removed $relative"
    $script:found = $true
}

if (-not $found) {
    Write-Host "没有需要清理的文件"
}
