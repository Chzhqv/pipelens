/** The run's inputs form: which fields it has, and turning typed text into values. */
import type { CanvasNode } from '../flow/convert'
import type { InputField } from '../../shared/api/types.gen'
import { formatValue } from '../panels/values'

/** Every field of every input node. A name used twice is asked for once. */
export function inputFields(nodes: CanvasNode[]): InputField[] {
  const fields = new Map<string, InputField>()
  for (const { data } of nodes) {
    if (data.node.type !== 'input') continue
    for (const field of data.node.settings.fields) {
      if (!fields.has(field.name)) fields.set(field.name, field)
    }
  }
  return [...fields.values()]
}

export const initialTexts = (fields: InputField[]) =>
  Object.fromEntries(fields.map((f) => [f.name, formatValue(f.default)]))

export interface ParsedInputs {
  values: Record<string, unknown>
  /** Field name -> why its text could not be read. */
  errors: Record<string, string>
}

/**
 * Text fields are sent as typed. Other types are read as JSON; an empty box is left out,
 * so the server uses the field's default. `any` falls back to a plain string.
 */
export function parseInputs(fields: InputField[], texts: Record<string, string>): ParsedInputs {
  const result: ParsedInputs = { values: {}, errors: {} }
  for (const { name, type = 'text' } of fields) {
    const text = texts[name] ?? ''
    if (type === 'text') result.values[name] = text
    else if (text.trim() !== '') {
      try {
        result.values[name] = JSON.parse(text)
      } catch {
        if (type === 'any') result.values[name] = text
        else result.errors[name] = `Not valid JSON (this field is ${type}).`
      }
    }
  }
  return result
}
