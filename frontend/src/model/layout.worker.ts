/** Runs the layout beside the page, so a large project never freezes it. */
import { computeLayout, type LayoutInput } from './layout'

self.onmessage = (event: MessageEvent<LayoutInput>) => {
  const layout = computeLayout(event.data)
  self.postMessage(layout, { transfer: [layout.nodes.buffer, layout.sizes.buffer, layout.parts.buffer] })
}
