#!/bin/sh
# Run the units spike in pyodide (Node, inside Docker). From the repository root:
#   sh spikes/units/pyodide/run.sh
# On Git Bash for Windows, prefix with MSYS_NO_PATHCONV=1.
set -e
PYODIDE_VERSION=314.0.7
docker run --rm -v "$(pwd):/repo:ro" node:22-slim sh -c "
  mkdir /h && cd /h && cp /repo/spikes/units/pyodide/run.mjs . &&
  npm i -s --no-audit --no-fund pyodide@$PYODIDE_VERSION > /dev/null 2>&1 &&
  P=/repo/spikes/units/pyodide &&
  echo '## native: probes and timings' && node run.mjs \$P/native_probe.py &&
  echo '## native: port tests' && node run.mjs \$P/port_tests.py pytest,packaging &&
  echo '## pint: port tests' && SPIKE_THIRD_BACKEND=pint node run.mjs \$P/port_tests.py pytest,packaging pint &&
  echo '## astropy: port tests' && SPIKE_THIRD_BACKEND=astropy node run.mjs \$P/port_tests.py pytest,packaging,astropy pint &&
  echo '## imports' && node run.mjs \$P/imports.py astropy pint
"
