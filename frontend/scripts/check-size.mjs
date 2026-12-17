// How much the browser loads before the first screen, and before each view. Fails when it is over the limit.
//   npm run build && npm run check:size
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'

const dist = resolve(dirname(fileURLToPath(import.meta.url)), '../dist')
const manifest = JSON.parse(readFileSync(resolve(dist, '.vite/manifest.json'), 'utf8'))

/** kB of JavaScript after gzip: the first screen, and what each view adds when it is opened. */
const LIMITS = {
  'the first screen': { from: ['index.html', 'src/app/App.tsx'], most: 130 },
  'the 3D map': { from: ['src/features/map/MapView.tsx'], most: 170 },
  'the diagram': { from: ['src/features/diagram/DiagramView.tsx'], most: 460 },
  'the overview': { from: ['src/features/overview/OverviewView.tsx'], most: 12 },
}

function filesOf(names, seen = new Set()) {
  for (const name of names) {
    const chunk = manifest[name]
    if (!chunk) throw new Error(`${name} is not in the build: update LIMITS.`)
    if (seen.has(chunk.file)) continue
    seen.add(chunk.file)
    filesOf(chunk.imports ?? [], seen)
  }
  return seen
}

const size = (files) => [...files].filter((f) => f.endsWith('.js')).reduce((sum, f) => sum + gzipSync(readFileSync(resolve(dist, f))).length, 0) / 1000
const first = filesOf(LIMITS['the first screen'].from)
let over = false
for (const [name, { from, most }] of Object.entries(LIMITS)) {
  const files = filesOf(from)
  const own = name === 'the first screen' ? files : new Set([...files].filter((f) => !first.has(f)))
  const kb = size(own)
  over ||= kb > most
  console.log(`${kb > most ? 'TOO LARGE' : 'ok       '} ${name}: ${kb.toFixed(1)} kB of ${most} kB`)
}
process.exit(over ? 1 : 0)
