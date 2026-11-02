"""Marker for API that is designed but not implemented yet."""

from typing import NoReturn


def planned(milestone: str, what: str) -> NoReturn:
    """Raise ``NotImplementedError`` for a feature scheduled in ``milestone``.

    Every stub in the skeleton calls this, so the roadmap milestone is visible in the
    error and tests for that milestone stay in strict ``xfail`` until it lands.
    """
    raise NotImplementedError(f"{what} is planned for milestone {milestone} (see docs/roadmap.md)")
