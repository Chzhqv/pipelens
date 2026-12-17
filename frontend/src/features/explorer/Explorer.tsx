/** The project as a tree: parts, files, functions. It follows what is looked at elsewhere, and works by keyboard alone. */
import { type CSSProperties, type KeyboardEvent, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react'
import { pathTo } from '../../model/target'
import { useWorkspace } from '../../model/workspace'
import { cssColor, partTint } from '../../shared/palette'
import { Icon } from '../../ui/Icon'
import { VirtualList } from '../../ui/VirtualList'
import { foundRows, keyOf, MOST_FOUND, type Row, treeRows } from './rows'
import './explorer.css'

const ROW = 26

export function Explorer() {
  const graph = useWorkspace((s) => s.graph)!
  const target = useWorkspace((s) => s.target)
  const look = useWorkspace((s) => s.look)
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set())
  const [text, setText] = useState('')
  const wanted = useDeferredValue(text.trim())
  const [cursor, setCursor] = useState<string | null>(null)
  const nav = useRef<HTMLElement>(null)
  const rows = useMemo(() => (wanted ? foundRows(graph, wanted) : treeRows(graph, open)), [graph, wanted, open])

  // Open the branches above what is looked at, wherever it was chosen.
  useEffect(() => {
    const above = pathTo(graph, target).slice(0, -1).map((t) => keyOf(graph, t))
    setOpen((now) => (above.every((key) => now.has(key)) ? now : new Set([...now, ...above])))
    setCursor(target.kind === 'project' ? null : keyOf(graph, target))
  }, [graph, target])

  const at = rows.findIndex((row) => row.key === cursor)
  const toggle = (row: Row) => {
    const next = new Set(open)
    if (!next.delete(row.key)) next.add(row.key)
    setOpen(next)
    setCursor(row.key) // else the list would scroll back to where the cursor was
  }
  const choose = (row: Row) => {
    look(row.target)
    if (row.open === false) toggle(row)
  }
  const go = (index: number) => setCursor(rows[Math.min(rows.length - 1, Math.max(0, index))]?.key ?? null)
  const onKeyDown = (event: KeyboardEvent) => {
    const row = rows[at]
    if (event.key === 'ArrowDown') go(at + 1)
    else if (event.key === 'ArrowUp') go(at - 1)
    else if (event.key === 'Home') go(0)
    else if (event.key === 'End') go(rows.length - 1)
    else if (event.key === 'ArrowRight' && row?.open === false) toggle(row)
    else if (event.key === 'ArrowRight' && row?.open && rows[at + 1]?.level > row.level) go(at + 1)
    else if (event.key === 'ArrowLeft' && row?.open) toggle(row)
    else if (event.key === 'ArrowLeft' && row && row.level > 1) go(rows.findLastIndex((r, i) => i < at && r.level < row.level))
    else if (event.key === 'Enter' && row) choose(row)
    else return
    event.preventDefault()
  }
  const onFilterKey = (event: KeyboardEvent) => {
    if (event.key === 'ArrowDown') {
      nav.current?.querySelector<HTMLElement>('[role="tree"]')?.focus()
      if (at < 0) go(0)
    } else if (event.key === 'Enter' && wanted && rows.length) choose(rows[Math.max(0, at)])
    else return
    event.preventDefault()
  }

  return (
    <nav className="explorer" aria-label="Project" ref={nav}>
      <div className="explorer-filter">
        <Icon name="search" size={14} />
        <input className="field" type="search" placeholder="Filter files and functions" aria-label="Filter files and functions" value={text}
          onChange={(event) => setText(event.target.value)} onKeyDown={onFilterKey} />
      </div>
      <VirtualList
        className="explorer-tree" role="tree" aria-label="Parts, files and functions" tabIndex={0} count={rows.length} rowHeight={ROW} reveal={at}
        aria-activedescendant={at >= 0 ? `row-${at}` : undefined} onKeyDown={onKeyDown}
      >
        {(i, style) => {
          const row = rows[i]
          const part = row.target.kind === 'part' ? row.target.index : -1
          const chosen = row.key === keyOf(graph, target)
          const tint = part >= 0 ? ({ '--tint': cssColor(partTint(part, graph.parts[part].kind)) } as CSSProperties) : undefined
          return (
            <div
              key={row.key} id={`row-${i}`} role="treeitem" aria-level={row.level} aria-posinset={row.seat[0]} aria-setsize={row.seat[1]} aria-selected={chosen} aria-expanded={row.open ?? undefined}
              className={`tree-row is-${row.target.kind}${chosen ? ' is-chosen' : ''}${row.key === cursor ? ' is-cursor' : ''}`}
              style={{ ...style, ...tint, paddingLeft: 8 + (row.level - 1) * 14 }} title={row.target.kind === 'file' ? graph.files[row.target.index].path : row.name} onClick={() => choose(row)}
            >
              <span className={`tree-arrow${row.open ? ' is-open' : ''}`} onClick={(event) => { if (row.open !== null) { event.stopPropagation(); toggle(row) } }}>
                {row.open !== null && <Icon name="chevron" size={12} />}
              </span>
              {part >= 0 && <i className="dot" />}
              <span className="tree-name">{row.name}</span>
              <span className="tree-detail">{row.detail}</span>
            </div>
          )
        }}
      </VirtualList>
      {wanted && rows.length === MOST_FOUND && <p className="explorer-none">The first {MOST_FOUND}. Type more to find less.</p>}
      {wanted && rows.length === 0 && <p className="explorer-none">Nothing is called “{wanted}”.</p>}
    </nav>
  )
}
