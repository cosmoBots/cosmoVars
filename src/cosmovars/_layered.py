"""A mapping that shares what did not change with the one it derives from.

Published state (definitions, resolved values) is never edited: a write derives a new
mapping as a thin layer over the previous one, so it costs proportionally to what it
changes and not to the size of the store. Chains are flattened every few layers.
"""
# Design: ADR-0006.

from __future__ import annotations

from collections.abc import Mapping

#: A chain of layers is flattened when it grows past this depth.
MAX_DEPTH = 32


class Layered[K, V]:
    """Read-only mapping built as layers; ``None`` is not a valid value.

    Safe to read from any thread without locks: the state of a layer is one tuple,
    always replaced as a whole, so a reader never sees half of a flatten.
    """

    __slots__ = ("_depth", "_state")

    def __init__(self, values: Mapping[K, V] | None = None) -> None:
        # (base, delta, gone). ``base is None`` means ``delta`` holds every value.
        self._state: tuple[Layered[K, V] | None, Mapping[K, V], frozenset[K]] = (
            None,
            dict(values) if values is not None else {},
            frozenset(),
        )
        self._depth = 0

    def child(self, delta: Mapping[K, V], gone: frozenset[K] = frozenset()) -> Layered[K, V]:
        """This mapping with ``delta`` set and the keys of ``gone`` removed.

        ``delta`` is kept, not copied: the caller must not change it afterwards.
        """
        layer: Layered[K, V] = Layered.__new__(Layered)
        layer._state = (self, delta, gone)
        layer._depth = self._depth + 1
        if layer._depth > MAX_DEPTH:
            layer.flat()
        return layer

    def get(self, key: K) -> V | None:
        """The value of ``key``, or ``None``."""
        layer: Layered[K, V] | None = self
        while layer is not None:
            base, delta, gone = layer._state
            found = delta.get(key)
            if found is not None:
                return found
            if base is None or key in gone:
                return None
            layer = base
        return None

    def flat(self) -> Mapping[K, V]:
        """Every item as one plain mapping (cached: later reads take a single step)."""
        base, delta, gone = self._state
        if base is None:
            return delta
        layers = [(delta, gone)]
        while True:
            base, delta, gone = base._state
            if base is None:
                break
            layers.append((delta, gone))
        merged = dict(delta)
        for delta, gone in reversed(layers):
            for key in gone:
                merged.pop(key, None)
            merged.update(delta)
        self._state = (None, merged, frozenset())
        self._depth = 0
        return merged
