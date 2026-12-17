"use strict";
// Asks the TypeScript compiler which project function each call means.
//
// Request (JSON on stdin):  { root, files: [rel...], tsconfig?: rel, configs?: [rel...], deadline_ms?: n }
// Answer (JSON on stdout):  { calls: [...], stats: {...}, notes: [...] }
//
// Safe by construction: the compiler host can read only the listed project files, the listed
// tsconfig files and TypeScript's own lib.*.d.ts files. It never writes, never loads node_modules,
// plugins or config code, and never starts another process. Types of packages that are not
// listed are "any", so a call into one has no answer. Paths in the answer are relative to root.
const fs = require("fs");
const path = require("path");
const ts = require("./node_modules/typescript/lib/typescript.js");

const MAX_FILE_BYTES = 2000000;
const KEPT_OPTIONS = [
  "baseUrl", "paths", "jsx", "target", "lib", "experimentalDecorators", "emitDecoratorMetadata",
  "useDefineForClassFields", "strict", "strictNullChecks", "noImplicitAny", "esModuleInterop",
  "allowSyntheticDefaultImports", "allowImportingTsExtensions", "verbatimModuleSyntax", "rootDirs",
];
const started = Date.now();

function readRequest() {
  return JSON.parse(fs.readFileSync(0, "utf8"));
}

function main(req) {
  const root = path.resolve(req.root);
  const allowed = new Map(); // absolute path -> relative path
  const dirs = new Set([root]);
  const notes = [];
  for (const rel of [...new Set(req.files)].sort()) {
    const abs = path.resolve(root, rel);
    if (!abs.startsWith(root + path.sep)) { notes.push("file outside the project ignored"); continue; }
    try {
      const info = fs.lstatSync(abs);
      if (!info.isFile() || info.isSymbolicLink() || info.size > MAX_FILE_BYTES) continue;
    } catch { continue; }
    allowed.set(abs, rel.split(path.sep).join("/"));
    for (let dir = path.dirname(abs); dir.length >= root.length; dir = path.dirname(dir)) dirs.add(dir);
  }
  const configs = new Set((req.configs || []).map((rel) => path.resolve(root, rel)).filter((p) => p.startsWith(root + path.sep)));
  const libDir = path.dirname(ts.getDefaultLibFilePath({}));
  const isLib = (p) => path.dirname(p) === libDir && /^lib\..*\.d\.ts$/.test(path.basename(p));
  const read = (p, set) => {
    if (!(set.has(p) || isLib(p))) return undefined;
    try { return fs.readFileSync(p, "utf8"); } catch { return undefined; }
  };
  const host = {
    getSourceFile(name, languageVersion) {
      const text = read(name, allowed);
      return text === undefined ? undefined : ts.createSourceFile(name, text, languageVersion, true);
    },
    getDefaultLibFileName: (options) => ts.getDefaultLibFilePath(options),
    getDefaultLibLocation: () => libDir,
    writeFile() { throw new Error("the checker never writes"); },
    getCurrentDirectory: () => root,
    getDirectories: () => [],
    getCanonicalFileName: (name) => name,
    useCaseSensitiveFileNames: () => true,
    getNewLine: () => "\n",
    fileExists: (p) => allowed.has(p) || (isLib(p) && fs.existsSync(p)),
    readFile: (p) => read(p, allowed),
    directoryExists: (p) => dirs.has(p) || p === libDir,
    realpath: (p) => p,
  };

  const options = compilerOptions(req, root, configs, notes);
  const rootNames = [...allowed.keys()];
  const program = ts.createProgram({ rootNames, options, host });
  const checker = program.getTypeChecker();
  const analysis = new Analysis(program, checker, root, allowed, !!req.explain);
  const calls = [];
  const stats = { files: allowed.size, calls_seen: 0, calls_answered: 0 };
  const analyze = req.analyze ? new Set(req.analyze) : null; // answer only for these files (all are in the program)
  const deadline = req.deadline_ms ? started + req.deadline_ms : Infinity;
  for (const sf of program.getSourceFiles()) {
    if (!allowed.has(sf.fileName) || sf.isDeclarationFile || (analyze && !analyze.has(allowed.get(sf.fileName)))) continue;
    if (Date.now() > deadline) { stats.partial = "time"; break; }
    analysis.scan(sf, calls, stats);
  }
  calls.sort((a, b) => a.file < b.file ? -1 : a.file > b.file ? 1 : a.line - b.line || a.col - b.col || (a.kind < b.kind ? -1 : a.kind > b.kind ? 1 : 0));
  stats.calls_answered = calls.length;
  stats.seconds = (Date.now() - started) / 1000;
  stats.max_rss_kb = process.resourceUsage().maxRSS;
  stats.typescript = ts.version;
  return { calls, stats, notes: [...new Set(notes)].sort() };
}

