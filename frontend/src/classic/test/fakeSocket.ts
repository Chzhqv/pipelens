/** A stand-in for the browser WebSocket that tests drive by hand. */
import type { RunEvent } from '../../shared/api/types.gen'

export class FakeSocket {
  static all: FakeSocket[] = []
  static last = () => FakeSocket.all.at(-1)!
  static make = (url: string) => new FakeSocket(url) as unknown as WebSocket

  onopen: (() => void) | null = null
  onmessage: ((message: { data: string }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null
  closed = false
  readonly url: string

  constructor(url: string) {
    this.url = url
    FakeSocket.all.push(this)
  }

  send(...events: RunEvent[]) {
    this.onopen?.()
    for (const event of events) this.onmessage?.({ data: JSON.stringify(event) })
  }

  /** The server or network closes the connection. */
  drop(code = 1006) {
    this.closed = true
    this.onclose?.({ code })
  }

  /** The client closes it. A real socket reports that later; so does this one. */
  close() {
    if (this.closed) return
    this.closed = true
    queueMicrotask(() => this.onclose?.({ code: 1000 }))
  }
}
