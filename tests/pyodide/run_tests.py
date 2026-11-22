"""Test suite of the core inside pyodide (see run.mjs and the Dockerfile).

The repository is mounted read-only at ``/repo``: cosmovars is imported from its
sources, without installing it, and no bytecode is written. Left out: threads
(``tests/concurrency``, pyodide has none), subprocesses (``tests/architecture``), the
service (``tests/service``: the extra ``service``, outside REQ-NFR-005, which covers the
core in library mode) and performance budgets (``tests/performance``,
not comparable). Extras are not installed, so their tests are skipped. Property tests
run a fifth of their examples: the code is the same as on CPython, which runs them all;
here they check the platform (it was 36 s of 83).
"""

from __future__ import annotations

import os
import platform
import sys

sys.dont_write_bytecode = True
os.environ["COSMOVARS_EXAMPLES_SCALE"] = "0.2"
sys.path[:0] = ["/repo/src", "/repo"]
os.chdir("/repo")

import pytest  # noqa: E402

print(platform.system(), platform.machine(), sys.version.split()[0])
exit_code = int(
    pytest.main(
        [
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/unit",
            "tests/golden",
            "tests/property",
            "tests/versioning",
            "tests/examples",
        ]
    )
)