function compilerOptions(req, root, configs, notes) {
  const kept = {};
  if (req.tsconfig) {
    const configPath = path.resolve(root, req.tsconfig);
    const readConfig = (p) => (configs.has(p) ? fs.readFileSync(p, "utf8") : undefined);
    const text = readConfig(configPath);
    if (text === undefined) notes.push("tsconfig not readable");
    else {
      const parsed = ts.parseConfigFileTextToJson(configPath, text);
      const content = ts.parseJsonConfigFileContent(parsed.config || {}, {
        useCaseSensitiveFileNames: true, readDirectory: () => [], fileExists: (p) => configs.has(p), readFile: readConfig,
      }, path.dirname(configPath), undefined, configPath);
      for (const name of KEPT_OPTIONS) if (content.options[name] !== undefined) kept[name] = content.options[name];
      if (content.errors.some((e) => e.code !== 18003)) notes.push("tsconfig partly read: " + content.errors.filter((e) => e.code !== 18003).map((e) => ts.flattenDiagnosticMessageText(e.messageText, " ")).join("; ").slice(0, 200));
    }
  }
  return {
    ...kept, noEmit: true, allowJs: true, checkJs: false, skipLibCheck: true, types: [], noResolve: false,
    module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler, resolveJsonModule: false,
    allowImportingTsExtensions: true, noLib: false,
  };
}

const FN_KINDS = new Set([
  ts.SyntaxKind.FunctionDeclaration, ts.SyntaxKind.MethodDeclaration, ts.SyntaxKind.Constructor,
  ts.SyntaxKind.GetAccessor, ts.SyntaxKind.SetAccessor, ts.SyntaxKind.FunctionExpression, ts.SyntaxKind.ArrowFunction,
]);
const isFnValue = (n) => n && (n.kind === ts.SyntaxKind.ArrowFunction || n.kind === ts.SyntaxKind.FunctionExpression);

class Analysis {
  constructor(program, checker, root, allowed, explain) {
    Object.assign(this, { program, checker, root, allowed, explain });
    this.classes = null;
    this.ancestorCache = new Map();
  }

  // ---- names in the parser's own scheme

  keyText(name) {
    if (!name) return null;
    if (ts.isIdentifier(name) || ts.isPrivateIdentifier(name) || ts.isStringLiteral(name) || ts.isNumericLiteral(name)) return name.text;
    return null;
  }

  className(cls) {
    if (cls.name) return cls.name.text;
    const p = cls.parent;
    return p && ts.isVariableDeclaration(p) && ts.isIdentifier(p.name) ? p.name.text : null;
  }

