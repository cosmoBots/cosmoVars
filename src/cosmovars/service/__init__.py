"""Network service (optional extra ``service``, ADR-0011). The core never imports it.

Experimental: it may change or go away in a 0.x release without notice (see
"Stability" in the README).
"""

from cosmovars.service.app import create_app

__all__ = ["create_app"]
