/** A few views of one thing, one of them shown. Arrow keys move between them. */
import type { KeyboardEvent } from 'react'
import { Icon, type IconName } from './Icon'

interface Props<T extends string> {
  label: string
  value: T
  options: Array<{ id: T; name: string; icon?: IconName; keys?: string }>
  onChange: (value: T) => void
}

export function Segments<T extends string>({ label, value, options, onChange }: Props<T>) {
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[event.key]
    if (!by) return
    event.preventDefault()
    const next = (options.findIndex((o) => o.id === value) + by + options.length) % options.length
    onChange(options[next].id)
    ;(event.currentTarget.children[next] as HTMLElement).focus()
  }
  return (
    <div className="segments" role="radiogroup" aria-label={label} onKeyDown={move}>
      {options.map(({ id, name, icon, keys }) => (
        <button key={id} type="button" role="radio" aria-checked={id === value} tabIndex={id === value ? 0 : -1} title={keys && `${name}  (${keys})`} onClick={() => onChange(id)}>
          {icon && <Icon name={icon} size={14} />}
          {name}
        </button>
      ))}
    </div>
  )
}