  /** The qualname of a declaration that holds a function body, or null. */
  qualname(decl) {
    switch (decl.kind) {
      case ts.SyntaxKind.FunctionDeclaration:
        return decl.body && decl.name ? decl.name.text : null;
      case ts.SyntaxKind.Constructor: {
        const cls = this.className(decl.parent);
        return decl.body && cls ? cls + ".constructor" : null;
      }
      case ts.SyntaxKind.MethodDeclaration:
      case ts.SyntaxKind.GetAccessor:
      case ts.SyntaxKind.SetAccessor: {
        if (!decl.body) return null;
        const key = this.keyText(decl.name);
        if (key === null) return null;
        if (ts.isClassLike(decl.parent)) {
          const cls = this.className(decl.parent);
          return cls ? cls + "." + key : null;
        }
        return this.objectName(decl.parent, key);
      }
      case ts.SyntaxKind.VariableDeclaration:
        return ts.isIdentifier(decl.name) && isFnValue(decl.initializer) ? decl.name.text : null;
      case ts.SyntaxKind.PropertyDeclaration: {
        const key = this.keyText(decl.name);
        const cls = ts.isClassLike(decl.parent) ? this.className(decl.parent) : null;
        return key !== null && cls && isFnValue(decl.initializer) ? cls + "." + key : null;
      }
      case ts.SyntaxKind.PropertyAssignment: {
        const key = this.keyText(decl.name);
        return key !== null && isFnValue(decl.initializer) ? this.objectName(decl.parent, key) : null;
      }
      default:
        return null;
    }
  }

  objectName(literal, key) {
    const holder = literal && literal.parent;
    return holder && ts.isVariableDeclaration(holder) && ts.isIdentifier(holder.name) ? holder.name.text + "." + key : null;
  }

  /** The qualname of the function around a node ("<module>" at the top level). */
  callerOf(node) {
    for (let p = node.parent; p; p = p.parent) {
      if (FN_KINDS.has(p.kind) || ts.isPropertyDeclaration(p)) {
        const own = p.kind === ts.SyntaxKind.ArrowFunction || p.kind === ts.SyntaxKind.FunctionExpression ? this.namedValue(p) : this.qualname(p);
        if (own) return own;
      }
    }
    return "<module>";
  }

  namedValue(fn) {
    const p = fn.parent;
    return p && [ts.SyntaxKind.VariableDeclaration, ts.SyntaxKind.PropertyDeclaration, ts.SyntaxKind.PropertyAssignment].includes(p.kind) ? this.qualname(p) : null;
  }

  // ---- targets

  target(decl) {
    const file = this.allowed.get(decl.getSourceFile().fileName);
    const name = file !== undefined ? this.qualname(decl) : null;
    if (name === null) return null;
    const sf = decl.getSourceFile();
    return { file, qualname: name, line: sf.getLineAndCharacterOfPosition(decl.getStart(sf)).line + 1 };
  }

  /** Targets of a symbol: {targets, certain}. Interface and abstract methods fan out (uncertain). */
  fromSymbol(symbol, only) {
    const found = new Map();
    let fan = false;
    const add = (t) => { if (t) found.set(t.file + "\u0000" + t.qualname, t); };
    const visit = (decl, depth) => {
      if (depth > 4) return;
      if (only && decl.kind !== only) return;
      if (ts.isShorthandPropertyAssignment(decl)) {
        const value = this.checker.getShorthandAssignmentValueSymbol(decl);
        for (const d of (value && this.unalias(value).declarations) || []) visit(d, depth + 1);
        return;
      }
      const direct = this.target(decl);
      if (direct) return add(direct);
      const abstractLike = ts.isMethodSignature(decl) || (ts.isMethodDeclaration(decl) && !decl.body && ts.getCombinedModifierFlags(decl) & ts.ModifierFlags.Abstract) || (ts.isPropertySignature(decl) && decl.type && ts.isFunctionTypeNode(decl.type));
      if (abstractLike) {
        const key = this.keyText(decl.name);
        const owner = this.ownerSymbol(decl.parent);
        if (key !== null && owner) for (const t of this.implementations(owner, key)) { add(t); fan = true; }
      }
    };
    const decls = this.unalias(symbol).declarations || [];
    for (const decl of decls) visit(decl, 0);
    const targets = [...found.values()].sort((a, b) => a.file < b.file ? -1 : a.file > b.file ? 1 : a.line - b.line || (a.qualname < b.qualname ? -1 : 1));
    const outside = !targets.length && decls.length > 0 && decls.every((d) => this.program.isSourceFileDefaultLibrary(d.getSourceFile()));
    const why = targets.length || outside ? null : this.whyNot(symbol, decls);
    return { targets, certain: targets.length === 1 && !fan, outside, why };
  }

