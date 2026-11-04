"""Run the ``UnitSystem`` port tests inside pyodide (see run.sh).

``SPIKE_THIRD_BACKEND`` selects the backend: empty for native, ``pint`` or ``astropy``.
"""

from __future__ import annotations

import importlib
import os
import sys

sys.path[:0] = ["/repo/src", "/repo"]
os.chdir("/repo")
third = os.environ.get("SPIKE_THIRD_BACKEND", "")
if not third:  # run.mjs always sets it; the plugin rejects an empty value
    os.environ.pop("SPIKE_THIRD_BACKEND", None)

import pytest  # noqa: E402

selection = "pint and not store" if third else "native and not store"
args = ["-q", "-p", "no:cacheprovider", "-p", "spikes.units.plugin", "--runxfail"]
code = pytest.main([*args, "tests/unit/test_units.py", "-k", selection])
print(f"backend {third or 'native'}: exit code {int(code)}")
if third:
    from spikes.units import bench

    module = importlib.import_module(f"spikes.units.{third}_backend")
    print(f"\n## timings {third} (pyodide)")
    bench.timings(module.create())
