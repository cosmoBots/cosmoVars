"""Profiling report: time, memory and import footprint over the synthetic workloads.

Run from the repository root::

    uv run python -m tests.performance.report                    # every workload
    uv run python -m tests.performance.report dense-design -r 10 # one workload, 10 repeats
    uv run python -m tests.performance.report --save m1-start    # keep as a baseline
    uv run python -m tests.performance.report --compare m1-start # deltas against it
    uv run python -m tests.performance.report dense-design --cprofile 25

Results go to ``.perf/<platform>-py<X.Y>/`` (git-ignored): ``latest.json``,
``<name>.json`` with ``--save`` and one line per run in ``history.jsonl``. Timings depend
on the machine and the Python version, so compare runs from the same computer and
interpreter; memory figures (``tracemalloc``) are stable across machines with the same
Python version. On Linux, any supported version runs in Docker:
``PYTHON_VERSION=3.14 docker compose run --rm perf``.

Operations not implemented yet (``NotImplementedError`` from ``planned()``) are reported
as ``planned`` instead of failing, so the report is usable at any milestone.
"""

from __future__ import annotations

import argparse
import cProfile
import datetime as dt
import io
import json
import os
import platform
import pstats
import subprocess
import sys
from collections.abc import Callable
from typing import Any

from tests.performance.measure import import_footprint, rss_bytes, time_calls, traced
from tests.performance.workloads import WORKLOADS, Workload
from tests.support import CURRENT_MILESTONE, ROOT

#: One folder per platform and Python version: their timings (and tracemalloc figures)
#: are not comparable with each other.
OUT = ROOT / ".perf" / f"{sys.platform}-py{sys.version_info.major}.{sys.version_info.minor}"
#: Relative change above which a metric is flagged when comparing (time is noisier).
THRESHOLDS = {"time": 0.20, "bytes": 0.10, "count": 0.0}
READS = 20_000


def _store() -> Any:
    from cosmovars import Store

    return Store()


def built(w: Workload) -> Any:
    store = _store()
    w.build(store)
    store.snapshot()
    return store


