import { type Graph, functionsOfPart } from '../../model/graph'
import { useWorkspace } from '../../model/workspace'
import { plural, splitPath } from '../../shared/format'
import { PartEdits } from './PartEdits'
import { FunctionRow, Section, ShortList } from './pieces'

function LinkRows({ graph, title, links, end }: { graph: Graph; title: string; links: number[]; end: 'source' | 'target' }) {
  const look = useWorkspace((s) => s.look)
  if (!links.length) return null
  return (
    <Section title={title} count={links.length}>
      <ShortList items={links}>
        {(link) => {
          const { calls, imports, [end]: key } = graph.partLinks[link]
          return (
            <li key={link}>
              <button type="button" className="inspector-row" onClick={() => look({ kind: 'link', index: link })}>
                <span>{graph.parts[graph.partByKey.get(key)!]?.name}</span>
                <small>{calls ? plural(calls, 'call') : plural(imports, 'import')}</small>
              </button>
            </li>
          )
        }}
      </ShortList>
    </Section>
  )
}

export function PartDetails({ graph, index }: { graph: Graph; index: number }) {
  const look = useWorkspace((s) => s.look)
  const part = graph.parts[index]
  const functions = functionsOfPart(graph, index).sort((a, b) => graph.degree[b] - graph.degree[a])
  const links = graph.partLinks.map((_, i) => i)
  const strongest = (end: 'source' | 'target') =>
    links.filter((i) => graph.partLinks[i][end] === part.key).sort((a, b) => graph.partLinks[b].calls - graph.partLinks[a].calls)
  return (
    <>
      <header className="inspector-head">
        <h2><i className="dot" />{part.name}</h2>
        <p>{plural(part.counts.files, 'file')}, {plural(part.counts.functions, 'function')}{part.counts.classes > 0 && `, ${plural(part.counts.classes, 'class', 'classes')}`}</p>
        {part.summary && <p className="inspector-text">{part.summary}</p>}
      </header>
      <PartEdits graph={graph} index={index} />
      <LinkRows graph={graph} title="Uses" links={strongest('source')} end="target" />
      <LinkRows graph={graph} title="Used by" links={strongest('target')} end="source" />
      <Section title="Most connected functions">
        <ShortList items={functions.filter((f) => graph.degree[f] > 0).slice(0, 24)} first={6}>
          {(f) => <FunctionRow key={f} graph={graph} index={f} detail={plural(graph.degree[f], 'connection')} />}
        </ShortList>
      </Section>
      <Section title="Files" count={graph.filesOfPart[index].length}>
        <ShortList items={graph.filesOfPart[index]} first={10}>
          {(file) => {
            const [folder, name] = splitPath(graph.files[file].path)
            return <li key={file}><button type="button" className="inspector-row" onClick={() => look({ kind: 'file', index: file })}><span>{name}</span><small>{folder}</small></button></li>
          }}
        </ShortList>
      </Section>
    </>
  )
}
