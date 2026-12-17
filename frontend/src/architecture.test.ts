/**
 * The rules that keep this frontend easy to change (README.md beside this file). A rule that is only written down is
 * broken within a month, so this test reads the imports.
 */
import { readdirSync, readFileSync } from 'node:fs'
import { dirname, join, normalize, relative, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const SRC = import.meta.dirname
const MOST_LINES = 300

interface File {
  path: string
  text: string
  /** Own files as paths below src, packages by name. */
  imports: string[]
}

const files: File[] = readdirSync(SRC, { recursive: true, encoding: 'utf8' })
  .filter((path) => /\.(ts|tsx|css)$/.test(path))
  .map((path) => path.replaceAll('\\', '/'))
  .filter((path) => !path.startsWith('classic/'))
  .map((path) => {
    const text = readFileSync(join(SRC, path), 'utf8')
    const imports = [...text.matchAll(/(?:from|import)\s*\(?\s*'([^']+)'/g)].map(([, name]) =>
      name.startsWith('.') ? normalize(relative(SRC, resolve(SRC, dirname(path), name))).replaceAll('\\', '/') : name,
    )
    return { path, text, imports }
  })

const product = files.filter((f) => !/\.test\.tsx?$/.test(f.path) && !f.path.startsWith('shared/test/'))
const inside = (folder: string) => product.filter((f) => f.path.startsWith(`${folder}/`))
const broken = (list: File[], forbidden: (name: string, file: File) => boolean) =>
  list.flatMap((file) => file.imports.filter((name) => forbidden(name, file)).map((name) => `${file.path} imports ${name}`))
const under = (...folders: string[]) => (name: string) => folders.some((folder) => name.startsWith(`${folder}/`))
const isReact = (name: string) => /^react(-dom)?($|\/)/.test(name)
const isThree = (name: string) => /^three($|\/)/.test(name)

describe('architecture', () => {
  it('finds the files it is meant to check', () => {
    for (const folder of ['app', 'engine', 'features', 'model', 'shared', 'ui']) expect(inside(folder).length, folder).toBeGreaterThan(2)
    expect(inside('features').flatMap((f) => f.imports).filter(under('model')).length).toBeGreaterThan(10)
  })

  it('the engine knows nothing of React, the stores or the network', () => {
    expect(broken(inside('engine'), (name) => isReact(name) || name === 'zustand' || under('app', 'features', 'model', 'ui', 'shared/api')(name))).toEqual([])
  })

  it('only the engine uses three', () => {
    expect(broken(product.filter((f) => !f.path.startsWith('engine/')), isThree)).toEqual([])
  })

  it('the model has no components and does not know who shows it', () => {
    expect(broken(inside('model'), (name) => isReact(name) || under('app', 'features', 'engine', 'ui')(name))).toEqual([])
    expect(inside('model').filter((f) => f.path.endsWith('.tsx')).map((f) => f.path)).toEqual([])
  })

  it('basic components know no stores and no server', () => {
    expect(broken(inside('ui'), under('app', 'features', 'model', 'engine', 'shared/api'))).toEqual([])
  })

  it('shared code imports nothing above it', () => {
    expect(broken(inside('shared'), under('app', 'features', 'model', 'engine', 'ui', 'classic'))).toEqual([])
  })

  it('features do not import each other or the app', () => {
    const feature = (path: string) => path.split('/')[1]
    expect(broken(inside('features'), (name, file) => under('app')(name) || (under('features')(name) && feature(name) !== feature(file.path)))).toEqual([])
  })

  it('the old builder is opened by main.tsx only', () => {
    expect(broken(product.filter((f) => f.path !== 'main.tsx'), under('classic'))).toEqual([])
  })

  it('no file is too long to read in one go', () => {
    const long = product.filter((f) => f.path !== 'shared/api/types.gen.ts').map((f) => [f.path, f.text.split('\n').length] as const)
    expect(long.filter(([, lines]) => lines > MOST_LINES)).toEqual([])
  })

  it('colours come from the tokens', () => {
    const own = inside('features').concat(inside('app')).filter((f) => f.path.endsWith('.css')).flatMap((f) =>
      [...f.text.matchAll(/#[0-9a-f]{3,8}\b/gi)].map(([color]) => `${f.path}: ${color}`),
    )
    expect(own).toEqual([])
  })
})
