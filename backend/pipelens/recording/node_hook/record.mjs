// pipelens call recorder for Node, child side (plan "stage 4", decisions 1-5 and 9). No dependency.
//
// pipelens puts this file first in NODE_OPTIONS (--import), so it runs in every Node process the
// command starts. Without PIPELENS_REC_DIR it does nothing at all. Needs Node 22.15+
// (module.registerHooks: one synchronous hook chain for import AND require).
//
// Load-time instrumentation: for a file of the offset table (written by the backend from a fresh
// tree-sitter parse), inside the project folder, not in node_modules, whose sha256 still matches,
// the load hook inserts on the lines of the body's braces (so no line moves):
//   function f(a) {BODY}        -> function f(a) {return __pl$.run(7,()=>{BODY});}
//   async function f(a) {BODY}  -> {return __pl$.runAsync(7,async()=>{BODY});}
//   (a) => EXPR                 -> (a) => __pl$.run(7,()=>(EXPR))
//   generators                  -> {const __f=__pl$.enter(7);try{BODY}catch(e){...;throw e}finally{__pl$.exit(__f)}}
// An arrow keeps this, arguments, super and new.target, so bodies behave the same. Depth and the
// calling function come from AsyncLocalStorage, so overlapping async calls nest right. An async
// function returns when its promise settles.
//
// Events go to <PIPELENS_REC_DIR>/<pid>.jsonl as JSON lines (the same short keys as the Python hook,
// plus "i" = call id, "p" = parent call id, "fid" = fact id). With previews off (the default) no
// argument, result, error message or URL is ever looked at: only names, lines and times leave the
// process. TypeScript that type stripping cannot handle (enum, namespace, parameter properties) is
// left alone with a warning.
import { registerHooks, stripTypeScriptTypes } from "node:module";
import { AsyncLocalStorage } from "node:async_hooks";
import { readFileSync, openSync, writeSync, realpathSync } from "node:fs";
import { relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { performance } from "node:perf_hooks";
import { createHash } from "node:crypto";
import { isMainThread, threadId } from "node:worker_threads";
import { inspect } from "node:util";
import diagnostics from "node:diagnostics_channel";

const env = process.env;
const OUT_DIR = env.PIPELENS_REC_DIR;
if (OUT_DIR && env.PIPELENS_REC_TABLE && !globalThis.__pl$) {
  try {
    install();
  } catch {
    // never break the program because of the recorder
  }
}

function install() {
  const table = JSON.parse(readFileSync(env.PIPELENS_REC_TABLE, "utf8"));
  const root = realpathSync(table.root);
  const maxEvents = Number(env.PIPELENS_REC_MAX || 200000);
  const maxDepth = Number(env.PIPELENS_REC_DEPTH || 200);
  const previews = env.PIPELENS_REC_PREVIEWS === "1";
  const t0Us = Number(BigInt(env.PIPELENS_REC_T0 || "0") / 1000n) || Math.round((performance.timeOrigin + performance.now()) * 1000);
  const secrets = (env.PIPELENS_REC_MASK || "").split(",").filter(Boolean).map((n) => env[n] || "").filter((v) => v.length >= 4);
  const PREVIEW_CHARS = 80;
  const out = openSync(`${OUT_DIR}/${process.pid}.jsonl`, "a");
  const nowUs = () => Math.round((performance.timeOrigin + performance.now()) * 1000) - t0Us;

  let buffer = [];
  let lastFlush = performance.now();
  // The timer below cannot run while the program computes, so a call before a long computation would stay
  // unseen until its end. So write at once while that is cheap: writing may use 1 % of the time, and at
  // most 2 ms of it are saved up for a burst. Beyond that, events wait for a full buffer or 0.1 s.
  const WRITE_SHARE = 0.01;
  const MAX_CREDIT_MS = 2;
  let credit = MAX_CREDIT_MS;
  let lastWrite = lastFlush;
  const state = { count: 0, depthDrop: 0, limitDrop: 0, nextId: 1, dead: false };
  const idBase = threadId * 100_000_000; // call ids stay unique across worker threads of one process

  function flush() {
    if (!buffer.length) return;
    const started = performance.now();
    const text = buffer.join("");
    buffer = [];
    try {
      writeSync(out, text);
    } catch {
      state.dead = true;
    }
    lastFlush = performance.now();
    credit -= lastFlush - started;
  }
  function write(obj) {
    buffer.push(JSON.stringify(obj) + "\n");
    const now = performance.now();
    credit = Math.min(MAX_CREDIT_MS, credit + (now - lastWrite) * WRITE_SHARE);
    lastWrite = now;
    if (credit > 0 || buffer.length >= 200 || now - lastFlush > 100) flush();
  }
  function summary() {
    if (state.depthDrop || state.limitDrop) write({ dd: state.depthDrop, ld: state.limitDrop });
    flush();
  }
  setInterval(flush, 100).unref();
  process.on("exit", summary);
  if (isMainThread) write({ proc: process.pid, ppid: process.ppid, t: nowUs(), main: 0 });
  else write({ thread: threadId, t: nowUs() });
  flush();

  // ------------------------------------------------------------------ previews (only when asked)
  const MASKS = [
    [/\b(?:sk|pk|rk|ghp|gho|ghs|xox[abprs]|AKIA|AIza)[-_A-Za-z0-9]{8,}/gi, "***"],
    [/(bearer\s+)[A-Za-z0-9._~+/=-]{6,}/gi, "$1***"],
    [/((?:api[_-]?key|token|secret|password|passwd|pwd|authorization|auth)['"]?\s*[:=]\s*['"]?)[^\s'",}]+/gi, "$1***"],
    [/(?<![A-Za-z0-9_+=-])(?=[A-Za-z0-9_+=-]*\d)(?=[A-Za-z0-9_+=-]*[A-Za-z])[A-Za-z0-9_+=-]{32,}/g, "***"],
  ];
  function maskCut(text) {
    for (const secret of secrets) text = text.split(secret).join("***");
    for (const [pattern, replacement] of MASKS) text = text.replace(pattern, replacement);
    text = text.split(/\s+/).filter(Boolean).join(" ");
    return text.length <= PREVIEW_CHARS ? text : text.slice(0, PREVIEW_CHARS - 1) + "…";
  }
  function show(value) {
    try {
      return inspect(value, { depth: 2, breakLength: Infinity, maxArrayLength: 10, maxStringLength: 120 });
    } catch {
      return "<?>";
    }
  }
  const argsPreview = (args) => (args ? maskCut(Array.from(args, show).join(", ")) : undefined);

  // ------------------------------------------------------------------ events
  const fns = []; // index -> row (with file)
  const als = new AsyncLocalStorage();
  let plainFrame = null; // generators: the innermost open generator frame (no async context of its own)

  const errorName = (e) => {
    try {
      return (e && e.constructor && e.constructor.name) || typeof e;
    } catch {
      return "Error";
    }
  };

  function current() {
    return plainFrame || als.getStore() || null;
  }

  function open(i, args) {
    const parent = current();
    const depth = parent ? parent.depth + 1 : 0;
    const frame = { i, depth, id: 0, parent };
    if (state.dead) return frame;
    if (depth >= maxDepth) {
      state.depthDrop++;
      return frame;
    }
    if (state.count >= maxEvents) {
      state.limitDrop++;
      return frame;
    }
    state.count++;
    frame.id = idBase + state.nextId++;
    const row = fns[i];
    let p = parent;
    while (p && !p.id) p = p.parent;
    const event = { k: "c", q: row.name, f: row.file, l: row.line, t: nowUs(), h: threadId, i: frame.id, fid: row.id };
    if (p) event.p = p.id;
    if (previews) {
      const text = argsPreview(args);
      if (text !== undefined) event.v = text;
    }
    write(event);
    return frame;
  }

  function close(frame, kind, value, error) {
    if (!frame.id || state.dead) return;
    const row = fns[frame.i];
    const event = { k: kind, q: row.name, f: row.file, l: row.end_line, t: nowUs(), h: threadId, i: frame.id };
    if (kind === "e") event.x = errorName(error);
    else if (previews) event.v = maskCut(show(value));
    write(event);
  }

  globalThis.__pl$ = {
    run(i, fn, args) {
      const frame = open(i, args);
      let value;
      try {
        value = als.run(frame, fn);
      } catch (e) {
        close(frame, "e", undefined, e);
        throw e;
      }
      close(frame, "r", value);
      return value;
    },
    runAsync(i, fn, args) {
      const frame = open(i, args);
      return als.run(frame, fn).then(
        (value) => {
          close(frame, "r", value);
          return value;
        },
        (e) => {
          close(frame, "e", undefined, e);
          throw e;
        },
      );
    },
    // generators: recorded at the first next(), returned when exhausted
    enter(i) {
      const frame = open(i);
      frame.outer = plainFrame;
      return frame;
    },
    fail(frame, e) {
      frame.failed = true;
      close(frame, "e", undefined, e);
    },
    exit(frame) {
      if (!frame.failed) close(frame, "r", undefined);
    },
  };

  // ------------------------------------------------------------------ instrumenting files
  function instrument(file, source) {
    const rows = table.files[file];
    const bytes = Buffer.from(source, "utf8");
    const inserts = []; // [offset, text]
    const wrap = (from, before, to, after) => {
      if (from === to) inserts.push([from, before + after]); // an empty body: one insert, or the two change places
      else inserts.push([from, before], [to, after]);
    };
    for (const row of rows) {
      const i = fns.push({ ...row, file }) - 1;
      const args = previews && !row.arrow ? ",arguments" : "";
      if (row.body === "block") {
        if (row.generator) {
          wrap(row.open + 1, `const __f=__pl$.enter(${i});try{`,
               row.close, "}catch(__e){__pl$.fail(__f,__e);throw __e}finally{__pl$.exit(__f)}");
        } else if (row.is_async) {
          wrap(row.open + 1, `return __pl$.runAsync(${i},async()=>{`, row.close, `}${args});`);
        } else {
          wrap(row.open + 1, `return __pl$.run(${i},()=>{`, row.close, `}${args});`);
        }
      } else if (row.body === "expr") {
        inserts.push([row.open, row.is_async ? `__pl$.runAsync(${i},async()=>(` : `__pl$.run(${i},()=>(`]);
        inserts.push([row.close, "))"]);
      }
    }
    inserts.sort((a, b) => b[0] - a[0]); // from the end, so earlier offsets stay valid
    const parts = [];
    let end = bytes.length;
    for (const [offset, text] of inserts) {
      parts.push(bytes.subarray(offset, end), Buffer.from(text));
      end = offset;
    }
    parts.push(bytes.subarray(0, end));
    return Buffer.concat(parts.reverse()).toString("utf8");
  }

  const warned = new Set();
  function warn(text) {
    if (warned.has(text)) return;
    warned.add(text);
    write({ w: text });
  }

  function load(url, context, nextLoad) {
    let result;
    try {
      result = nextLoad(url, context);
    } catch (error) {
      // Node itself refuses TypeScript it cannot strip (it checks while finding the module's format)
      if (error?.code === "ERR_UNSUPPORTED_TYPESCRIPT_SYNTAX" && url.startsWith("file:")) {
        try {
          const file = relative(root, realpathSync(fileURLToPath(url))).split(sep).join("/");
          if (!file.startsWith("..")) {
            warn(`${file} uses TypeScript that Node cannot strip (enum, namespace, parameter properties); its functions are not recorded.`);
            flush();
          }
        } catch {
          // nothing to add
        }
      }
      throw error;
    }
    if (state.dead || !url.startsWith("file:") || url.includes("/node_modules/")) return result;
    let path;
    try {
      path = realpathSync(fileURLToPath(url));
    } catch {
      return result;
    }
    const file = relative(root, path).split(sep).join("/");
    if (file.startsWith("..") || file.split("/").includes("node_modules") || !table.files[file]) return result;
    // The offsets are into the file as it was parsed: a changed file is not touched.
    const onDisk = readFileSync(path);
    if (createHash("sha256").update(onDisk).digest("hex") !== table.sha256[file]) {
      warn(`${file} changed since the recording started; its functions are not recorded.`);
      return result;
    }
    const text = onDisk.toString("utf8");
    if (/\.(ts|mts|cts)$/.test(file)) {
      const emitWarning = process.emitWarning; // stripTypeScriptTypes warns that it is experimental
      try {
        process.emitWarning = () => {};
        stripTypeScriptTypes(text, { mode: "strip" });
      } catch {
        process.emitWarning = emitWarning;
        warn(`${file} uses TypeScript that Node cannot strip (enum, namespace, parameter properties); its functions are not recorded.`);
        return result;
      }
      process.emitWarning = emitWarning;
    }
    if (result.source != null && Buffer.from(result.source).toString("utf8") !== text) return result; // another hook changed it
    try {
      return { ...result, source: instrument(file, text) };
    } catch {
      return result;
    }
  }
  registerHooks({ load });

  // ------------------------------------------------------------------ external calls (previews only)
  if (previews) {
    const external = (method, url) => {
      try {
        const parsed = new URL(url);
        const caller = current();
        let p = caller;
        while (p && !p.id) p = p.parent;
        const event = { http: maskCut(`${String(method || "GET").toUpperCase()} ${parsed.host}${parsed.pathname}`), t: nowUs(), h: threadId };
        if (p) event.p = p.id;
        write(event);
      } catch {
        // not a URL we can read
      }
    };
    diagnostics.subscribe("undici:request:create", ({ request }) => external(request.method, `${request.origin}${request.path}`));
    diagnostics.subscribe("http.client.request.start", ({ request }) =>
      external(request.method, `${request.protocol}//${request.host}${request.path}`),
    );
  }
}
