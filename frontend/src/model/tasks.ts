/**
 * What a run can be chosen from. An entry point has tasks when its code chooses one of several ways by a name, such as
 * the commands of a command line tool. A web route is a task as it is.
 */
import type { TourStart, TourTask } from '../shared/api/types.gen'
import { plural } from '../shared/format'
import { type Graph, reach } from './graph'

/** One thing to trace: a function from its start, or one task of it. */
export interface Choice {
  start: string
  task: TourTask | null
  name: string
  detail: string
}

export interface ChoiceGroup {
  id: string
  /** Everything together, where that can be traced. */
  whole: Choice | null
  name: string
  /** What is inside: "26 tasks". */
  count: string
  items: Choice[]
}

/** A function that is no entry point is listed when it chooses between this many ways. */
const MANY_WAYS = 6

/** The title of a run. */
export const titleOf = ({ name, task }: Choice, whole: string) => (task ? `${whole} › ${name}` : whole)

export function choicesOf(graph: Graph, starts: TourStart[], chosen: string | null): ChoiceGroup[] {
  const nodeOf = (id: string) => graph.functionById.get(id) ?? -1
  const nameOf = (id: string) => graph.functions[nodeOf(id)]?.name
  const groupOf = (start: TourStart, detail: string, tasks = start.tasks ?? []): ChoiceGroup => {
    const name = nameOf(start.function) ?? start.label
    const items = tasks.map((task): Choice => ({
      start: start.function, task, name: task.label, detail: task.calls.map(nameOf).filter(Boolean).join(', '),
    }))
    return { id: start.function, whole: { start: start.function, task: null, name, detail }, name, count: items.length > 0 ? plural(items.length, 'task') : '', items }
  }
  const mine = starts.find((s) => s.function === chosen)
  const others = starts.filter((s) => s !== mine)
  const routes = others.filter((s) => s.route)
  // Several functions can lead to the same choice: its tasks stand below the first of them only.
  const offered = new Set<string>()
  const offer = (start: TourStart) => {
    const tasks = (start.tasks ?? []).filter((task) => !offered.has(task.function))
    for (const task of tasks) offered.add(task.function)
    return tasks
  }
  // Those that lead through most of the code first.
  const entries = others
    .filter((s) => !s.route && s.reasons.length > 0)
    .map((start) => ({ start, size: reach(graph, nodeOf(start.function)) }))
    .sort((a, b) => b.size - a.size)
    .map(({ start, size }) => groupOf(start, `${plural(size, 'function')}, ${start.reasons[0]}`, offer(start)))
  const ways = others
    .filter((s) => s.reasons.length === 0 && (s.tasks?.length ?? 0) >= MANY_WAYS && !offered.has(s.function))
    .sort((a, b) => b.tasks!.length - a.tasks!.length)
    .map((start) => groupOf(start, `chooses between ${start.tasks!.length} ways`))
  return [
    ...(mine ? [groupOf(mine, 'the chosen function')] : []),
    ...entries,
    ...(routes.length > 0 ? [{
      id: 'routes', whole: null, name: 'Web routes', count: plural(routes.length, 'route'),
      items: routes.map((s): Choice => ({ start: s.function, task: null, name: s.route!, detail: nameOf(s.function) ?? s.label })),
    }] : []),
    ...ways,
  ]
}

/** Only what has every word typed, in its own name or in the name of its group. */
export function filterChoices(groups: ChoiceGroup[], text: string): ChoiceGroup[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0) return groups
  const has = (...names: string[]) => words.every((word) => names.some((name) => name.toLowerCase().includes(word)))
  return groups.flatMap((group) => {
    if (has(group.name)) return [group]
    const items = group.items.filter((item) => has(item.name, item.detail, group.name))
    return items.length > 0 ? [{ ...group, items }] : []
  })
}
