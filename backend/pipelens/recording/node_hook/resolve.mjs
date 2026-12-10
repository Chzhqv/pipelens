// pipelens TypeScript resolver for recorded Node runs (plan "stage 4", decision 3). No dependency.
//
// Loaded through NODE_OPTIONS right after record.mjs, so a project that is normally started with
// tsx runs under plain Node 22.15+ (which strips types itself). It does what tsx does for most
// projects, and nothing else:
// - extensionless relative imports (./bot -> ./bot.ts, ./lib -> ./lib/index.ts);
// - the "paths" aliases of the tsconfig.json in the current folder (@lib/* -> src/lib/*);
// - a .ts file that uses import/export AND require() gets a require made with createRequire,
//   prepended on its first line, so no line number moves.
// Files in node_modules are left to Node. Without PIPELENS_REC_DIR it does nothing.
import { registerHooks } from "node:module";
import { readFileSync, existsSync, statSync } from "node:fs";
import { dirname, join, resolve as resolvePath } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ESM_SYNTAX = /^\s*(import\s[^(]|export\s)/m;
const EXTENSIONS = [".ts", ".tsx", ".mts", ".cts", ".js", ".mjs", ".cjs"];

function readTsconfigPaths(root) {
  try {
    const file = join(root, "tsconfig.json");
    if (!existsSync(file)) return [];
    const text = readFileSync(file, "utf8")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/^\s*\/\/.*$/gm, "")
      .replace(/,(\s*[}\]])/g, "$1");
    const options = JSON.parse(text).compilerOptions ?? {};
    const base = resolvePath(root, options.baseUrl ?? ".");
    return Object.entries(options.paths ?? {}).map(([pattern, targets]) => ({
      prefix: pattern.replace(/\*$/, ""),
      star: pattern.endsWith("*"),
      targets: targets.map((t) => resolvePath(base, t)),
    }));
  } catch {
    return [];
  }
}

function existingFile(path) {
  const candidates = [path, ...EXTENSIONS.map((e) => path + e), ...EXTENSIONS.map((e) => join(path, "index" + e))];
  // "./x.js" written in TypeScript for a file that is really ./x.ts
  if (/\.(m|c)?js$/.test(path)) candidates.push(path.replace(/js$/, "ts"));
  for (const candidate of candidates) {
    if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  }
  return null;
}

const isOurs = (url) => url?.startsWith("file:") && !url.includes("/node_modules/");

function withFormat(result) {
  // A .ts file with import/export: say "module" up front, so Node does not first try CommonJS and warn.
  if (isOurs(result.url) && /\.(ts|mts)$/.test(result.url)) {
    try {
      if (ESM_SYNTAX.test(readFileSync(fileURLToPath(result.url), "utf8"))) return { ...result, format: "module-typescript" };
    } catch {
      // leave it to Node
    }
  }
  return result;
}

if (process.env.PIPELENS_REC_DIR) {
  const ALIASES = readTsconfigPaths(process.cwd());

  function resolveTs(specifier, context, nextResolve) {
    for (const alias of ALIASES) {
      if (alias.star ? specifier.startsWith(alias.prefix) : specifier === alias.prefix) {
        for (const target of alias.targets) {
          const found = existingFile(target.replace(/\*$/, specifier.slice(alias.prefix.length)));
          if (found) return { url: pathToFileURL(found).href, shortCircuit: true };
        }
      }
    }
    if ((specifier.startsWith("./") || specifier.startsWith("../")) && isOurs(context.parentURL)) {
      const wanted = resolvePath(dirname(fileURLToPath(context.parentURL)), specifier);
      const found = existingFile(wanted);
      if (found && found !== wanted) return { url: pathToFileURL(found).href, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  }

  function resolve(specifier, context, nextResolve) {
    return withFormat(resolveTs(specifier, context, nextResolve));
  }

  function load(url, context, nextLoad) {
    const result = nextLoad(url, context);
    if (!isOurs(url) || !/\.(ts|mts)$/.test(url)) return result;
    let source = String(result.source ?? readFileSync(fileURLToPath(url), "utf8"));
    if (!ESM_SYNTAX.test(source)) return result;
    if (/\brequire\s*\(/.test(source) && !/\b(const|let|var|function)\s+require\b/.test(source)) {
      source =
        'import { createRequire as __pipelensCreateRequire } from "node:module"; const require = __pipelensCreateRequire(import.meta.url); ' +
        source;
    }
    return { ...result, format: "module-typescript", source, shortCircuit: true };
  }

  registerHooks({ resolve, load });
}
