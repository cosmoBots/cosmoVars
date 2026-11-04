"""pytest plugin: run ``tests/unit/test_units.py`` against the spike backends.

    uv run pytest -p spikes.units.plugin --runxfail tests/unit/test_units.py -k "units"

The ``units`` fixture only knows ``native`` and ``pint``. ``SPIKE_THIRD_BACKEND=astropy``
runs the astropy adapter in the ``pint`` slot (needs ``uv run --with astropy``).
"""

from __future__ import annotations

import os

import cosmovars.units

THIRD = {
    "pint": "spikes.units.pint_backend",
    "astropy": "spikes.units.astropy_backend",
}[os.environ.get("SPIKE_THIRD_BACKEND", "pint")]

cosmovars.units.BACKENDS.update({"native": "spikes.units.native", "pint": THIRD})
