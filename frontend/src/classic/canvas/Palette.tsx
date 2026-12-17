/** The list of node types. Drag one onto the canvas, or click to add it. */
import type { DragEvent } from 'react'
import { PIPELINE_NODE_TYPES, type PipelineNodeType } from '../flow/model'
import { NODE_TITLES } from '../flow/newNode'
import { useFlowStore } from '../store/flowStore'

export const DRAG_TYPE = 'application/pipelens-node'

function startDrag(event: DragEvent, type: PipelineNodeType) {
  event.dataTransfer.setData(DRAG_TYPE, type)
  event.dataTransfer.effectAllowed = 'move'
}

/** Clicked nodes are placed in a loose staircase so they do not cover each other. */
function addByClick(type: PipelineNodeType) {
  const { nodes, addNode } = useFlowStore.getState()
  addNode(type, { x: 40 + nodes.length * 60, y: 40 + nodes.length * 40 })
}

export function Palette({ disabled }: { disabled?: boolean }) {
  return (
    <aside className="palette" aria-label="Node palette">
      <h2>Nodes</h2>
      <p className="hint">Drag or click to add.</p>
      {PIPELINE_NODE_TYPES.map((type) => (
        <button
          key={type}
          type="button"
          draggable={!disabled}
          disabled={disabled}
          className={`palette-item node-type-${type}`}
          onDragStart={(event) => startDrag(event, type)}
          onClick={() => addByClick(type)}
        >
          {NODE_TITLES[type]}
        </button>
      ))}
    </aside>
  )
}
