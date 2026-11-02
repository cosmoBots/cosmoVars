"""Network service (optional extra ``service``, ADR-0011). The core never imports it."""

from cosmovars.service.app import create_app

__all__ = ["create_app"]
