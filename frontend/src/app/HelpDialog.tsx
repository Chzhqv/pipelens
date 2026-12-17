import { Dialog } from '../ui/Dialog'
import type { Shortcut } from './shortcuts'

const VIEW_KEYS = [['+ and -', 'Zoom'], ['0', 'Show everything'], ['Arrow keys', 'Turn the map, when it has the focus']]

export function HelpDialog({ list, onClose }: { list: Shortcut[]; onClose: () => void }) {
  return (
    <Dialog label="Keyboard shortcuts" className="help" onClose={onClose}>
      <h2>Keyboard shortcuts</h2>
      <dl>
        {[...list.filter((s) => s.keys).map((s) => [s.keys!, s.name]), ...VIEW_KEYS].map(([keys, name]) => (
          <div key={name}><dt>{name}</dt><dd><kbd className="kbd">{keys}</kbd></dd></div>
        ))}
      </dl>
    </Dialog>
  )
}
