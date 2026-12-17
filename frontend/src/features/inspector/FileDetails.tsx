import { type Graph } from '../../model/graph'
import { languageName, plural, splitPath } from '../../shared/format'
import { MoveFile } from './PartEdits'
import { FunctionRow, Section, ShortList, SourceCode } from './pieces'

export function FileDetails({ graph, index }: { graph: Graph; index: number }) {
  const { path, language } = graph.files[index]
  const functions = graph.functionsOfFile[index]
  const last = functions.reduce((end, f) => Math.max(end, graph.functions[f].end_line), 1)
  const [folder, name] = splitPath(path)
  return (
    <>
      <header className="inspector-head">
        <h2>{name}</h2>
        <p>{languageName(language)}{folder && `, in ${folder}`}</p>
      </header>
      <MoveFile graph={graph} index={index} />
      <Section title="Functions" count={functions.length}>
        {functions.length === 0 && <p className="inspector-note">This file has no functions and no code of its own.</p>}
        <ShortList items={functions} first={12}>
          {(f) => <FunctionRow key={f} graph={graph} index={f} detail={graph.degree[f] ? plural(graph.degree[f], 'connection') : 'no connections'} />}
        </ShortList>
      </Section>
      <Section title="Code"><SourceCode graph={graph} file={index} start={1} end={Math.max(last, 60)} /></Section>
    </>
  )
}
