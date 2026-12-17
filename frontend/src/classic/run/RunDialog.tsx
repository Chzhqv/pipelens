/** The form that asks for the run's inputs. */
import { type FormEvent, useState } from 'react'
import type { InputField } from '../../shared/api/types.gen'
import { initialTexts, parseInputs } from './inputs'

interface Props {
  fields: InputField[]
  onRun: (values: Record<string, unknown>) => void
  onClose: () => void
}

export function RunDialog({ fields, onRun, onClose }: Props) {
  const [texts, setTexts] = useState(() => initialTexts(fields))
  const [errors, setErrors] = useState<Record<string, string>>({})

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const parsed = parseInputs(fields, texts)
    setErrors(parsed.errors)
    if (Object.keys(parsed.errors).length === 0) onRun(parsed.values)
  }

  return (
    <div className="overlay">
      <form role="dialog" aria-label="Run inputs" className="dialog" onSubmit={submit}>
        <h2>Run inputs</h2>
        {fields.length === 0 && <p>This flow has no input fields.</p>}
        {fields.map((f) => (
          <label className="field" key={f.name}>
            <span>
              {f.name} ({f.type ?? 'text'}) {f.description}
            </span>
            <textarea
              aria-label={f.name}
              rows={3}
              value={texts[f.name]}
              onChange={(e) => setTexts({ ...texts, [f.name]: e.target.value })}
            />
            {errors[f.name] && <span className="error">{errors[f.name]}</span>}
          </label>
        ))}
        <p className="hint">Running also saves the flow.</p>
        <button type="submit">Start</button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </form>
    </div>
  )
}
