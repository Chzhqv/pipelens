/** Costs of a cheap model are tiny, so keep two meaningful digits instead of showing $0.0000. */
export function formatCost(usd: number): string {
  const digits = usd > 0 ? Math.max(4, 1 - Math.floor(Math.log10(usd))) : 4
  return `$${usd.toFixed(Math.min(digits, 12))}`
}
