"""Package version: the single source of truth, read by hatch at build time.

A literal on purpose: reading it from the distribution metadata (``importlib.metadata``)
made ``import cosmovars`` several times slower (docs/testing.md, footprint).
"""

__version__ = "0.1.0"
