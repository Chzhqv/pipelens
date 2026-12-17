import { Button } from '../ui/Button'
import { Dialog } from '../ui/Dialog'
import { SINGLE_KEYS, useRemembered } from '../ui/hooks'
import type { Shortcut } from './shortcuts'

const VIEW_KEYS = [['+ and -', 'Zoom'], ['0', 'Back to the first view, with everything visible'], ['w', 'Show or hide the windows'], ['Arrow keys', 'Turn the map, when it has the focus']]

export function HelpDialog({ list, onClose }: { list: Shortcut[]; onClose: () => void }) {
  const [single, setSingle] = useRemembered(SINGLE_KEYS, 1)
  return (
    <Dialog label="Keyboard shortcuts" className="help" onClose={onClose}>
      <h2>Keyboard shortcuts</h2>
      <dl>
        {[...list.filter((s) => s.keys).map((s) => [s.keys!, s.name]), ...VIEW_KEYS].map(([keys, name]) => (
          <div key={name}><dt>{name}</dt><dd><kbd className="kbd">{keys}</kbd></dd></div>
        ))}
      </dl>
      <footer>
        <Button look="solid" onClick={onClose}>Close</Button>
        <label><input type="checkbox" checked={single === 1} onChange={(event) => setSingle(event.target.checked ? 1 : 0)} />Use single keys, such as 1 and Space</label>
      </footer>
    </Dialog>
  )
}
