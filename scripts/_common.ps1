# Platoon PowerShell 脚本共用的解释器解析。只被同目录下的 launch/demo/clean 引用。
# 兼容 Windows PowerShell 5.1 与 PowerShell 7（pwsh）。

Set-StrictMode -Version Latest

function Get-PlatoonRoot {
    param([string]$Root)

    if ($Root) {
        return (Resolve-Path -LiteralPath $Root).Path
    }
    if ($env:PLATOON_ROOT) {
        return (Resolve-Path -LiteralPath $env:PLATOON_ROOT).Path
    }
    return (Split-Path -Parent $PSScriptRoot)
}

function Get-VenvPython {
    param([string]$Root)

    return (Join-Path $Root ".venv\Scripts\python.exe")
}

function Test-Python311 {
    param([string]$Python)

    if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
        return $false
    }
    & $Python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
    return ($LASTEXITCODE -eq 0)
}

function Test-PlatoonImportable {
    param([string]$Python)

    & $Python -c "import platoon, yaml" 2>$null
    return ($LASTEXITCODE -eq 0)
}

# 优先使用已经能 import platoon + yaml 的解释器；否则在仓库内建 .venv 并做可编辑安装。
# 返回最终使用的 Python 可执行文件路径。
function Ensure-Platoon {
    param(
        [string]$Root,
        [string]$Python = ""
    )

    $candidate = Get-VenvPython -Root $Root
    if (Test-Path -LiteralPath $candidate) {
        $pythonCommand = $candidate
    } elseif ($Python) {
        $pythonCommand = $Python
    } elseif ($env:PLATOON_PYTHON) {
        $pythonCommand = $env:PLATOON_PYTHON
    } else {
        $pythonCommand = "python"
    }

    if (-not (Test-Python311 -Python $pythonCommand)) {
        throw "需要 Python 3.11 或更高；当前解释器 $pythonCommand 不可用或版本过低。"
    }

    if (Test-PlatoonImportable -Python $pythonCommand) {
        return $pythonCommand
    }

    # 从源码树运行：只需要 PyYAML，不强制先安装 platoon 本身。
    $env:PYTHONPATH = (Join-Path $Root "src") + ";" + $env:PYTHONPATH
    if (Test-PlatoonImportable -Python $pythonCommand) {
        return $pythonCommand
    }

    $venvPython = Get-VenvPython -Root $Root
    if (-not (Test-Path -LiteralPath $venvPython)) {
        & $pythonCommand -m venv (Join-Path $Root ".venv")
        if ($LASTEXITCODE -ne 0) {
            throw "创建虚拟环境失败：$($Root)\.venv"
        }
    }
    & $venvPython -m pip install --quiet --disable-pip-version-check -e $Root
    if ($LASTEXITCODE -ne 0) {
        throw "安装 platoon 失败：$Root"
    }
    if (-not (Test-PlatoonImportable -Python $venvPython)) {
        throw "无法导入 platoon，请检查 $Root"
    }
    return $venvPython
}
