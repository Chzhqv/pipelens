// PROTOTYPE (Stage 4 trial): record calls of a Node project's own functions by load-time
// instrumentation. No parser and no dependency: the body offsets come from a JSON table the
// backend writes from the importer's tree-sitter facts (pipelens.recording.trial.offsets).
//
//   PIPELENS_TRACE_TABLE=offsets.json PIPELENS_TRACE_OUT=events.jsonl \
//     node --import <this file> [--import <project loader>] <entry>
//
// Needs Node 22.15+ (module.registerHooks: one synchronous hook chain for import AND require).
// Register it FIRST, so its load hook sees the file as it is on disk (the offsets are into that
// text); hooks registered later (a launcher's) then see the instrumented text.
//
// What is inserted (on the same lines as the body's braces, so no line moves):
//   function f(a) {BODY}  ->  function f(a) {return __pl$.run(7,()=>{BODY});}
//   async function f(a) {BODY}  ->  ... {return __pl$.runAsync(7,async()=>{BODY});}
//   (a) => EXPR  ->  (a) => __pl$.run(7,()=>(EXPR))
//   generators: {const __f=__pl$.enter(7);try{BODY}catch(e){__pl$.fail(__f,e);throw e}finally{__pl$.exit(__f)}}
// An arrow keeps this, arguments, super and new.target of the function around it, so the body
// behaves the same. PIPELENS_TRACE_MODE=counter uses the generator form for every function
// (a plain depth counter instead of AsyncLocalStorage: cheaper, but depth is wrong when async
// calls overlap).
import { registerHooks } from "node:module";
import { AsyncLocalStorage } from "node:async_hooks";
import { readFileSync, openSync, writeSync } from "node:fs";
import { relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { performance } from "node:perf_hooks";
import { createHash } from "node:crypto";

const table = JSON.parse(readFileSync(process.env.PIPELENS_TRACE_TABLE, "utf8"));
const root = table.root;
const out = openSync(process.env.PIPELENS_TRACE_OUT, "a");
const MODE = process.env.PIPELENS_TRACE_MODE === "counter" ? "counter" : "als";
const MAX_EVENTS = 20000;
const MAX_DEPTH = 200;
const fns = []; // index -> row
const t0 = performance.now();
let n = 0;
let counterDepth = 0;
const als = new AsyncLocalStorage();

function emit(kind, row, depth, extra) {
  if (n >= MAX_EVENTS || depth >= MAX_DEPTH) return;
  n += 1;
  const event = { n, kind, name: row.name, file: row.file, line: kind === "call" ? row.line : row.end_line,
    t_us: Math.round((performance.now() - t0) * 1000), depth, thread: 0, function: row.id, ...extra };
  writeSync(out, JSON.stringify(event) + "\n");
}

const errorName = (e) => (e && e.constructor && e.constructor.name) || typeof e;

function depthNow() {
  if (MODE === "counter") return counterDepth;
  const parent = als.getStore();
  return parent ? parent.depth + 1 : 0;
}

globalThis.__pl$ = {
  run(i, fn) {
    const frame = { depth: depthNow() };
    const row = fns[i];
    emit("call", row, frame.depth);
    let value;
    try {
      if (MODE === "counter") { counterDepth++; value = fn(); } else value = als.run(frame, fn);
    } catch (e) {
      emit("error", row, frame.depth, { error: errorName(e) });
      throw e;
    } finally {
      if (MODE === "counter") counterDepth--;
    }
    emit("return", row, frame.depth);
    return value;
  },
  runAsync(i, fn) {
    const parent = als.getStore();
    const frame = { depth: parent ? parent.depth + 1 : 0 };
    const row = fns[i];
    emit("call", row, frame.depth);
    return als.run(frame, fn).then(
      (value) => { emit("return", row, frame.depth); return value; },
      (e) => { emit("error", row, frame.depth, { error: errorName(e) }); throw e; },
    );
  },
  // generators (and every block body in counter mode): try/finally around the body.
  // In als mode a generator's callees are not nested under it (no new async context is entered).
  enter(i) {
    const frame = { i, depth: depthNow() };
    if (MODE === "counter") counterDepth++;
    emit("call", fns[i], frame.depth);
    return frame;
  },
  fail(frame, e) { frame.failed = true; emit("error", fns[frame.i], frame.depth, { error: errorName(e) }); },
  exit(frame) { if (MODE === "counter") counterDepth--; if (!frame.failed) emit("return", fns[frame.i], frame.depth); },
};

function instrument(file, source) {
  const rows = table.files[file];
  if (!rows || !rows.length) return null;
  const bytes = Buffer.from(source, "utf8");
  const inserts = []; // [offset, text]
  for (const row of rows) {
    const i = fns.push({ ...row, file }) - 1;
    const tryForm = MODE === "counter" || row.generator;
    if (row.body === "block") {
      if (tryForm) {
        inserts.push([row.open + 1, `const __f=__pl$.enter(${i});try{`]);
        inserts.push([row.close, "}catch(__e){__pl$.fail(__f,__e);throw __e}finally{__pl$.exit(__f)}"]);
      } else if (row.is_async) {
        inserts.push([row.open + 1, `return __pl$.runAsync(${i},async()=>{`]);
        inserts.push([row.close, "});"]);
      } else {
        inserts.push([row.open + 1, `return __pl$.run(${i},()=>{`]);
        inserts.push([row.close, "});"]);
      }
    } else if (row.body === "expr") {
      inserts.push([row.open, row.is_async ? `__pl$.runAsync(${i},async()=>(` : `__pl$.run(${i},()=>(`]);
      inserts.push([row.close, "))"]);
    }
  }
  inserts.sort((a, b) => b[0] - a[0]); // from the end, so earlier offsets stay valid
  let result = bytes;
  for (const [offset, text] of inserts) {
    result = Buffer.concat([result.subarray(0, offset), Buffer.from(text), result.subarray(offset)]);
  }
  return result.toString("utf8");
}

function load(url, context, nextLoad) {
  const result = nextLoad(url, context);
  if (!url.startsWith("file:") || url.includes("/node_modules/")) return result;
  const path = fileURLToPath(url);
  const file = relative(root, path).split(sep).join("/");
  if (file.startsWith("..") || !table.files[file]) return result;
  // The offsets are into the file as it was when the table was made: a changed file is not touched.
  const onDisk = readFileSync(path);
  if (createHash("sha256").update(onDisk).digest("hex") !== table.sha256?.[file]) {
    process.emitWarning(`pipelens: ${file} changed since the map was made; not recorded`);
    return result;
  }
  const source = onDisk.toString("utf8");
  const changed = instrument(file, source);
  return changed == null ? result : { ...result, source: changed };
}

registerHooks({ load });
