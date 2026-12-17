/**
 * Follows WS /api/runs/{id}/events. If the connection drops before `run_finished`,
 * it reconnects and asks only for the events it has not seen (`?after_seq=N`).
 */
import type { RunEvent } from '../../shared/api/types.gen'

/** The server's close code for a run id it does not know. */
export const NO_SUCH_RUN = 4404

export type Connection = 'connecting' | 'open' | 'done' | 'lost' | 'no_such_run'

export interface RunListener {
  /** The highest `seq` applied so far. */
  lastSeq: () => number
  onEvent: (event: RunEvent) => void
  onConnection: (state: Connection) => void
}

export interface SocketOptions {
  makeSocket?: (url: string) => WebSocket
  /** Wait before reconnect number `attempt` (1, 2, ...). */
  delayMs?: (attempt: number) => number
  /** Give up after this many tries in a row that brought no new event. */
  maxAttempts?: number
}

export function eventsUrl(runId: string, afterSeq: number): string {
  const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${scheme}//${location.host}/api/runs/${encodeURIComponent(runId)}/events?after_seq=${afterSeq}`
}

/** Start following a run. Returns a function that stops following. */
export function watchRun(runId: string, listener: RunListener, options: SocketOptions = {}): () => void {
  const {
    makeSocket = (url) => new WebSocket(url),
    delayMs = (attempt) => Math.min(500 * 2 ** (attempt - 1), 5000),
    maxAttempts = 8,
  } = options
  let socket: WebSocket
  let timer: ReturnType<typeof setTimeout> | undefined
  let attempts = 0
  let stopped = false

  const stop = () => {
    stopped = true
    clearTimeout(timer)
    socket.close()
  }

  const onMessage = (data: string) => {
    const event = JSON.parse(data) as RunEvent
    const before = listener.lastSeq()
    listener.onEvent(event)
    if (listener.lastSeq() > before) {
      attempts = 0
      if (event.type === 'run_finished') {
        listener.onConnection('done')
        stop()
      }
    } else if (event.seq > before + 1) {
      socket.close() // we missed something: reconnect and replay
    }
  }

  const onClose = (code: number) => {
    if (stopped) return
    if (code === NO_SUCH_RUN) return listener.onConnection('no_such_run')
    attempts += 1
    if (attempts > maxAttempts) return listener.onConnection('lost')
    listener.onConnection('connecting')
    timer = setTimeout(connect, delayMs(attempts))
  }

  function connect() {
    const current = makeSocket(eventsUrl(runId, listener.lastSeq()))
    socket = current
    // Ignore anything a replaced or stopped socket still delivers.
    const live = () => !stopped && socket === current
    current.onopen = () => live() && listener.onConnection('open')
    current.onmessage = (message) => live() && onMessage(message.data as string)
    current.onclose = (event) => live() && onClose(event.code)
  }

  listener.onConnection('connecting')
  connect()
  return stop
}