def _planned(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except NotImplementedError as exc:
        return {"status": "planned", "reason": str(exc)}


def run_workload(w: Workload, *, repeats: int) -> dict[str, Any]:
    """Time and memory of the main operations on one workload."""
    result: dict[str, Any] = {"shape": w.stats(), "spec": w.spec}
    n = len(w.params)

    def timings() -> dict[str, Any]:
        out: dict[str, Any] = {}
        build = time_calls(lambda: built(w), repeats=max(1, repeats // 2))
        out["build_and_evaluate"] = build.as_dict() | {"per_param_us": build.median / n * 1e6}

        store = built(w)
        flip = iter(range(10**9))

        def change(ref: str) -> Callable[[], None]:
            def run() -> None:
                store.set(ref, f"{100 + next(flip) % 7}[mm]")
                store.snapshot()

            return run

        for label, p in (("change_hub", w.hub), ("change_leaf", w.leaf)):
            t = time_calls(change(p.ref), repeats=repeats)
            out[label] = t.as_dict() | {"ref": p.ref, "affected": len(w.downstream(p.ref)) + 1}

        snap = store.snapshot()
        refs = [p.ref for p in w.params]
        keys = [refs[(i * 7919) % n] for i in range(READS)]

        def reads() -> None:
            for k in keys:
                snap[k]

        t = time_calls(reads, repeats=repeats)
        out["read"] = {"median_us": t.median / READS * 1e6, "min_us": t.min / READS * 1e6}
        return out

    def memory() -> dict[str, Any]:
        rss0 = rss_bytes()
        with traced() as alloc:
            store = built(w)
        rss1 = rss_bytes()
        out: dict[str, Any] = {
            "store_retained_bytes": alloc.retained,
            "store_peak_bytes": alloc.peak,
            "bytes_per_param": alloc.retained / n,
            "rss_delta_bytes": None if rss0 is None or rss1 is None else rss1 - rss0,
        }
        # Snapshots kept alive after successive small changes (ADR-0006: copy + replace).
        kept = [store.snapshot()]
        with traced() as alloc:
            for i in range(10):
                store.set(w.leaf.ref, f"{200 + i}[mm]")
                kept.append(store.snapshot())
        out["extra_snapshot_bytes"] = alloc.retained / 10
        out["extra_snapshot_bytes_per_param"] = alloc.retained / 10 / n
        del kept, store
        return out

    result["time"] = _planned(timings)
    result["memory"] = _planned(memory)
    return result


def profile_workload(w: Workload, top: int) -> str:
    """cProfile of building and evaluating ``w``; returns the top functions by cumulative."""
    profiler = cProfile.Profile()
    try:
        profiler.runcall(built, w)
    except NotImplementedError as exc:
        return f"planned: {exc}"
    OUT.mkdir(parents=True, exist_ok=True)
    profiler.dump_stats(OUT / f"{w.name}.prof")
    buf = io.StringIO()
    pstats.Stats(profiler, stream=buf).strip_dirs().sort_stats("cumulative").print_stats(top)
    return buf.getvalue()


def package_size() -> dict[str, int]:
    files = list((ROOT / "src" / "cosmovars").rglob("*.py"))
    return {"modules": len(files), "source_bytes": sum(f.stat().st_size for f in files)}


def git_revision() -> str | None:
    """``git describe``; in containers without ``.git``, ``COSMOVARS_GIT_REV`` if set."""
    if rev := os.environ.get("COSMOVARS_GIT_REV"):
        return rev
    try:
        out = subprocess.run(
            ["git", "describe", "--always", "--dirty"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def run(names: list[str], *, repeats: int, footprint: bool) -> dict[str, Any]:
    report: dict[str, Any] = {
        "meta": {
            "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "git": git_revision(),
            "milestone": CURRENT_MILESTONE,
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "repeats": repeats,
        },
        "package": package_size(),
        "workloads": {},
    }
    if footprint:
        report["import"] = import_footprint()
    for name in names:
        print(f"… {name}", file=sys.stderr, flush=True)
        report["workloads"][name] = run_workload(WORKLOADS[name](), repeats=repeats)
    return report


# --- presentation ---------------------------------------------------------------------


def flatten(report: dict[str, Any]) -> dict[str, float]:
    """Numeric metrics as ``section.metric`` keys, for printing and comparing."""
    out: dict[str, float] = {}

    def walk(prefix: str, value: Any) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                walk(f"{prefix}.{k}" if prefix else k, v)
        elif isinstance(value, int | float) and not isinstance(value, bool):
            out[prefix] = float(value)

    for key in ("package", "import", "workloads"):
        if key in report:
            walk(key, report[key])
    return {k: v for k, v in out.items() if ".spec." not in k and not k.endswith("repeats")}


def kind(metric: str) -> str:
    if metric.endswith(("_s", "_us")):
        return "time"
    if "bytes" in metric:
        return "bytes"
    return "count"


def fmt(metric: str, value: float) -> str:
    if metric.endswith("_us"):
        return f"{value:,.2f} µs"
    if metric.endswith("_s"):
        return f"{value * 1e3:,.2f} ms"
    if "bytes" in metric:
        return f"{value / 1024:,.1f} KiB" if abs(value) >= 1024 else f"{value:,.0f} B"
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"


def render(report: dict[str, Any], baseline: dict[str, Any] | None) -> str:
    current = flatten(report)
    base = flatten(baseline) if baseline else {}
    lines = []
    meta = report["meta"]
    lines.append(
        f"cosmovars {meta['milestone']} · git {meta['git']} · Python {meta['python']}"
        f" · {meta['platform']}"
    )
    if baseline:
        bm = baseline["meta"]
        lines.append(f"compared with: git {bm['git']} · {bm['date']} · {bm['platform']}")
    for name, w in report["workloads"].items():
        for section in ("time", "memory"):
            if w[section].get("status") == "planned":
                lines.append(f"[{name}] {section}: planned ({w[section]['reason']})")
    width = max((len(k) for k in current), default=10)
    lines.append("")
    for metric, value in current.items():
        row = f"{metric:<{width}}  {fmt(metric, value):>16}"
        if base.get(metric):
            delta = (value - base[metric]) / abs(base[metric])
            flag = " !" if delta > THRESHOLDS[kind(metric)] else ""
            row += f"  {delta:+8.1%}{flag}"
        lines.append(row)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workloads", nargs="*", help=f"default: all ({', '.join(WORKLOADS)})")
    parser.add_argument("-r", "--repeats", type=int, default=5)
    parser.add_argument("--save", metavar="NAME", help="also save as NAME")
    parser.add_argument("--compare", metavar="NAME", help="compare with NAME")
    parser.add_argument("--no-import", action="store_true", help="skip the import footprint")
    parser.add_argument("--cprofile", type=int, metavar="TOP", help="profile; print TOP functions")
    parser.add_argument("--json", action="store_true", help="print the raw JSON report")
    args = parser.parse_args(argv)
    names = args.workloads or list(WORKLOADS)
    if unknown := set(names) - set(WORKLOADS):
        parser.error(f"unknown workloads: {', '.join(sorted(unknown))}")

    if args.cprofile:
        for name in names:
            print(f"## {name}\n{profile_workload(WORKLOADS[name](), args.cprofile)}")
        return 0

    report = run(names, repeats=args.repeats, footprint=not args.no_import)
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2)
    (OUT / "latest.json").write_text(text, encoding="utf-8")
    if args.save:
        (OUT / f"{args.save}.json").write_text(text, encoding="utf-8")
    with (OUT / "history.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(report) + "\n")

    baseline = None
    if args.compare:
        baseline = json.loads((OUT / f"{args.compare}.json").read_text(encoding="utf-8"))
    print(text if args.json else render(report, baseline))
    return 0


if __name__ == "__main__":
    sys.exit(main())
