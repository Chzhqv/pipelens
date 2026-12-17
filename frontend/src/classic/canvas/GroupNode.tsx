/** The boxes of the group view: a collapsed group, an open group's frame, and the Expand all / Collapse all controls. */
import { ControlButton, Handle, type NodeProps, Position, useReactFlow, useViewportStore } from '@xyflow/react'
import { useEffect } from 'react'
import type { CanvasNode } from '../flow/convert'
import { languageName } from '../importer/languages'
import { sizeOf } from '../layout/elk'
import { useFlowStore } from '../store/flowStore'
import { prefersLessMotion } from '../tour/reducedMotion'
import { useTourStore } from '../tour/tourStore'
import { absoluteBox, GROUP_BOX } from './groupLayout'
import { groupTourMark } from './groups'
import { useGroupStore } from './groupStore'
import './groups.css'
import type { GroupNodeData } from './useGroups'

const dataOf = (props: NodeProps<CanvasNode>) => props.data as unknown as GroupNodeData

const stepCount = (n: number) => `${n} ${n === 1 ? 'step' : 'steps'}`

/** A collapsed file or folder: one box with its name, how many steps it holds and what kinds. */
export function GroupBoxView(props: NodeProps<CanvasNode>) {
  const { group, showLanguages } = dataOf(props)
  const mark = useTourStore((s) => groupTourMark(group, s.place))
  const classes = ['group-box', `group-box-${group.level}`, mark === 'active' && 'node-tour-active', mark === 'visited' && 'node-tour-visited']
  const expand = () => useGroupStore.getState().expand(group.id)
  return (
    <>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <div className={classes.filter(Boolean).join(' ')} data-testid={`group-${group.path}`} title={group.path} onDoubleClick={expand}>
        <div className="group-box-header">
          <span className="group-kind">{group.level === 'file' ? 'File' : 'Folder'}</span>
          <span className="group-name">{group.name}</span>
        </div>
        <div className="group-box-body">
          <span className="group-count">{stepCount(group.steps.length)}</span>
          <span className="group-marks">
            {group.marks.entry && <span className="group-mark group-mark-entry" title="Holds an entry point">entry</span>}
            {group.marks.llm && <span className="group-mark group-mark-llm" title="Holds an LLM call">LLM</span>}
            {group.marks.http && <span className="group-mark group-mark-http" title="Holds an HTTP call">HTTP</span>}
            {showLanguages &&
              group.languages.map((l) => (
                <span key={l} className="lang-badge">
                  {languageName(l)}
                </span>
              ))}
          </span>
          <button type="button" className="group-toggle nodrag" onClick={expand} aria-label={`Expand ${group.path}`}>
            Expand
          </button>
        </div>
      </div>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </>
  )
}

/** An open group: a frame around its steps, with its name and Collapse. */
export function GroupFrameView(props: NodeProps<CanvasNode>) {
  const { group } = dataOf(props)
  return (
    <div className={`group-frame group-frame-${group.level}`} data-testid={`frame-${group.path}`}>
      <div className="group-frame-header" title={group.path}>
        <span className="group-kind">{group.level === 'file' ? 'File' : 'Folder'}</span>
        <span className="group-name">{group.level === 'file' ? group.path : group.name}</span>
        <span className="group-count">{stepCount(group.steps.length)}</span>
        <button
          type="button"
          className="group-toggle nodrag"
          onClick={() => useGroupStore.getState().collapse(group.id)}
          aria-label={`Collapse ${group.path}`}
        >
          Collapse
        </button>
      </div>
    </div>
  )
}

export function GroupControls() {
  const { expandAll, collapseAll } = useGroupStore.getState()
  return (
    <>
      <ControlButton onClick={expandAll} title="Expand all" aria-label="Expand all">
        <span aria-hidden="true">⊞</span>
      </ControlButton>
      <ControlButton onClick={collapseAll} title="Collapse all" aria-label="Collapse all">
        <span aria-hidden="true">⊟</span>
      </ControlButton>
    </>
  )
}

/** After groups open or close: fit the whole view, or keep the group that changed in view. */
export function GroupViewport() {
  const version = useGroupStore((s) => s.version)
  // No size yet (not mounted, or a test without layout): nothing to fit into.
  const sized = useViewportStore((s) => s.width > 0 && s.height > 0)
  const { fitBounds, setCenter, getViewport } = useReactFlow()
  useEffect(() => {
    const { focus, model, layout, measured } = useGroupStore.getState()
    if (!sized || !focus || !model || !layout || version === 0) return
    const nodes = new Map(useFlowStore.getState().nodes.map((n) => [n.id, n]))
    const sizeOfItem = (id: string) => {
      const node = nodes.get(id)
      if (measured[id]) return measured[id]
      return node ? sizeOf(node) : GROUP_BOX
    }
    const duration = prefersLessMotion() ? 0 : 300
    if (focus.kind === 'fit') {
      const boxes = model.roots.map((id) => absoluteBox(model, layout, id, sizeOfItem(id)))
      if (boxes.length === 0) return
      const x = Math.min(...boxes.map((b) => b.x))
      const y = Math.min(...boxes.map((b) => b.y))
      const width = Math.max(...boxes.map((b) => b.x + b.width)) - x
      const height = Math.max(...boxes.map((b) => b.y + b.height)) - y
      void fitBounds({ x, y, width, height }, { padding: 0.1, duration })
    } else {
      const box = absoluteBox(model, layout, focus.id, sizeOfItem(focus.id))
      void setCenter(box.x + box.width / 2, box.y + box.height / 2, { zoom: getViewport().zoom, duration })
    }
  }, [version, sized, fitBounds, setCenter, getViewport])
  return null
}
