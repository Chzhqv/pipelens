/**
 * The run's clock. It lives outside React: the stage reads it on every frame, the controls only now and then, so
 * playing never re-renders the page.
 */

/** How far a live view may stay behind the program. A shorter way behind than this is played at normal speed. */
const LIVE_LAG_MS = 400

type Listener = (time: number, playing: boolean) => void

export class RunClock {
  time = 0
  duration = 0
  speed = 1
  playing = false
  /** Watching a program that runs now: go faster the farther we are behind it. */
  live = false
  private last = 0
  private frame = 0
  private readonly listeners = new Set<Listener>()

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  private tell() {
    for (const listener of this.listeners) listener(this.time, this.playing)
  }

  load(duration: number) {
    this.duration = duration
    this.time = 0
    this.playing = false
    this.live = false
    this.tell()
  }

  /** The run got longer while we watch it. */
  grow(duration: number) {
    this.duration = Math.max(this.duration, duration)
    this.tell()
  }

  play() {
    if (this.duration <= 0) return
    if (this.time >= this.duration) this.time = 0
    this.playing = true
    this.last = 0
    this.next()
    this.tell()
  }

  pause() {
    this.playing = false
    this.tell()
  }

  toggle() {
    if (this.playing) this.pause()
    else this.play()
  }

  seek(time: number) {
    this.time = Math.min(Math.max(time, 0), this.duration)
    this.tell()
  }

  private next() {
    cancelAnimationFrame(this.frame)
    this.frame = requestAnimationFrame((now) => this.tick(now))
  }

  /** One frame, with its time. */
  tick(now: number) {
    if (!this.playing) return
    // A hidden tab stops the frames: do not jump ahead when it comes back.
    const passed = this.last === 0 ? 0 : Math.min(now - this.last, 100)
    this.last = now
    const hurry = this.live ? Math.min(40, Math.max(1, (this.duration - this.time) / LIVE_LAG_MS)) : 1
    this.time += passed * (this.live ? Math.max(1, this.speed) : this.speed) * hurry
    if (this.time >= this.duration) {
      this.time = this.duration
      this.playing = false
    }
    if (this.playing) this.next()
    this.tell()
  }
}
