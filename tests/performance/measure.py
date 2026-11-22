"""Stdlib-only measurement helpers: wall time, Python allocations, RSS and import footprint.

- Time: ``time.perf_counter`` over several repeats; reports keep min and median.
- Python memory: ``tracemalloc`` (allocations made by Python code; deterministic enough to
  compare between runs on the same Python version). It slows code down, so memory is
  always measured in a separate pass from timings.
- RSS: resident set size of the process, best effort per platform (``None`` if unknown).
- Import footprint: measured in a fresh interpreter, because ``import cosmovars`` is cached
  after the first time.
"""

from __future__ import annotations

import compileall
import gc
import importlib
import importlib.util
import inspect
import json
import mmap
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Timing:
    """Seconds per call over ``repeats`` runs."""

    min: float
    median: float
    repeats: int

    def as_dict(self) -> dict[str, float | int]:
        return {"min_s": self.min, "median_s": self.median, "repeats": self.repeats}


def time_calls(
    fn: Callable[[], object], *, repeats: int = 5, setup: Callable[[], object] | None = None
) -> Timing:
    """Time ``fn`` ``repeats`` times; ``setup`` runs before each call, outside the clock."""
    samples = []
    for _ in range(repeats):
        if setup is not None:
            setup()
        gc.collect()
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return Timing(min(samples), statistics.median(samples), repeats)


@dataclass
class Allocation:
    """``tracemalloc`` figures of a block: bytes still allocated at the end and peak."""

    retained: int = 0
    peak: int = 0


@contextmanager
def traced() -> Iterator[Allocation]:
    """Measure Python allocations inside the block (retained at exit, and peak)."""
    result = Allocation()
    gc.collect()
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    tracemalloc.reset_peak()
    base, _ = tracemalloc.get_traced_memory()
    try:
        yield result
    finally:
        gc.collect()
        current, peak = tracemalloc.get_traced_memory()
        result.retained = current - base
        result.peak = peak - base
        if not was_tracing:
            tracemalloc.stop()


#: Small changes measured by :func:`kept_snapshot_bytes`: enough to cross several flattens
#: (a snapshot is a layer over the previous one, flattened into a full copy every 32
#: layers), so their cost is amortised in the figure instead of left out.
SNAPSHOT_CHANGES = 100


def kept_snapshot_bytes(store: Any, ref: str, *, changes: int = SNAPSHOT_CHANGES) -> float:
    """Bytes each snapshot keeps alive after a small change to ``ref``, amortised.

    Sets ``ref`` ``changes`` times and keeps every snapshot. One change runs first,
    outside the measurement, so caches built by the first write are not counted.
    The figure is a cost per snapshot; dividing it by the store size only shows that it
    does not grow with the store, except for the amortised flattens.
    """
    store.set(ref, "0[mm]")
    kept = [store.snapshot()]
    with traced() as alloc:
        for i in range(changes):
            store.set(ref, f"{i + 1}[mm]")
            kept.append(store.snapshot())
    return alloc.retained / changes


def rss_bytes() -> int | None:
    """Current resident set size of this process, or ``None`` if the platform hides it."""
    plat: str = sys.platform  # a variable: mypy would prune the other branches per platform
    if plat == "win32":
        return _rss_windows()
    try:  # Linux
        with open("/proc/self/statm", encoding="ascii") as f:
            return int(f.read().split()[1]) * mmap.PAGESIZE
    except (OSError, ValueError, IndexError):
        pass
    try:  # macOS/BSD: peak RSS only (bytes on macOS, KiB elsewhere)
        # Imported dynamically: typeshed hides `resource` from mypy runs on Windows.
        resource: Any = importlib.import_module("resource")

        peak = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return peak if plat == "darwin" else peak * 1024
    except (ImportError, OSError):
        return None


def _rss_windows() -> int | None:
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    try:
        windll = ctypes.WinDLL  # type: ignore[attr-defined,unused-ignore]
        kernel32 = windll("kernel32")
        psapi = windll("psapi")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        ok = psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    except (AttributeError, OSError):
        return None
    return int(counters.WorkingSetSize) if ok else None


# Runs in a fresh interpreter: prints one JSON line with the cost of `import cosmovars`.
# Self-contained on purpose: importing helpers first would preload stdlib modules and hide
# them from the count. Only `gc`, `importlib`, `mmap`, `sys`, `time` and `tracemalloc`
# (plus `ctypes` on Windows, for RSS) are loaded before the measurement. `PRELOAD` imports
# the given (stdlib) modules first, outside the measurement, to isolate cosmovars' own cost.
_IMPORT_PROBE = """
import gc, importlib, mmap, sys, time, tracemalloc
{rss_source}
t0 = time.perf_counter()
for name in {preload!r}:
    try:
        importlib.import_module(name)
    except Exception:
        pass
preload_s = time.perf_counter() - t0
gc.collect()
rss0 = rss_bytes()
before = set(sys.modules)
if {trace}:
    tracemalloc.start()
t0 = time.perf_counter()
import cosmovars
elapsed = time.perf_counter() - t0
current, peak = tracemalloc.get_traced_memory()
tracemalloc.stop()
rss1 = rss_bytes()
added = [m for m in sys.modules if m not in before]  # in import order
import json
print(json.dumps({{
    "time_s": elapsed,
    "preload_s": preload_s,
    "modules": added,
    "traced_bytes": current,
    "traced_peak_bytes": peak,
    "rss_delta_bytes": None if rss0 is None or rss1 is None else rss1 - rss0,
    "rss_bytes": rss1,
}}))
"""

