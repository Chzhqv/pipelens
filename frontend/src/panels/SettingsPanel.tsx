/** Right sidebar: the settings of the selected node. */
import { useFlowStore } from '../store/flowStore'
import { Field, TextArea, TextInput } from './fields'
import { NodeForm } from './forms'

export function SettingsPanel() {
  const node = useFlowStore((s) => s.nodes.find((n) => n.selected)?.data.node)
  const { updateNode, remove } = useFlowStore.getState()
  if (!node) return <p className="hint">Select a node to edit its settings.</p>

  return (
    // The key resets every draft when another node is selected.
    <section key={node.id} aria-label="Node settings">
      <h2>{node.label}</h2>
      <Field label="Label">
        <TextInput value={node.label} onCommit={(label) => updateNode(node.id, { label })} />
      </Field>
      <NodeForm node={node} onChange={(patch) => updateNode(node.id, patch)} />
      {/* "Make runnable" explains here what it filled in and what is left to do. */}
      <Field label="Notes">
        <TextArea value={node.notes ?? ''} onCommit={(notes) => updateNode(node.id, { notes })} />
      </Field>
      <button type="button" className="danger" onClick={() => remove([node.id], [])}>
        Delete node
      </button>
    </section>
  )
}
