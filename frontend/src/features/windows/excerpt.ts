/** Which lines of a function a small window shows. */

/** The call in the middle, with a line or two around it, never outside the function. */
export function around(line: number, first: number, last: number, room: number): number[] {
  const start = Math.max(first, Math.min(line - Math.floor((room - 1) / 2), last - room + 1))
  return Array.from({ length: Math.min(room, last - start + 1) }, (_, i) => start + i)
}

/** A short function whole; of a long one its first line and the lines that call something. */
export function outline(calls: number[], first: number, last: number, room: number): number[] {
  if (last - first < room) return around(first, first, last, room)
  const lines = [...new Set([first, ...calls])].filter((line) => line >= first && line <= last).sort((a, b) => a - b).slice(0, room)
  // Room left over goes to the lines after the first one: that is where a function says what it is about.
  for (let line = first + 1; lines.length < Math.min(room, 5) && line <= last; line++) if (!lines.includes(line)) lines.push(line)
  return lines.sort((a, b) => a - b)
}
