"""Mounting shared stores as read-only namespaces."""
# Design: ADR-0015.

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from cosmovars.model import Parameter, Table
from cosmovars.overlay import Track


@dataclass(frozen=True, slots=True)
class Mount:
    """A shared store mounted as a namespace of the root of the host.

    ``source`` is where the source store is (its path relative to the host when both are
    files; ``""`` when it has none) and ``store_id`` its identity. ``track`` is what the
    mount follows: a revision id or tag name (pinned) or ``"head"``, which
    :meth:`~cosmovars.Store.update_mount` moves to the source's last revision.
    ``revision`` is the revision of the source its copy comes from.

    ``definitions`` is that copy, which keeps the host self-contained, by table name
    inside the mount (``"mat"``). ``overrides`` are the host's own definitions of mounted
    parameters, by reference inside the mount (``"mat.rho_al"``), and ``orphans`` those of
    parameters the source no longer has.

    Experimental: it may change or go away in a 0.x release without notice (see
    "Stability" in the README).
    """

    # Design: ADR-0015.

    name: str
    source: str
    store_id: str
    track: Track
    revision: int
    definitions: Mapping[str, Table] = field(default_factory=dict)
    overrides: Mapping[str, Parameter] = field(default_factory=dict)
    orphans: tuple[str, ...] = ()

    @property
    def at(self) -> str:
        """What its values come from, as :class:`~cosmovars.Origin` writes it: the tag
        it is pinned to, or the revision of the source (``"r42"``)."""
        track = self.track
        if isinstance(track, str) and track != "head":
            return track
        return f"r{self.revision}"
