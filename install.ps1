# Platoon 1.0 一键安装（Windows/PowerShell）：创建 venv -> pip 安装 -> 验证入口 -> 安装后 smoke。
#
#   .\install.ps1
#   .\install.ps1 -Venv C:\opt\platoon-venv
#   .\install.ps1 -Dev
#   .\install.ps1 -Wheel dist\platoon-1.0.0-py3-none-any.whl
#   .\install.ps1 -NoSmoke
#   .\install.ps1 -Report docs\acceptance\w17-install-smoke.md -Json

[CmdletBinding()]
param(
    [string]$Venv = "",
    [string]$Python = "",
    [switch]$Dev,
    [string]$Wheel = "",
    [switch]$NoSmoke,
    [string]$Report = "",
    [switch]$Json
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
if (-not $Venv) {
    if ($env:PLATOON_VENV) { $Venv = $env:PLATOON_VENV } else { $Venv = ".venv" }
}
if (-not $Python) {
    if ($env:PLATOON_PYTHON) { $Python = $env:PLATOON_PYTHON } else { $Python = "python" }
}
if (-not [System.IO.Path]::IsPathRooted($Venv)) {
    $Venv = Join-Path $Root $Venv
}
$Venv = [System.IO.Path]::GetFullPath($Venv)
if ($Wheel -and -not [System.IO.Path]::IsPathRooted($Wheel)) {
    $Wheel = [System.IO.Path]::GetFullPath((Join-Path $Root $Wheel))
}

function Write-Log {
    param([string]$Message)
    if ($Json) {
        [Console]::Error.WriteLine($Message)
    } else {
        Write-Host $Message
    }
}

function Stop-Install {
    param([string]$Message)
    [Console]::Error.WriteLine("错误：$Message")
    exit 1
}

if ($Wheel -and $Dev) {
    Stop-Install "-Wheel 与 -Dev 不能同时使用"
}
if ($Wheel -and -not (Test-Path -LiteralPath $Wheel)) {
    Stop-Install "wheel 不存在：$Wheel"
}
if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    Stop-Install "找不到 Python：$Python"
}

& $Python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) {
    $actual = (& $Python --version 2>&1 | Out-String).Trim()
    Stop-Install "Platoon 需要 Python 3.11+，当前为 $actual"
}

$binDir = Join-Path $Venv "Scripts"
$venvPython = Join-Path $binDir "python.exe"
$venvPlatoon = Join-Path $binDir "platoon.exe"

Write-Log "==> 仓库：$Root"
Write-Log "==> 虚拟环境：$Venv"
if (-not (Test-Path -LiteralPath $venvPython)) {
    $version = (& $Python --version 2>&1 | Out-String).Trim()
    Write-Log "==> 创建 venv（$version）"
    & $Python -m venv $Venv
    if ($LASTEXITCODE -ne 0) {
        Stop-Install "venv 创建失败：$venvPython 不存在"
    }
} else {
    Write-Log "==> 复用已有 venv"
}

Write-Log "==> 升级 pip"
& $venvPython -m pip install --quiet --disable-pip-version-check --upgrade pip
if ($LASTEXITCODE -ne 0) {
    Write-Log "    警告：pip 升级失败，继续使用现有 pip"
}

if ($Wheel) {
    Write-Log "==> pip install wheel：$Wheel"
    & $venvPython -m pip install --quiet --disable-pip-version-check $Wheel
} elseif ($Dev) {
    Write-Log '==> pip install -e ".[dev]"'
    & $venvPython -m pip install --quiet --disable-pip-version-check -e "$Root[dev]"
} else {
    Write-Log "==> pip install ."
    & $venvPython -m pip install --quiet --disable-pip-version-check $Root
}
if ($LASTEXITCODE -ne 0) {
    Stop-Install "pip 安装失败"
}

$toml = Join-Path $Root "pyproject.toml"
$expected = (& $venvPython -c "import sys, tomllib; print(tomllib.load(open(sys.argv[1], 'rb'))['project']['version'])" $toml | Out-String).Trim()

Write-Log "==> 验证控制台入口与模块入口"
$consoleVersion = (& $venvPlatoon --version | Out-String).Trim()
$moduleVersion = (& $venvPython -m platoon --version | Out-String).Trim()
if ($expected) {
    if ($consoleVersion -ne "platoon $expected") {
        Stop-Install "控制台入口版本不符：$consoleVersion（期望 platoon $expected）"
    }
    if ($moduleVersion -ne "platoon $expected") {
        Stop-Install "模块入口版本不符：$moduleVersion（期望 platoon $expected）"
    }
}
Write-Log "    $consoleVersion"
Write-Log "    $moduleVersion"

if ($NoSmoke) {
    if ($Json) {
        $summary = [ordered]@{
            ok = $true
            version = $expected
            venv = $Venv
            smoke = $false
        }
        Write-Output ($summary | ConvertTo-Json -Compress)
    } else {
        Write-Log ""
        Write-Log "安装完成（已跳过 smoke）。启用环境："
        Write-Log "  . `"$binDir\Activate.ps1`""
        Write-Log "  platoon --version"
    }
    exit 0
}

$smokeArgs = @(
    (Join-Path $Root "scripts\smoke_e2e.py"),
    "--platoon", $venvPlatoon,
    "--python", $venvPython
)
if ($Report) {
    if (-not [System.IO.Path]::IsPathRooted($Report)) {
        $Report = Join-Path $Root $Report
    }
    $smokeArgs += @("--report", $Report)
}
if ($Json) {
    $smokeArgs += "--json"
}

Write-Log "==> 安装后 smoke：init -> turn -> task -> replay"
& $venvPython @smokeArgs
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if (-not $Json) {
    Write-Log ""
    Write-Log "安装完成。启用环境："
    Write-Log "  . `"$binDir\Activate.ps1`""
    Write-Log "  platoon --version"
}
