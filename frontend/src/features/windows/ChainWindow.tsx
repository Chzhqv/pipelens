/** A window with pieces of code: each function of the chain that lives in this part, with the call that leads on. */
import { type CSSProperties, useLayoutEffect, useMemo } from 'react'
import { callsWritten, namesOf, type Place, placeOfCall } from '../../model/callSite'
import type { Frame } from '../../model/chain'
import type { Graph } from '../../model/graph'
import { splitPath } from '../../shared/format'
import type { Mark } from '../../ui/pieces'
import { Snippet } from '../../ui/Snippet'
import { around, outline } from './excerpt'
import { ScrolledCode } from './scroll'
import { useCode } from './useCode'

export interface ChainProps {
  graph: Graph
  id: string
  box: number
  name: string
  tint: string
  /** The frames in this window, with their numbers in the whole chain. */
  frames: Array<{ at: number; frame: Frame }>
  /** Number of the last frame of the chain. */
  last: number
  onRun: boolean
  look: (node: number) => void
  follow: (at: number, to: number, line: number) => void
  changed: () => void
}

/** Finds a call whose line is not known, anywhere in the function. */
function search(lines: string[], start: number, name: string): Place | null {
  for (let line = start; line < start + lines.length; line++) {
    const place = placeOfCall(lines, start, line, name)
    if (place) return place
  }
  return null
}

function FrameCode({ graph, at, frame, last, onRun, follow, changed }: { at: number; frame: Frame } & Pick<ChainProps, 'graph' | 'last' | 'onRun' | 'follow' | 'changed'>) {
  const { node, call } = frame
  const code = useCode(graph, node)
  const start = graph.functions[node].line
  const lines = Array.isArray(code) ? code : null
  useLayoutEffect(changed, [changed, lines, call])
  const calls = useMemo(() => {
    const seen = new Set<string>()
    return lines ? callsWritten(graph, node).flatMap(({ to, line }) => {
      const place = placeOfCall(lines, start, line, graph.functions[to].name)
      const key = place && `${place.line} ${place.from}`
      if (!place || seen.has(key!)) return [] // one call with several possible targets: the first one
      seen.add(key!)
      return [{ ...place, callee: to, written: line }]
    }) : []
  }, [graph, node, lines, start])

  if (code === 'failed') return <p className="window-note">The code of this file can no longer be read.</p>
  if (!lines) return <div className="window-wait" aria-busy="true" />
  const end = start + lines.length - 1
  const name = call && graph.functions[call.to].name
  const main = name ? (call.line === null ? search(lines, start, name) : placeOfCall(lines, start, call.line, name)) : null
  const middle = main?.line ?? call?.line ?? null
  const room = at < last ? 3 : onRun ? 5 : 10
  const rows = middle === null ? outline(calls.map((c) => c.line), start, end, room) : around(middle, start, end, room)
  const marks: Mark[] = calls.filter((c) => !main || c.line !== main.line || c.from !== main.from).map((c) => ({
    line: c.line, from: c.from, to: c.to, look: 'link', name: `Go to ${graph.functions[c.callee].name}`, onPress: () => follow(at, c.callee, c.written),
  }))
  if (main && call) marks.push({ ...main, look: onRun ? call.state : 'chosen', name: `Go to ${name}`, id: `${at}`, onPress: () => follow(at, call.to, main.line) })
  return (
    <>
      <ScrolledCode about={`${node} ${main?.line} ${main?.from}`} rows={rows} first={start} last={end} changed={changed}>
        {(shown) => <Snippet lines={lines} start={start} language={graph.files[graph.functions[node].file].language} rows={shown} marks={marks} />}
      </ScrolledCode>
      {call && !main && <p className="window-note"><span data-call={`${at}`}>calls {namesOf(name!)[0]}</span>, which is not written here by that name</p>}
      {call && main && call.places > 1 && <p className="window-note">one of the {call.places} places that call it; the recording does not say which</p>}
    </>
  )
}

export function ChainWindow({ graph, id, box, name, tint, frames, look, ...rest }: ChainProps) {
  return (
    <div role="group" className="window is-chain" data-window={id} onScroll={rest.changed} data-box={box} data-rank={frames.at(-1)!.at} data-node={frames.at(-1)!.frame.node} style={{ '--tint': tint } as CSSProperties} aria-label={`Code in ${name}`}>
      <header><i className="dot" /><span>{name}</span></header>
      {frames.map(({ at, frame }) => {
        const f = graph.functions[frame.node]
        return (
          <div key={at} className={`window-frame${at < rest.last - 1 ? ' is-old' : ''}`}>
            <h4>
              <button type="button" data-frame={at} onClick={() => look(frame.node)}>{f.name}</button>
              <small>{splitPath(graph.files[f.file].path)[1]}:{f.line}</small>
            </h4>
            <FrameCode graph={graph} at={at} frame={frame} {...rest} />
          </div>
        )
      })}
    </div>
  )
}
