/** A fake backend for component tests, and the browser features jsdom lacks. Tests wait for a result, never for a time. */
import { configure } from '@testing-library/react'
import { vi } from 'vitest'
import type { ProjectGraph } from '../api/graph'
import { madeUpProject } from './project'

// Long, for a busy computer: a test that passes never waits this long.
configure({ asyncUtilTimeout: 8000 })
vi.setConfig({ testTimeout: 30_000 })

export interface Asked {
  route: string
  query: URLSearchParams
  body: unknown
}

/** An answer that is not 2xx, with the reason the backend gives. */
export class Refusal {
  readonly status: number
  readonly detail: string

  constructor(status: number, detail: string) {
    this.status = status
    this.detail = detail
  }
}

/** Routes are "GET /imports": an answer, or a function that makes one. They may be changed while a test runs. */
export function fakeServer(routes: Record<string, unknown>) {
  const asked: Asked[] = []
  vi.stubGlobal('fetch', async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://test')
    const route = `${init?.method ?? 'GET'} ${url.pathname.replace(/^\/api/, '')}`
    const one = { route, query: url.searchParams, body: init?.body ? JSON.parse(`${init.body}`) : undefined }
    asked.push(one)
    const found = route in routes ? routes[route] : new Refusal(404, `The test has no answer for ${route}`)
    const answer = await (typeof found === 'function' ? found(one) : found)
    return answer instanceof Refusal
      ? new Response(JSON.stringify({ detail: answer.detail }), { status: answer.status })
      : new Response(JSON.stringify(answer ?? null), { status: 200 })
  })
  return { routes, asked: (route: string) => asked.filter((a) => a.route === route) }
}

/** An answer that is given when the test says so. */
export function later<T>() {
  let give!: (value: T) => void
  const answer = new Promise<T>((done) => {
    give = done
  })
  return { answer, give }
}

/** jsdom cannot open dialogs and menus: show them, and put the focus on a dialog's first field, as a browser does. */
export function overlays() {
  const toggle = (menu: HTMLElement, open: boolean) => {
    menu.style.display = open ? 'block' : ''
    menu.dispatchEvent(Object.assign(new Event('toggle'), { newState: open ? 'open' : 'closed' }))
  }
  HTMLElement.prototype.togglePopover = function () {
    toggle(this, this.style.display === '')
    return this.style.display !== ''
  }
  HTMLElement.prototype.hidePopover = function () {
    toggle(this, false)
  }
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
    this.querySelector<HTMLElement>('input, select, textarea, button')?.focus()
  }
}

/** The made-up project with names that tell functions apart ("p1_f0") and the links between its parts. */
export function linkedProject(sizes = [3, 2, 2], id = 'imp_test'): ProjectGraph {
  const project = madeUpProject(sizes)
  const { functions, files, architecture, calls } = project
  for (const f of functions) f.name = `p${files[f.file].part}_${f.name}`
  const between = new Map<string, ProjectGraph['architecture']['links'][number]>()
  calls.caller.forEach((from, i) => {
    const [a, b] = [functions[from], functions[calls.callee[i]]]
    const [source, target] = [a, b].map((f) => architecture.parts[files[f.file].part].key)
    if (source === target) return
    const key = `${source}>${target}`
    const link = between.get(key) ?? { source, target, calls: 0, imports: 1, confidence: 'exact' as const, evidence: [] }
    link.calls += 1
    link.evidence.push({ kind: 'call', caller: a.id, callee: b.id, file: files[a.file].path, line: calls.line[i], text: `${b.name}()` })
    between.set(key, link)
  })
  return { ...project, import_id: id, project: id.replace('imp_', ''), architecture: { ...architecture, project: id, links: [...between.values()] } }
}

/** The same project after one of its parts was hidden. */
export function withoutPart(project: ProjectGraph, index: number): ProjectGraph {
  const { architecture } = project
  const gone = architecture.parts[index]
  return {
    ...project,
    files: project.files.map((f) => ({ ...f, part: f.part === index ? -1 : f.part > index ? f.part - 1 : f.part })),
    architecture: {
      ...architecture,
      parts: architecture.parts.filter((p) => p !== gone),
      links: architecture.links.filter((l) => l.source !== gone.key && l.target !== gone.key),
      hidden_parts: [{ key: gone.key, name: gone.name }],
      edits: [...architecture.edits, { op: 'hide', part: gone.key }],
    },
  }
}
