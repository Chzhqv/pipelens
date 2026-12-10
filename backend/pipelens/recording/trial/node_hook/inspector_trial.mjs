// PROTOTYPE (Stage 4 trial): the node:inspector methods, in-process, for comparison only.
//   PIPELENS_TRACE_TABLE=offsets.json PIPELENS_INSPECT=breakpoints|coverage|cpuprofile \
//     node --import <this file> --import <project loader> <entry>
// breakpoints: a breakpoint at each function's first statement; on each pause the function, its
//   line and the depth (project frames on the stack, async parents included) are printed, then resumed.
// coverage: Profiler precise coverage with call counts, printed at exit (counts, no order).
// cpuprofile: a sampled CPU profile (100 us), printed at exit as the project functions seen.
import { Session } from "node:inspector";
import { readFileSync, writeSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { join } from "node:path";
import { performance } from "node:perf_hooks";

const table = JSON.parse(readFileSync(process.env.PIPELENS_TRACE_TABLE, "utf8"));
const MODE = process.env.PIPELENS_INSPECT || "breakpoints";
const session = new Session();
session.connect();
const post = (method, params = {}) => {
  let out, err;
  session.post(method, params, (e, r) => { err = e; out = r; });
  if (err) throw err;
  return out;
};
const t0 = performance.now();
const urls = new Map(); // url -> file
const out = [];
const say = (line) => writeSync(2, line + "\n");

if (MODE === "breakpoints") {
  post("Debugger.enable");
  post("Debugger.setAsyncCallStackDepth", { maxDepth: 64 });
  const byBreakpoint = new Map();
  for (const [file, rows] of Object.entries(table.files)) {
    const url = pathToFileURL(join(table.root, file)).href;
    urls.set(url, file);
    const bytes = readFileSync(join(table.root, file));
    for (const row of rows) {
      const before = bytes.subarray(0, row.open + 1).toString("utf8");
      const lineNumber = before.split("\n").length - 1;
      const columnNumber = before.length - before.lastIndexOf("\n") - 1;
      const r = post("Debugger.setBreakpointByUrl", { url, lineNumber, columnNumber });
      byBreakpoint.set(r.breakpointId, { ...row, file });
    }
  }
  const projectFrames = (frames) => frames.filter((f) => urls.has(f.url ?? "")).length;
  session.on("Debugger.paused", ({ params }) => {
    const row = byBreakpoint.get(params.hitBreakpoints?.[0]);
    if (row) {
      const scripts = new Map();
      let depth = 0;
      for (const f of params.callFrames) if (urls.has(f.url)) depth++;
      for (let a = params.asyncStackTrace; a; a = a.parent) depth += a.callFrames.filter((f) => urls.has(f.url)).length;
      const top = params.callFrames[0].location;
      say(`call ${"  ".repeat(depth - 1)}${row.name} ${row.file}:${top.lineNumber + 1} t_us=${Math.round((performance.now() - t0) * 1000)}`);
    }
    session.post("Debugger.resume");
  });
} else if (MODE === "coverage") {
  post("Profiler.enable");
  post("Profiler.startPreciseCoverage", { callCount: true, detailed: false });
  process.on("exit", () => {
    const { result } = post("Profiler.takePreciseCoverage");
    for (const script of result) {
      if (!script.url.includes(table.root) || script.url.includes("node_modules")) continue;
      for (const fn of script.functions) if (fn.functionName && fn.ranges[0].count) say(`count ${fn.functionName} ${fn.ranges[0].count} ${script.url.slice(table.root.length + 8)}`);
    }
  });
} else {
  post("Profiler.enable");
  post("Profiler.setSamplingInterval", { interval: 100 });
  post("Profiler.start");
  process.on("exit", () => {
    const { profile } = post("Profiler.stop");
    const seen = new Map();
    for (const node of profile.nodes) {
      const cf = node.callFrame;
      if (cf.url.includes(table.root) && cf.functionName) seen.set(cf.functionName, (seen.get(cf.functionName) || 0) + node.hitCount);
    }
    say("sampled project functions: " + JSON.stringify([...seen]) + " samples=" + profile.samples.length);
  });
}
