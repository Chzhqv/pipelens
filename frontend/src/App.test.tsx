import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => vi.unstubAllGlobals())

describe('App', () => {
  it('shows backend ok when /api/health answers', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ status: 'ok', version: '0.1.0', schema_version: 1 }))),
    )
    render(<App />)
    expect(await screen.findByText('backend ok')).toBeInTheDocument()
  })

  it('shows backend down when the request fails', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('nope', { status: 500 })))
    render(<App />)
    expect(await screen.findByText('backend down')).toBeInTheDocument()
  })
})
