import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { CODE_WARNING } from './panels/warnings'
import { useFlowStore } from './store/flowStore'

const store = () => useFlowStore.getState()
const health = { status: 'ok', version: '0.1.0', schema_version: 1 }

/** Health answers as given; the flow list is empty. */
function stubFetch(healthStatus = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) =>
      url === '/api/health'
        ? new Response(JSON.stringify(health), { status: healthStatus })
        : new Response('[]'),
    ),
  )
}

beforeEach(() => {
  localStorage.clear()
  store().newFlow()
  stubFetch()
})
afterEach(() => vi.unstubAllGlobals())

describe('App', () => {
  it('shows backend ok when /api/health answers', async () => {
    render(<App />)
    expect(await screen.findByText('backend ok')).toBeInTheDocument()
  })

  it('shows backend down when the request fails', async () => {
    stubFetch(500)
    render(<App />)
    expect(await screen.findByText('backend down')).toBeInTheDocument()
  })

  it('offers the 8 pipeline node types, not "step"', async () => {
    render(<App />)
    const palette = await screen.findByRole('complementary', { name: 'Node palette' })
    const names = [...palette.querySelectorAll('button')].map((b) => b.textContent)
    expect(names).toEqual(['Input', 'Prompt', 'LLM', 'Retriever', 'HTTP', 'Code', 'Condition', 'Output'])
  })

  it('warns about code both on the node and in its settings', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Code' }))
    expect(screen.getAllByText(CODE_WARNING)).toHaveLength(2)
  })

  it('edits the environment variables a code node may read, keeping names only', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Code' }))
    expect(screen.getByText('Env: none')).toBeInTheDocument()

    const box = screen.getByRole('textbox', { name: /Environment variables/ })
    fireEvent.change(box, { target: { value: 'OPENAI_API_KEY=sk-secret, my-var OPENAI_API_KEY' } })
    fireEvent.blur(box)

    expect(store().nodes[0].data.node.settings).toMatchObject({ env: ['OPENAI_API_KEY', 'my_var'] })
    expect(box).toHaveValue('OPENAI_API_KEY, my_var')
    expect(screen.getByText('Env: OPENAI_API_KEY, my_var')).toBeInTheDocument()
    expect(JSON.stringify(store().toFlow())).not.toContain('sk-secret')
  })

  it('shows and edits the notes of a node', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'LLM' }))
    act(() => store().updateNode('llm_1', { notes: 'The code used gpt-4o-mini.' }))
    const box = screen.getByRole('textbox', { name: 'Notes' })
    expect(box).toHaveValue('The code used gpt-4o-mini.')
    fireEvent.change(box, { target: { value: 'done' } })
    fireEvent.blur(box)
    expect(store().nodes[0].data.node.notes).toBe('done')
  })

  it('commits a template when the box loses focus, and the node gets the new port', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Prompt' }))
    const box = screen.getByRole('textbox', { name: /Template/ })

    fireEvent.change(box, { target: { value: 'Hi {{ name }}' } })
    expect(store().nodes[0].data.node.inputs?.map((p) => p.name)).toEqual(['question'])
    fireEvent.blur(box)

    expect(store().nodes[0].data.node.inputs?.map((p) => p.name)).toEqual(['name'])
    expect(screen.getByTitle('name: text')).toBeInTheDocument()
  })

  it('does not lose a draft when another node gets selected without a blur', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'LLM' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Model' }), { target: { value: 'my/model' } })
    act(() => void store().addNode('input', { x: 0, y: 0 }))
    expect(store().nodes[0].data.node.settings).toMatchObject({ model: 'my/model' })
  })

  it('shows the stored value again when a typed number is out of range', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'LLM' }))
    const box = screen.getByRole('textbox', { name: /Temperature/ })
    for (const typed of ['9', '7']) {
      fireEvent.change(box, { target: { value: typed } })
      fireEvent.blur(box)
      expect(box).toHaveValue('2')
    }
    expect(store().nodes[0].data.node.settings).toMatchObject({ temperature: 2 })
  })

  it('paints a node with a validation problem and shows the message', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Output' }))
    act(() => store().setProblems([{ code: 'input_missing', message: 'Not connected.', node_id: 'output_1' }]))
    const node = screen.getByTestId('node-output_1')
    expect(node).toHaveClass('node-invalid')
    expect(node).toHaveAttribute('title', 'Not connected.')
  })

  it('loads an imported map without editing tools', async () => {
    const { readFileSync } = await import('node:fs')
    const { resolve } = await import('node:path')
    const map = JSON.parse(readFileSync(resolve(import.meta.dirname, '../../../samples/flows/map_support_bot.json'), 'utf8'))
    render(<App />)
    act(() => store().load(map, true))
    expect(screen.getByTestId(`node-${map.nodes[0].id}`)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'LLM' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  })
})
