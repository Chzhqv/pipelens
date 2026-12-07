/** Turning typed text into JSON values and back (field defaults, condition values). */
import type { PortType } from '../flow/model'

/** "5" → 5, "true" → true, "[1]" → [1]; anything that is not JSON stays a string. */
export function parseValue(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export function formatValue(value: unknown): string {
  if (value === undefined || value === null) return ''
  return typeof value === 'string' ? value : JSON.stringify(value)
}

/** Parse what was typed for a port of this type: text stays text, other types are read as JSON. */
export function parseTyped(text: string, type: PortType): unknown {
  return type === 'text' ? text : parseValue(text)
}

/** Make a string usable as a port name (letters, digits and _, not starting with a digit). */
export function toPortName(text: string): string {
  const cleaned = text.trim().replace(/[^A-Za-z0-9_]/g, '_')
  return /^\d/.test(cleaned) ? `_${cleaned}` : cleaned || 'field'
}
