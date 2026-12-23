"""Deprecated insecure TLS workaround.

This module intentionally performs no SSL changes. TLS verification must remain
enabled for Aura API and database connections. Use Python 3.11+ and a current
CA bundle if a connection fails certificate validation.
"""

raise RuntimeError(
    "gds_ssl_fix.py is deprecated and unsafe; remove imports and use the "
    "system CA bundle with TLS verification enabled"
)
