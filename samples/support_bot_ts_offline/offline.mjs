// Offline launcher for samples/support_bot_ts: plain Node 22.18+ (type stripping on by
// default, module.registerHooks), no npm install, no network, no key.
//
// From the sample folder:
//   node --import ../support_bot_ts_offline/offline.mjs src/cli.ts Where is my order 1234?
//   node --import ../support_bot_ts_offline/offline.mjs src/server.ts
//
// What it does, all in this process:
// - bare imports of openai, ai, @ai-sdk/openai and express resolve to ./stubs (not node_modules,
//   which the repository's .gitignore hides);
// - TypeScript-style resolution that tsx would do: extensionless relative imports (./bot -> ./bot.ts)
//   and the tsconfig "paths" aliases (@lib/* -> src/lib/*) of the tsconfig.json in the current folder;
// - a .ts file that is ESM (import/export) but also calls require() gets a require made with
//   createRequire, prepended on its first line, so no line number moves;
// - globalThis.fetch answers the order API with a fixed status and refuses every other URL.
import { createRequire, registerHooks } from "node:module";
import { readFileSync, existsSync, statSync } from "node:fs";
import { dirname, join, resolve as resolvePath } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const STUBS = join(here, "stubs");
const STANDINS = new Set(["openai", "ai", "@ai-sdk/openai", "express"]);
const ESM_SYNTAX = /^\s*(import\s[^(]|export\s)/m;
const EXTENSIONS = [".ts", ".tsx", ".mts", ".cts", ".js", ".mjs", ".cjs"];

function readTsconfigPaths(root) {
  const file = join(root, "tsconfig.json");
  if (!existsSync(file)) return [];
  const text = readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  const options = JSON.parse(text).compilerOptions ?? {};
  const base = resolvePath(root, options.baseUrl ?? ".");
  return Object.entries(options.paths ?? {}).map(([pattern, targets]) => ({
    prefix: pattern.replace(/\*$/, ""),
    star: pattern.endsWith("*"),
    targets: targets.map((t) => resolvePath(base, t)),
  }));
}
const ALIASES = readTsconfigPaths(process.cwd());

function existingFile(path) {
  for (const candidate of [path, ...EXTENSIONS.map((e) => path + e), ...EXTENSIONS.map((e) => join(path, "index" + e))]) {
    if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  }
  return null;
}

function withFormat(result) {
  // A .ts file with import/export: say "module" up front, so Node does not first try CommonJS and warn.
  if (result.url?.startsWith("file:") && /\.(ts|mts)$/.test(result.url) && !result.url.includes("/node_modules/")) {
    const text = readFileSync(fileURLToPath(result.url), "utf8");
    if (ESM_SYNTAX.test(text)) return { ...result, format: "module-typescript" };
  }
  return result;
}

function resolve(specifier, context, nextResolve) {
  return withFormat(resolveTs(specifier, context, nextResolve));
}

function resolveTs(specifier, context, nextResolve) {
  const pkg = specifier.startsWith("@") ? specifier.split("/").slice(0, 2).join("/") : specifier.split("/")[0];
  if (STANDINS.has(pkg)) {
    return { url: pathToFileURL(join(STUBS, pkg, "index.js")).href, format: "commonjs", shortCircuit: true };
  }
  for (const alias of ALIASES) {
    if (alias.star ? specifier.startsWith(alias.prefix) : specifier === alias.prefix) {
      for (const target of alias.targets) {
        const found = existingFile(target.replace(/\*$/, specifier.slice(alias.prefix.length)));
        if (found) return { url: pathToFileURL(found).href, shortCircuit: true };
      }
    }
  }
  if ((specifier.startsWith("./") || specifier.startsWith("../")) && context.parentURL?.startsWith("file:")) {
    const wanted = resolvePath(dirname(fileURLToPath(context.parentURL)), specifier);
    const found = existingFile(wanted);
    if (found && found !== wanted) return { url: pathToFileURL(found).href, shortCircuit: true };
  }
  return nextResolve(specifier, context);
}


function load(url, context, nextLoad) {
  const result = nextLoad(url, context);
  if (!url.startsWith("file:") || url.includes("/node_modules/") || !/\.(ts|mts|tsx)$/.test(url)) return result;
  let source = String(result.source ?? readFileSync(fileURLToPath(url), "utf8"));
  if (!ESM_SYNTAX.test(source)) return result;
  if (/\brequire\s*\(/.test(source) && !/\b(const|let|var|function)\s+require\b/.test(source)) {
    source = 'import { createRequire as __pipelensCreateRequire } from "node:module"; const require = __pipelensCreateRequire(import.meta.url); ' + source;
  }
  return { ...result, format: "module-typescript", source, shortCircuit: true };
}

registerHooks({ resolve, load });

const ORDER_STATUS = { status: "shipped" };
globalThis.fetch = async function offlineFetch(input, init = {}) {
  const url = String(input instanceof URL ? input.href : input?.url ?? input);
  if (/\/orders\/[^/]+$/.test(new URL(url).pathname) && (init.method ?? "GET").toUpperCase() === "GET") {
    return new Response(JSON.stringify(ORDER_STATUS), { status: 200, headers: { "content-type": "application/json" } });
  }
  throw new TypeError("offline stand-in: no network for " + new URL(url).host);
};
