"""Vendored dependencies used when the standalone package is not installed.

``tracekit_embed`` is the official tracekit Python embedding SDK. It is
dependency-free and small enough to vendor so that platoon tests and offline
installs can emit the same NDJSON wire format without a network install.
"""
