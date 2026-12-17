/**
 * An order in which most calls go from an earlier thing to a later one: callers first. What still goes backwards is
 * worth a look, because it ties the two together. `calls[a][b]`: calls from a to b.
 */
export function callersFirst(items: number[], calls: number[][]): number[] {
  const left = new Set(items)
  const first: number[] = []
  const last: number[] = []
  while (left.size) {
    const rest = [...left].map((item) => {
      let out = 0
      let back = 0
      for (const other of left) {
        if (other === item) continue
        out += calls[item][other]
        back += calls[other][item]
      }
      return { item, out, back }
    })
    // Nobody left calls it: it goes first. It calls nobody left: it goes last. Else the one that mostly calls.
    const source = rest.filter((r) => r.back === 0 && r.out > 0).sort((a, b) => b.out - a.out)[0]
    const sink = source ? undefined : rest.filter((r) => r.out === 0).sort((a, b) => a.back - b.back)[0]
    const chosen = source ?? sink ?? rest.sort((a, b) => b.out - b.back - (a.out - a.back))[0]
    left.delete(chosen.item)
    if (sink) last.unshift(chosen.item)
    else first.push(chosen.item)
  }
  return [...first, ...last]
}
