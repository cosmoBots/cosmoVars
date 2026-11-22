"""Mounting shared stores as read-only namespaces (ADR-0015)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from cosmovars.model import Parameter, Table
from cosmovars.overlay import Track


@dataclass(frozen=True, slots=True)
class Mount:
    """A shared store incorporated as a namespace of the host store.

    ``track`` is what the mount follows, as for variants: a revision id or tag name (pinned,
    the default) or ``"head"``. ``revision`` is the source revision the copy comes from.
    ``definitions`` is the copy that keeps the host self-contained; ``overrides`` is the
    local overlay (never on ``locked`` parameters).
    """

    name: str
    source: str  # store identifier or path
    track: Track
    revision: int | None = None
    definitions: Mapping[str, Table] = field(default_factory=dict)
    overrides: Mapping[str, Parameter] = field(default_factory=dict)
