"""P55 CLI 拆分后的模块健康回归：无循环 import、无残留死代码。

P54 把 ``cli.py`` 拆成入口 + parser/common/commands/shell 四个模块。这里用静态
分析固定两件事：本地 import 图必须无环；拆分模块里新增的私有定义必须至少被
仓库中的代码引用一次，避免重构后留下没人调用的壳函数。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLATOON = REPO / "src" / "platoon"
CLI_SPLIT_MODULES = ("cli_common.py", "cli_parser.py", "cli_commands.py", "cli_shell.py")


def _module_name(path: Path) -> str:
    return "platoon" if path.name == "__init__.py" else path.stem


def _imports(path: Path, modules: set[str]) -> set[str]:
    edges: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if len(parts) > 1 and parts[0] == "platoon" and parts[1] in modules:
                    edges.add(parts[1])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                parts = (node.module or "").split(".")
                if len(parts) > 1 and parts[0] == "platoon" and parts[1] in modules:
                    edges.add(parts[1])
                continue
            if node.module:
                root = node.module.split(".")[0]
                if root in modules:
                    edges.add(root)
            else:
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if (PLATOON / f"{root}.py").exists():
                        edges.add(root)
    return edges


def _cycle(nodes: list[str], graph: dict[str, set[str]]) -> list[str] | None:
    state: dict[str, int] = {node: 0 for node in nodes}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for other in graph[node]:
            if state[other] == 1:
                start = stack.index(other)
                return [*stack[start:], other]
            if state[other] == 0:
                found = visit(other)
                if found is not None:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in nodes:
        if state[node] == 0:
            found = visit(node)
            if found is not None:
                return found
    return None


def test_platoon_modules_have_no_local_import_cycles() -> None:
    files = sorted(path for path in PLATOON.glob("*.py") if path.name != "__init__.py")
    modules = {_module_name(path) for path in files}
    graph = {_module_name(path): _imports(path, modules) for path in files}
    cycle = _cycle(sorted(graph), graph)
    assert cycle is None, "检测到循环 import：" + " -> ".join(cycle or [])


def test_cli_split_modules_have_no_unreferenced_private_definitions() -> None:
    texts = {
        path: path.read_text(encoding="utf-8")
        for root in ("src", "tests", "tools", "scripts")
        for path in (REPO / root).rglob("*.py")
        if "_vendor" not in path.parts
    }
    dead: list[str] = []
    for filename in CLI_SPLIT_MODULES:
        path = PLATOON / filename
        tree = ast.parse(texts[path])
        for node in tree.body:
            names: list[str] = []
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, ast.Assign):
                names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                names = [node.target.id]
            for name in names:
                if not name.startswith("_") or name.startswith("__"):
                    continue
                pattern = re.compile(rf"\b{re.escape(name)}\b")
                references = sum(len(pattern.findall(text)) for text in texts.values()) - 1
                if references == 0:
                    dead.append(f"{filename}:{node.lineno} {name}")
    assert dead == [], "发现未被引用的私有定义：" + ", ".join(dead)
