#!/usr/bin/env python3
"""W-72 spike: what Eclipse Zenoh's Python binding actually is.

Run with the interpreter that has ``eclipse-zenoh`` installed:

    .venv/bin/python version_info.py

Prints the Python version (with ABI tag), the platform, the installed
``eclipse-zenoh`` distribution version, and a few facts about the wheel that
make reproducing the install easier.  ``zenoh`` does not expose a version on
the module itself; the authoritative version is the distribution metadata.
"""

from __future__ import annotations

import platform
import sys
from importlib.metadata import version


def main() -> int:
    import zenoh

    print(f"python.sys_version        = {sys.version.splitlines()[0]}")
    print(f"python.implementation     = {platform.python_implementation()}")
    print(f"python.abi_tag            = {sys.implementation.cache_tag}")
    print(f"platform                  = {platform.platform()}")
    print(f"machine                   = {platform.machine()}")
    print(f"eclipse-zenoh.distribution= {version('eclipse-zenoh')}")
    print(f"zenoh.module_file         = {zenoh.__file__}")
    print(f"zenoh.has_KeyExpr         = {hasattr(zenoh, 'KeyExpr')}")
    print(f"zenoh.has_Callback        = {hasattr(zenoh.handlers, 'Callback')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
