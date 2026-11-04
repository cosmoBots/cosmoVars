// Load pyodide in Node, mount the repository at /repo and run a Python script.
// Usage: node run.mjs <script.py> [loadPackage,names] [micropip,names]
import { loadPyodide } from "pyodide";
import { readFileSync } from "node:fs";

const [script, packages = "", pipPackages = ""] = process.argv.slice(2);
const start = performance.now();
const py = await loadPyodide({ env: { SPIKE_THIRD_BACKEND: process.env.SPIKE_THIRD_BACKEND ?? "" } });
console.log(`pyodide ${py.version}: runtime loaded in ${(performance.now() - start).toFixed(0)} ms`);
py.mountNodeFS("/repo", "/repo");

const quiet = { messageCallback: () => {} };
const installers = [
  ["loadPackage", packages, (names) => py.loadPackage(names, quiet)],
  ["micropip", pipPackages, async (names) => {
    await py.loadPackage("micropip", quiet);
    await py.pyimport("micropip").install(names);
  }],
];
for (const [label, names, install] of installers) {
  if (!names) continue;
  const t = performance.now();
  await install(names.split(","));
  console.log(`${label} ${names}: ${(performance.now() - t).toFixed(0)} ms`);
}
try {
  await py.runPythonAsync(readFileSync(script, "utf8"));
} catch (error) {
  console.log("Python error:", String(error.message ?? error).slice(-3000));
  process.exit(1);
}
