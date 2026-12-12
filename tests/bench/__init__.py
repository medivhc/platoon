"""Platoon 性能基准：spec 加载、决策链路、pipeline 各阶段与端到端任务。

基准只依赖标准库和项目公开/内部模块，不依赖 pytest-benchmark，便于在任意
Python 3.11+ 环境里用一条命令复现。入口见 ``python -m tests.bench``。
"""