  /** Only for the measuring option: why a call has no project target. */
  whyNot(symbol, decls) {
    if (!decls.length) return "no-declaration";
    if (decls.some((d) => FN_KINDS.has(d.kind) || (ts.isVariableDeclaration(d) && isFnValue(d.initializer)))) return "closure";
    return "other:" + ts.SyntaxKind[decls[0].kind];
  }

  unalias(symbol) {
    return symbol.flags & ts.SymbolFlags.Alias ? this.checker.getAliasedSymbol(symbol) : symbol;
  }

  ownerSymbol(node) {
    return (ts.isInterfaceDeclaration(node) || ts.isClassLike(node)) && node.name ? this.checker.getSymbolAtLocation(node.name) : null;
  }

  allClasses() {
    if (this.classes) return this.classes;
    this.classes = [];
    const walk = (n) => { if (ts.isClassDeclaration(n) && n.name) this.classes.push(n); ts.forEachChild(n, walk); };
    for (const sf of this.program.getSourceFiles()) if (this.allowed.has(sf.fileName) && !sf.isDeclarationFile) walk(sf);
    return this.classes;
  }

  /** Every symbol a class or interface extends or implements, found through the heritage clauses. */
  ancestors(symbol, seen = new Set()) {
    if (seen.has(symbol)) return seen;
    seen.add(symbol);
    for (const decl of symbol.declarations || []) {
      for (const clause of (ts.isClassLike(decl) || ts.isInterfaceDeclaration(decl)) ? decl.heritageClauses || [] : []) {
        for (const type of clause.types) {
          const base = this.checker.getSymbolAtLocation(type.expression);
          if (base) this.ancestors(this.unalias(base), seen);
        }
      }
    }
    return seen;
  }

  implementations(owner, key) {
    const out = [];
    for (const cls of this.allClasses()) {
      const symbol = this.checker.getSymbolAtLocation(cls.name);
      if (!symbol || symbol === owner || !this.ancestors(symbol).has(owner)) continue;
      const member = this.checker.getPropertyOfType(this.checker.getDeclaredTypeOfSymbol(symbol), key);
      for (const decl of (member && member.declarations) || []) {
        const t = this.target(decl);
        if (t) out.push(t);
      }
    }
    return out;
  }

  // ---- the walk

  scan(sf, calls, stats) {
    const text = (node) => node.getText(sf).replace(/\s+/g, " ");
    const emit = (node, kind, label, result) => {
      if (!result.targets.length && !result.outside && !(this.explain && result.why)) return;
      const pos = sf.getLineAndCharacterOfPosition(node.getStart(sf));
      const answer = {
        file: this.allowed.get(sf.fileName), line: pos.line + 1, col: pos.character + 1, kind, text: label,
        caller: this.callerOf(node), certain: result.certain, targets: result.targets,
      };
      if (result.outside) answer.outside = true; // declared only in TypeScript's own lib files
      if (this.explain && result.why) answer.why = result.why;
      calls.push(answer);
    };
    const visit = (node) => {
      if (ts.isCallExpression(node)) {
        stats.calls_seen += 1;
        const callee = node.expression;
        if (callee.kind === ts.SyntaxKind.SuperKeyword) this.viaSignature(node, "call", "super", emit);
        else if (callee.kind !== ts.SyntaxKind.ImportKeyword) {
          const symbol = this.calleeSymbol(callee);
          if (symbol) emit(node, "call", text(callee), this.fromSymbol(symbol));
          else if (this.explain) emit(node, "call", text(callee), { targets: [], certain: false, why: this.whyNoSymbol(callee) });
        }
        this.handed(node.arguments, emit);
      } else if (ts.isNewExpression(node)) {
        stats.calls_seen += 1;
        this.viaSignature(node, "new", "new " + text(node.expression), emit);
        this.handed(node.arguments || [], emit);
      } else if (ts.isPropertyAccessExpression(node) && !this.isCallee(node)) {
        const setter = this.isWritten(node);
        const symbol = this.checker.getSymbolAtLocation(node.name);
        if (symbol && symbol.flags & ts.SymbolFlags.Accessor) {
          emit(node, setter ? "setter" : "getter", text(node), this.fromSymbol(symbol, setter ? ts.SyntaxKind.SetAccessor : ts.SyntaxKind.GetAccessor));
        }
      }
      ts.forEachChild(node, visit);
    };
    visit(sf);
  }

