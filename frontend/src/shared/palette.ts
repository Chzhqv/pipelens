/** The quiet tints of the parts. Hues keep away from gold (a live signal) and red (an error). */

export type Rgb = [number, number, number]

/** OKLCH to sRGB, 0 to 1 per channel. Equal lightness here looks equally light, so no part shouts. */
export function oklch(lightness: number, chroma: number, hue: number): Rgb {
  const angle = (hue * Math.PI) / 180
  const a = chroma * Math.cos(angle)
  const b = chroma * Math.sin(angle)
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3
  const linear = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
  const channel = (x: number) => Math.min(1, Math.max(0, x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055))
  return [channel(linear[0]), channel(linear[1]), channel(linear[2])]
}

const HUES = [235, 165, 300, 200, 130, 265, 340, 185, 320, 145, 250, 215, 285, 155, 355]
const GREY: Rgb = oklch(0.66, 0.006, 90)

export const SIGNAL: Rgb = [0.953, 0.78, 0.482] // --signal
export const DANGER: Rgb = [0.898, 0.525, 0.478] // --danger

/** The tint of part number `index`. Tests and tooling stay grey, so the product's own code stands out. */
export function partTint(index: number, kind: string): Rgb {
  if (kind !== 'code' || index < 0) return GREY
  return oklch(0.76, 0.078, HUES[index % HUES.length])
}

export const cssColor = (color: Rgb, alpha = 1) =>
  `rgb(${color.map((c) => Math.round(c * 255)).join(' ')}${alpha < 1 ? ` / ${alpha}` : ''})`
