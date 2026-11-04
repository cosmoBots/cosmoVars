"""Run the bench probes and timings of the native engine inside pyodide (see run.sh)."""

from __future__ import annotations

import platform
import sys
import time

sys.path[:0] = ["/repo/src", "/repo"]

print(platform.system(), platform.machine(), sys.version.split()[0], "stdout:", sys.stdout.encoding)
start = time.perf_counter()
import cosmovars  # noqa: E402

print(f"import cosmovars: {(time.perf_counter() - start) * 1e3:.0f} ms ({cosmovars.__version__})")
start = time.perf_counter()
from spikes.units import bench, native  # noqa: E402

units = native.create()
print(f"import + create native: {(time.perf_counter() - start) * 1e3:.0f} ms")
bench.probe(units)
print("\n## timings native (pyodide)")
bench.timings(units)
print("fingerprint", units.fingerprint())
