/** Every key and command of the workspace, in one list: the search dialog, the help and the keys all use it. */
import type { Command } from '../features/search/SearchDialog'
import { clock, stepBy, useRun } from '../model/run'
import { parentOf } from '../model/target'
import { choicesOf, titleOf } from '../model/tasks'
import { useWorkspace } from '../model/workspace'

export interface Shortcut extends Command {
  /** As `useKeys` wants it. */
  key?: string
}

/** Every task of the project, for the search: "Trace runCli › post". */
export function taskCommands(): Command[] {
  const { graph } = useWorkspace.getState()
  const { starts, trace } = useRun.getState()
  if (!graph) return []
  return choicesOf(graph, starts, null).flatMap((group) => group.items.map((item) => {
    const title = titleOf(item, group.whole ? group.name : item.name)
    return { name: `Trace ${title}`, onRequest: true, act: () => void trace(item.start, title, item.task?.id) }
  }))
}

export function shortcuts(open: { search: () => void; help: () => void }): Shortcut[] {
  const { show, look, back } = useWorkspace.getState()
  const up = () => {
    const { graph, target } = useWorkspace.getState()
    if (graph) look(parentOf(graph, target))
  }
  return [
    { name: 'Search', keys: 'Ctrl K', key: 'mod+k', act: open.search },
    { name: 'Map in 3D', keys: '1', key: '1', act: () => show('map') },
    { name: 'Diagram', keys: '2', key: '2', act: () => show('diagram') },
    { name: 'Overview', keys: '3', key: '3', act: () => show('overview') },
    { name: 'One level up', keys: 'Esc', key: 'Escape', act: up },
    { name: 'Back to what I looked at before', keys: '[', key: '[', act: back },
    { name: 'Play or pause the run', keys: 'Space', key: 'Space', act: () => clock.toggle() },
    { name: 'Next call of the run', keys: '.', key: '.', act: () => stepBy(1) },
    { name: 'Previous call of the run', keys: ',', key: ',', act: () => stepBy(-1) },
    { name: 'Close the run', act: () => useRun.getState().close() },
    { name: 'All projects', act: () => { location.hash = '#/' } },
    { name: 'Keyboard shortcuts', keys: '?', key: '?', act: open.help },
    { name: 'Open the old builder', act: () => { location.href = '/?classic' } },
  ]
}
