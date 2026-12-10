// PROTOTYPE (Stage 4 trial): breakpoints at function starts, handled by a worker thread that
// connects to the main thread's inspector (Session.connectToMainThread), so pauses during module
// evaluation are seen too. Calls only: the inspector has no "function returned" event.
//   PIPELENS_TRACE_TABLE=offsets.json node --import <this file> --import <loader> <entry>
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";
import { Session } from "node:inspector";
import { readFileSync, writeSync } from "node:fs";
import { pathToFileURL, fileURLToPath } from "node:url";
import { join } from "node:path";

if (isMainThread) {
  const worker = new Worker(fileURLToPath(import.meta.url), { workerData: { table: process.env.PIPELENS_TRACE_TABLE }, execArgv: [] });
  worker.on("error", (e) => writeSync(2, "inspector worker failed: " + e + "\n"));
  // Top-level await: the entry starts only once the breakpoints are set. (Atomics.wait here would
  // block the inspector messages the worker needs answered, and time out.)
  await new Promise((ok) => worker.once("message", ok));
  worker.unref();
} else {
  const table = JSON.parse(readFileSync(workerData.table, "utf8"));
  setInterval(() => {}, 1 << 30); // a pending inspector reply does not keep a worker alive
  const session = new Session();
  session.connectToMainThread();
  const post = (method, params = {}) => new Promise((ok, no) => session.post(method, params, (e, r) => (e ? no(e) : ok(r))));
  const urls = new Set();
  const byBreakpoint = new Map();
  const t0 = performance.now();
  session.on("Debugger.paused", ({ params }) => {
    const row = byBreakpoint.get(params.hitBreakpoints?.[0]);
    if (row) {
      let depth = 0;
      for (const f of params.callFrames) if (urls.has(f.url)) depth++;
      for (let a = params.asyncStackTrace; a; a = a.parent) depth += a.callFrames.filter((f) => urls.has(f.url)).length;
      const top = params.callFrames[0].location;
      writeSync(2, `call ${"  ".repeat(Math.max(0, depth - 1))}${row.name} ${row.file}:${top.lineNumber + 1} t_us=${Math.round((performance.now() - t0) * 1000)}\n`);
    }
    session.post("Debugger.resume");
  });
  await post("Debugger.enable");
  await post("Debugger.setAsyncCallStackDepth", { maxDepth: 64 });
  for (const [file, rows] of Object.entries(table.files)) {
    const url = pathToFileURL(join(table.root, file)).href;
    urls.add(url);
    const bytes = readFileSync(join(table.root, file));
    for (const row of rows) {
      const before = bytes.subarray(0, row.open + 1).toString("utf8");
      const lineNumber = before.split("\n").length - 1;
      const columnNumber = before.length - before.lastIndexOf("\n") - 1;
      const r = await post("Debugger.setBreakpointByUrl", { url, lineNumber, columnNumber });
      byBreakpoint.set(r.breakpointId, { ...row, file });
    }
  }
  parentPort.postMessage("ready");
}
