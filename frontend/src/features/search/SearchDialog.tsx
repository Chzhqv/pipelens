/** Go anywhere by typing: parts, files, functions and commands. */
import { type CSSProperties, type KeyboardEvent, useDeferredValue, useMemo, useState } from 'react'
import { findByName } from '../../model/search'
import { targetName } from '../../model/target'
import { useWorkspace } from '../../model/workspace'
import { cssColor, partTint } from '../../shared/palette'
import { Dialog } from '../../ui/Dialog'
import { Icon } from '../../ui/Icon'
import './search.css'

export interface Command {
  name: string
  keys?: string
  /** Only listed when it is looked for: there can be many of them. */
  onRequest?: boolean
  act: () => void
}

interface Item {
  key: string
  name: string
  detail: string
  code: boolean
  part: number
  act: () => void
}

const MOST = 60

export function SearchDialog({ commands, onClose }: { commands: Command[]; onClose: () => void }) {
  const graph = useWorkspace((s) => s.graph)
  const look = useWorkspace((s) => s.look)
  const [text, setText] = useState('')
  const wanted = useDeferredValue(text)
  const [at, setAt] = useState(0)

  const items = useMemo((): Item[] => {
    const words = wanted.toLowerCase().split(/\s+/).filter(Boolean)
    const matching = commands
      .filter((c) => (words.length > 0 || !c.onRequest) && words.every((w) => c.name.toLowerCase().includes(w)))
      .map((c): Item => ({ key: c.name, name: c.name, detail: c.keys ?? '', code: false, part: -1, act: c.act }))
    if (!graph || !words.length) return matching
    const found = findByName(graph, wanted, MOST).map((target): Item => {
      const path = target.kind === 'part' ? 'part' : target.kind === 'file' ? graph.files[target.index].path : graph.files[graph.functions[target.index].file].path
      const part = target.kind === 'part' ? target.index : target.kind === 'file' ? graph.files[target.index].part : graph.partOf[target.index]
      return { key: `${target.kind}${target.index}`, name: targetName(graph, target), detail: path, code: target.kind === 'function', part, act: () => look(target) }
    })
    return [...found, ...matching]
  }, [graph, commands, wanted, look])

  const chosen = Math.min(at, items.length - 1)
  const run = (item: Item | undefined) => {
    if (!item) return
    onClose()
    item.act()
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'ArrowDown') setAt((chosen + 1) % Math.max(1, items.length))
    else if (event.key === 'ArrowUp') setAt((chosen - 1 + items.length) % Math.max(1, items.length))
    else if (event.key === 'Enter') run(items[chosen])
    else return
    event.preventDefault()
  }
  return (
    <Dialog label="Search" className="search" onClose={onClose}>
      <div className="search-field">
        <Icon name="search" />
        <input spellCheck={false} placeholder="Find a function, file, part or command" aria-label="Find a function, file, part or command" role="combobox" aria-expanded="true" aria-controls="search-items"
          aria-activedescendant={items[chosen] ? `found-${chosen}` : undefined} value={text} onChange={(event) => { setText(event.target.value); setAt(0) }} onKeyDown={onKeyDown} />
      </div>
      <ul id="search-items" role="listbox" aria-label="Found">
        {items.map((item, i) => (
          <li key={item.key} id={`found-${i}`} role="option" aria-selected={i === chosen} ref={i === chosen ? (element) => element?.scrollIntoView?.({ block: 'nearest' }) : undefined}
            onPointerMove={() => i !== chosen && setAt(i)} onClick={() => run(item)}>
            {item.part >= 0 && <i className="dot" style={{ '--tint': cssColor(partTint(item.part, graph!.parts[item.part].kind)) } as CSSProperties} />}
            <span className={item.code ? 'is-code' : undefined}>{item.name}</span>
            {item.part < 0 && item.detail ? <kbd className="kbd">{item.detail}</kbd> : <small>{item.detail}</small>}
          </li>
        ))}
      </ul>
      {items.length === 0 && <p className="search-none">Nothing is called “{wanted}”.</p>}
    </Dialog>
  )
}
