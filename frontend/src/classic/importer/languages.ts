/** Languages of imported maps: names, the step badge, and what can be made runnable. */
import type { FlowNode } from '../flow/model'
import { RECORD_LANGUAGES, type RecordLanguage } from '../recording/types'

export type StepLanguage = 'python' | 'typescript' | 'javascript' | 'go' | 'java' | 'rust'

export const LANGUAGE_NAMES: Record<StepLanguage, string> = {
  python: 'Python',
  typescript: 'TypeScript',
  javascript: 'JavaScript',
  go: 'Go',
  java: 'Java',
  rust: 'Rust',
}

/** What the import dialog says it reads. */
export const SUPPORTED_LANGUAGES_TEXT =
  'Reads Python (.py), TypeScript (.ts, .tsx), JavaScript (.js, .jsx, .mjs, .cjs) and Rust (.rs). Tests, node_modules, build output and generated files are skipped.'

type StepNode = Extract<FlowNode, { type: 'step' }>

/** A step's language; steps of maps made before languages existed are Python. */
export const stepLanguage = (node: StepNode): StepLanguage => (node.settings.language ?? 'python') as StepLanguage

export const languageName = (language: string) => LANGUAGE_NAMES[language as StepLanguage] ?? language

/** The same words as the backend's 422 for these steps. */
export const notRunnableText = (language: string) =>
  `${languageName(language)} code cannot run in pipelens yet. Only its LLM and HTTP calls can be made runnable.`

/** Function and entry steps become code nodes, and only Python code can run. Null when the step can be made runnable. */
export function whyNotRunnable(node: FlowNode): string | null {
  if (node.type !== 'step') return null
  const language = stepLanguage(node)
  const isCode = node.settings.kind === 'function' || node.settings.kind === 'entry'
  return isCode && language !== 'python' ? notRunnableText(language) : null
}

export const unresolvedText = (count: number) =>
  `${count} ${count === 1 ? 'call' : 'calls'} could not be traced`

/** "Record a run" is Python-only until Stage 4: a map that has Python steps (the import view's
 * `language` is missing for Python-only maps, and 'mixed' for Python with other languages). */
export const canRecord = (language: string | undefined) =>
  language === undefined || language === 'python' || language === 'mixed'

/**
 * What "Record a run" can run for this map, in a fixed order: the import view's `recordable`
 * list. The backend leaves it out for Python-only maps, and a backend from before Stage 4 never
 * sends it: then Python when `canRecord` says so. Empty: no button.
 */
export function recordableLanguages(view: { language?: string; recordable?: string[] } | undefined): RecordLanguage[] {
  if (view?.recordable === undefined) return canRecord(view?.language) ? ['python'] : []
  return RECORD_LANGUAGES.filter((language) => view.recordable!.includes(language))
}
