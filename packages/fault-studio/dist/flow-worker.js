// A module worker: importScripts cannot load this version of Pyodide.
// Runs FaultSim, the time bound and the proof in the browser, for flow.html without the local service. Python comes from Pyodide.

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
let flow;

async function start() {
  const { loadPyodide } = await import(PYODIDE + "pyodide.mjs");
  const [python, tools] = await Promise.all([loadPyodide({ indexURL: PYODIDE }), fetch("flow-tools.zip")]);
  if (!tools.ok) throw new Error("flow-tools.zip is missing");
  const zip = await tools.arrayBuffer();
  await python.loadPackage("numpy");
  python.unpackArchive(zip, "zip", { extractDir: "/tools" });
  python.runPython("import sys\nsys.path[:0] = ['/tools/packages/fault-studio']\nimport json\nimport browser_flow\nflow = browser_flow.Flow()\n" +
    "def call(name, args):\n    return json.dumps(getattr(flow, name)(*json.loads(args)))");
  flow = python.globals.get("call");
  return python.runPython("json.dumps(flow.report)");
}

onmessage = async ({ data: { id, name, args } }) => {
  try {
    const answer = name === "start" ? await start() : flow(name, JSON.stringify(args));
    postMessage({ id, answer: JSON.parse(answer) });
  } catch (error) {
    postMessage({ id, error: String(error).slice(-600) });
  }
};
