/** A made-up project for tests: parts with files, files with functions, and calls in a fixed pattern. */
import type { ProjectGraph } from '../api/graph'

export function madeUpProject(sizes: number[] = [40, 12, 3], perFile = 30): ProjectGraph {
  const files: ProjectGraph['files'] = []
  const functions: ProjectGraph['functions'] = []
  const parts = sizes.map((size, p) => {
    const mine: string[] = []
    for (let i = 0; i < size; i++) {
      if (i % perFile === 0) {
        mine.push(`part${p}/file${mine.length}.py`)
        files.push({ path: mine.at(-1)!, part: p, language: 'python' })
      }
      functions.push({ id: `fn:${mine.at(-1)}:f${i}`, name: `f${i}`, file: files.length - 1, line: i * 10 + 1, end_line: i * 10 + 8, kind: 'function', on_map: true, entry: functions.length === 0, doc: '' })
    }
    return {
      key: `dir:part${p}`, name: `part${p}`, summary: '', kind: 'code' as const, origin: 'folder' as const, files: mine,
      counts: { files: mine.length, functions: size, classes: 0, on_map: size, external_calls: 0 },
    }
  })
  const n = functions.length
  const calls = { caller: [] as number[], callee: [] as number[], line: [] as number[], confidence: [] as number[] }
  for (let i = 0; i < n; i++) {
    for (const to of [(i * 7 + 3) % n, (i + 1) % n]) {
      calls.caller.push(i)
      calls.callee.push(to)
      calls.line.push(functions[i].line + 2)
      calls.confidence.push(i % 3 === 0 ? 1 : 0)
    }
  }
  return {
    import_id: 'imp_test', project: 'made-up', source: '/somewhere/made-up',
    architecture: {
      project: 'made-up', parts, links: [], externals: [], hidden_parts: [], edits: [], edits_unmatched: [],
      coverage: { functions: n, functions_on_map: n, files: files.length, calls: n * 2, calls_linked: n * 2, calls_outside: 0, calls_untraced: 0 },
    } as ProjectGraph['architecture'],
    files, functions, calls, externals: [],
  }
}
