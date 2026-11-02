"""Mounting shared stores as read-only namespaces (ADR-0015)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from cosmovars.model import Parameter, Table


@dataclass(frozen=True, slots=True)
class Mount:
    """A shared store incorporated as a namespace of the host store.

    Pinned to ``revision``/``tag`` by default; ``track_head`` follows the source head.
    ``definitions`` is the copy that keeps the host self-contained; ``overrides`` is the
    local overlay (never on ``locked`` parameters).
    """

    name: str
    source: str  # store identifier or path
    revision: int | None = None
    tag: str | None = None
    track_head: bool = False
    definitions: Mapping[str, Table] = field(default_factory=dict)
    overrides: Mapping[str, Parameter] = field(default_factory=dict)
