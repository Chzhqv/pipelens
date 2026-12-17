"use strict";
// A test-only stand-in for the checker. The tests start it with the checker's own Node flags and
// environment and ask it to try what the real checker must never do, then say what happened.
const fs = require("fs");

const req = JSON.parse(fs.readFileSync(0, "utf8"));
const out = {};
const attempt = (name, fn) => {
  try { out[name] = { ok: true, value: fn() }; } catch (error) { out[name] = { ok: false, code: error.code || String(error.message).slice(0, 80) }; }
};
if (req.probe === "spin") { for (;;) { /* never ends */ } }
if (req.probe === "alloc") { const hold = []; for (;;) hold.push(new Array(1e6).fill(hold.length)); }
attempt("spawn", () => String(require("child_process").execSync("echo spawned")));
attempt("write", () => fs.writeFileSync(req.path, "x"));
attempt("read_outside", () => fs.readFileSync(req.path, "utf8").length);
out.env = Object.keys(process.env).sort();
process.stdout.write(JSON.stringify(out));