  whyNoSymbol(callee) {
    const type = this.checker.getTypeAtLocation(callee);
    return type.flags & ts.TypeFlags.Any ? "any" : "no-symbol";
  }

  isCallee(node) {
    let p = node.parent;
    while (p && (ts.isParenthesizedExpression(p) || ts.isNonNullExpression(p))) { node = p; p = p.parent; }
    return !!p && (ts.isCallExpression(p) || ts.isNewExpression(p)) && p.expression === node;
  }

  isWritten(node) {
    const p = node.parent;
    return (ts.isBinaryExpression(p) && p.left === node && p.operatorToken.kind >= ts.SyntaxKind.FirstAssignment && p.operatorToken.kind <= ts.SyntaxKind.LastAssignment)
      || ((ts.isPrefixUnaryExpression(p) || ts.isPostfixUnaryExpression(p)) && (p.operator === ts.SyntaxKind.PlusPlusToken || p.operator === ts.SyntaxKind.MinusMinusToken));
  }

  calleeSymbol(callee) {
    let e = callee;
    while (ts.isParenthesizedExpression(e) || ts.isNonNullExpression(e)) e = e.expression;
    if (ts.isIdentifier(e)) return this.checker.getSymbolAtLocation(e);
    if (ts.isPropertyAccessExpression(e)) return this.checker.getSymbolAtLocation(e.name);
    if (ts.isElementAccessExpression(e) && ts.isStringLiteralLike(e.argumentExpression)) return this.checker.getSymbolAtLocation(e.argumentExpression) || this.checker.getSymbolAtLocation(e);
    return null;
  }

  /** new C(...) and super(...): the constructor the compiler picked. */
  viaSignature(node, kind, label, emit) {
    const signature = this.checker.getResolvedSignature(node);
    const decl = signature && signature.declaration;
    const t = decl && ts.isConstructorDeclaration(decl) ? this.target(decl) : null;
    if (t) emit(node, kind, label, { targets: [t], certain: true });
    else if (decl && this.program.isSourceFileDefaultLibrary(decl.getSourceFile())) emit(node, kind, label, { targets: [], certain: false, outside: true });
    else if (this.explain) emit(node, kind, label, { targets: [], certain: false, why: decl ? "other:" + ts.SyntaxKind[decl.kind] : "any" });
  }

  /** A function given as a value, f(handler): only when it is exactly one project function. */
  handed(args, emit) {
    for (const arg of args) {
      if (!(ts.isIdentifier(arg) || ts.isPropertyAccessExpression(arg))) continue;
      const symbol = this.checker.getSymbolAtLocation(ts.isIdentifier(arg) ? arg : arg.name);
      if (!symbol || symbol.flags & ts.SymbolFlags.Accessor) continue;
      const result = this.fromSymbol(symbol);
      if (result.certain) emit(arg, "value", arg.getText().replace(/\s+/g, " "), result);
    }
  }
}

try {
  const req = readRequest();
  const result = main(req);
  process.stdout.write(JSON.stringify(result));
} catch (error) {
  process.stderr.write(String(error && error.stack ? error.stack : error).slice(0, 2000));
  process.exitCode = 2;
}
