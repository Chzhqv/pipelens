// Example flows shipped in samples/flows/.
import type { Flow } from '../flow/types.gen'
import { getJson } from './client'

export interface ExampleSummary {
  name: string
  title: string
  description: string
  mode: 'pipeline' | 'map'
}

export const listExamples = () => getJson<ExampleSummary[]>('/examples')
export const getExample = (name: string) => getJson<Flow>(`/examples/${encodeURIComponent(name)}`)