# Runs in a fresh interpreter: prints the modules a typical use adds, `import cosmovars`
# included. Lazy imports stay out of `import cosmovars` but are counted here: a store of
# each backend in the folder given as argument, units, an expression and a search. Same
# modules loaded first as in `_IMPORT_PROBE`, so both counts are comparable.
_USE_PROBE = """
import gc, importlib, mmap, sys, time, tracemalloc
before = set(sys.modules)
import cosmovars as cvars
for name in ("a.cvstore", "a.sqlite3"):
    store = cvars.Store.open(sys.argv[1] + "/" + name)
    table = store.create_table("chassis")
    table.set("length", "1200[mm]", unit="mm")
    table.set("total", "length + 2 * 15[mm]", unit="m")
    store.value("chassis.total")
    store.find("length")
    cvars.Store.open(sys.argv[1] + "/" + name).value("chassis.total")
added = [m for m in sys.modules if m not in before]
import json
print(json.dumps(added))
"""


def _is_own(module: str) -> bool:
    return module.split(".")[0] == "cosmovars"


def _compile_package() -> None:
    """Write the ``.pyc`` files of cosmovars, as an installed package has them.

    ``compileall`` writes them even under ``PYTHONDONTWRITEBYTECODE`` (set in the Docker
    image and in some shells), and imports still read them; otherwise every probe would
    compile the sources again and measure the compiler instead of cosmovars.
    """
    spec = importlib.util.find_spec("cosmovars")
    assert spec is not None
    assert spec.submodule_search_locations is not None
    for location in spec.submodule_search_locations:
        compileall.compile_dir(location, quiet=1)


def import_footprint(*, repeats: int = 5) -> dict[str, Any]:
    """Cost of ``import cosmovars`` in fresh interpreters (best of ``repeats``).

    - ``time_s``: cold import, stdlib dependencies included. Depends a lot on the machine
      (``import dataclasses`` alone is ~160 ms on a slow Windows box, ~10 ms on Linux).
    - ``own_time_s``: the same import with every stdlib module it pulls in already loaded,
      i.e. the cost of cosmovars' own code. Much less machine-dependent.
    - ``stdlib_modules`` / ``own_modules``: modules the import adds; ``modules`` lists them
      in import order, so a new heavy stdlib import shows up when comparing reports.

    The package's bytecode is compiled first (:func:`_compile_package`).
    """
    _compile_package()
    rss_source = inspect.getsource(_rss_windows) + "\n" + inspect.getsource(rss_bytes)

    def probe(*, trace: bool, preload: list[str]) -> dict[str, Any]:
        code = _IMPORT_PROBE.format(rss_source=rss_source, trace=trace, preload=preload)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        if out.returncode != 0:
            raise RuntimeError(f"import probe failed:\n{out.stderr}")
        result: dict[str, Any] = json.loads(out.stdout.strip().splitlines()[-1])
        return result

    # tracemalloc slows the import down: time and memory come from separate runs.
    report = probe(trace=True, preload=[])
    stdlib = [m for m in report["modules"] if not _is_own(m)]
    cold = [probe(trace=False, preload=[])["time_s"] for _ in range(repeats)]
    own = [probe(trace=False, preload=stdlib)["time_s"] for _ in range(repeats)]
    report["modules"] = sorted(report["modules"])
    report["own_modules"] = len(report["modules"]) - len(stdlib)
    report["stdlib_modules"] = len(stdlib)
    report["time_s"] = min(cold)
    report["time_median_s"] = statistics.median(cold)
    report["own_time_s"] = min(own)
    report["own_time_median_s"] = statistics.median(own)
    del report["preload_s"]
    return report


def use_footprint() -> dict[str, Any]:
    """Modules a typical use pulls in (``import cosmovars``, open and use a store of each
    backend, search): what :func:`import_footprint` misses when imports are lazy.
    """
    _compile_package()
    with tempfile.TemporaryDirectory() as folder:
        out = subprocess.run(
            [sys.executable, "-c", _USE_PROBE, folder], capture_output=True, text=True
        )
    if out.returncode != 0:
        raise RuntimeError(f"use probe failed:\n{out.stderr}")
    modules: list[str] = json.loads(out.stdout.strip().splitlines()[-1])
    stdlib = sorted(m for m in modules if not _is_own(m))
    return {"stdlib_modules": len(stdlib), "modules": stdlib}
