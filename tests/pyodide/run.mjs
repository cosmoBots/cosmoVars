// Run the test suite inside pyodide (CPython on WebAssembly), in Node.
//
//   node run.mjs --prepare  download what the tests need (image build time, with network)
//   node run.mjs <script>   mount the repository at /repo and run <script> (no network);
//                           the exit code is the script's global `exit_code`
//
// pytest comes with the pyodide distribution; hypothesis does not, so its wheels (pinned
// by the HYPOTHESIS and SORTEDCONTAINERS variables, as in uv.lock) are downloaded from
// PyPI and installed with micropip from the local copy. Used by tests/pyodide/Dockerfile
// (docs/testing.md, REQ-NFR-005).
import { loadPyodide } from "pyodide";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";

const PACKAGES = ["pytest", "packaging", "micropip"];
const WHEELS = "/pyodide/wheels";
const PYPI = [
  ["hypothesis", process.env.HYPOTHESIS],
  ["sortedcontainers", process.env.SORTEDCONTAINERS],
];

async function downloadWheels() {
  mkdirSync(WHEELS, { recursive: true });
  for (const [name, version] of PYPI) {
    if (!version) throw new Error(`no version given for ${name}`);
    const release = await (await fetch(`https://pypi.org/pypi/${name}/${version}/json`)).json();
    // A pure-Python wheel, or else the one built for pyodide (hypothesis ships both kinds).
    const wheel =
      release.urls.find((u) => u.filename.endsWith("-none-any.whl")) ??
      release.urls.find((u) => u.filename.endsWith("_wasm32.whl"));
    if (!wheel) throw new Error(`no pure-Python or pyodide wheel for ${name} ${version}`);
    const data = Buffer.from(await (await fetch(wheel.url)).arrayBuffer());
    writeFileSync(`${WHEELS}/${wheel.filename}`, data);
    console.log(`downloaded ${wheel.filename}`);
  }
}

process.on("uncaughtException", (error) => {
  // pyodide errors print its minified source first: show only the message.
  console.log("Error:", String(error.message ?? error).slice(-3000));
  process.exit(1);
});

const start = performance.now();
const py = await loadPyodide();
await py.loadPackage(PACKAGES, { messageCallback: () => {} });

const [script] = process.argv.slice(2);
if (script === "--prepare") {
  await downloadWheels();
  process.exit(0);
}

py.FS.mkdir("/wheels");
py.mountNodeFS("/wheels", WHEELS);
const wheels = readdirSync(WHEELS).map((f) => `emfs:/wheels/${f}`);
await py.pyimport("micropip").install(wheels, { deps: false });
console.log(
  `pyodide ${py.version} (Python ${py.runPython("import sys; sys.version.split()[0]")}): ` +
    `ready in ${(performance.now() - start).toFixed(0)} ms`,
);

py.mountNodeFS("/repo", "/repo");
try {
  await py.runPythonAsync(readFileSync(script, "utf8"));
} catch (error) {
  console.log("Python error:", String(error.message ?? error).slice(-3000));
  process.exit(1);
}
process.exit(py.globals.get("exit_code") ?? 1);
