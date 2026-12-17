/** Colours for code, one line at a time: words of the language, texts, numbers, comments. Simple on purpose. */

export type Token = [kind: '' | 'w' | 's' | 'n' | 'c' | 'f', text: string]

const WORDS: Record<string, string> = {
  python: 'and as assert async await break case class continue def del elif else except finally for from global if import in is lambda match None nonlocal not or pass raise return self True False try while with yield',
  typescript: 'abstract as async await break case catch class const continue default delete do else enum export extends false finally for from function get if implements import in instanceof interface let new null of private protected public readonly return satisfies set static super switch this throw true try type typeof undefined var void while yield',
  rust: 'as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while',
}
WORDS.javascript = WORDS.typescript

const wordSets = new Map(Object.entries(WORDS).map(([language, words]) => [language, new Set(words.split(' '))]))
const PARTS = {
  hash: /(#.*$)|("""|'''|[rbfu]{0,2}"(?:[^"\\]|\\.)*"?|[rbfu]{0,2}'(?:[^'\\]|\\.)*'?)|(\b\d[\w.]*)|([A-Za-z_]\w*)(?=(\s*\()?)/g,
  slash: /(\/\/.*$|\/\*.*?(?:\*\/|$)|^\s*\*.*$)|("(?:[^"\\]|\\.)*"?|`(?:[^`\\]|\\.)*`?|'(?:[^'\\]|\\.)*')|(\b\d[\w.]*)|([A-Za-z_$][\w$]*)(?=(\s*\()?)/g,
}

export function highlight(line: string, language: string): Token[] {
  const words = wordSets.get(language)
  if (!words) return [['', line]]
  const tokens: Token[] = []
  let end = 0
  for (const match of line.matchAll(language === 'python' ? PARTS.hash : PARTS.slash)) {
    if (match.index > end) tokens.push(['', line.slice(end, match.index)])
    const [text, note, quoted, number, name, call] = match
    tokens.push([note ? 'c' : quoted ? 's' : number ? 'n' : words.has(name) ? 'w' : call ? 'f' : '', text])
    end = match.index + text.length
  }
  if (end < line.length) tokens.push(['', line.slice(end)])
  return tokens
}

/** Lines inside a Python triple-quoted text have no quote of their own: find them by counting. */
export function highlightAll(lines: string[], language: string): Token[][] {
  if (language !== 'python') return lines.map((line) => highlight(line, language))
  let inside: string | null = null
  return lines.map((line) => {
    const before = inside
    for (const [mark] of line.matchAll(/"""|'''/g)) inside = inside === null ? mark : inside === mark ? null : inside
    if (before !== null || inside !== null) {
      const open = before === null ? line.indexOf(inside!) : 0
      const close = inside === null ? line.lastIndexOf(before!) + 3 : line.length
      return [...highlight(line.slice(0, open), language), ['s', line.slice(open, close)] as Token, ...highlight(line.slice(close), language)].filter(([, text]) => text)
    }
    return highlight(line, language)
  })
}
