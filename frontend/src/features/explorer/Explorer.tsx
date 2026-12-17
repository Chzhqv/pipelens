/** The project as a tree: parts, files, functions. It follows what is looked at elsewhere, and works by keyboard alone. */
import { type CSSProperties, type KeyboardEvent, useDeferredValue, useEffect, useMemo, useState } from 'react'
import { pathTo } from '../../model/target'
import { useWorkspace } from '../../model/workspace'
import { cssColor, partTint } from '../../shared/palette'
import { Icon } from '../../ui/Icon'
import { VirtualList } from '../../ui/VirtualList'
import { foundRows, keyOf, type Row, treeRows } from './rows'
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
  }
  const choose = (row: Row) => {
    look(row.target)
    if (row.open === false) toggle(row)
  }
  const onKeyDown = (event: KeyboardEvent) => {
    const row = rows[at]
    const go = (index: number) => setCursor(rows[Math.min(rows.length - 1, Math.max(0, index))]?.key ?? null)
    if (event.key === 'ArrowDown') go(at + 1)
    else if (event.key === 'ArrowUp') go(at - 1)
    else if (event.key === 'Home') go(0)
    else if (event.key === 'End') go(rows.length - 1)
    else if (event.key === 'ArrowRight' && row?.open === false) toggle(row)
    else if (event.key === 'ArrowLeft' && row?.open) toggle(row)
    else if (event.key === 'ArrowLeft' && row) go(rows.findLastIndex((r, i) => i < at && r.level < row.level))
    else if (event.key === 'Enter' && row) choose(row)
    else return
    event.preventDefault()
  }

  return (
    <nav className="explorer" aria-label="Project">
      <div className="explorer-filter">
        <Icon name="search" size={14} />
        <input className="field" type="search" placeholder="Filter files and functions" aria-label="Filter files and functions" value={text}
          onChange={(event) => setText(event.target.value)} onKeyDown={(event) => (event.key === 'ArrowDown' || event.key === 'Enter') && onKeyDown(event)} />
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
              key={row.key} id={`row-${i}`} role="treeitem" aria-level={row.level} aria-selected={chosen} aria-expanded={row.open ?? undefined}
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
      {wanted && rows.length === 0 && <p className="explorer-none">Nothing is called “{wanted}”.</p>}
    </nav>
  )
}
