/** One set of line icons on a 16 px grid. An icon is decoration: the button around it carries the name. */
const PATHS = {
  search: 'M7 12A5 5 0 1 0 7 2a5 5 0 0 0 0 10ZM14 14l-3.4-3.4',
  chevron: 'M6 3.5 10.5 8 6 12.5',
  down: 'M3.5 6 8 10.5 12.5 6',
  back: 'M9.5 3.5 5 8l4.5 4.5',
  close: 'M4 4l8 8M12 4l-8 8',
  plus: 'M8 3v10M3 8h10',
  minus: 'M3 8h10',
  play: 'M5 3.2v9.6L12.8 8 5 3.2Z',
  pause: 'M5.5 3.5v9M10.5 3.5v9',
  next: 'M4 3.5 9.5 8 4 12.5v-9ZM12 3.5v9',
  previous: 'M12 3.5 6.5 8l5.5 4.5v-9ZM4 3.5v9',
  stop: 'M4.5 4.5h7v7h-7z',
  record: 'M8 13A5 5 0 1 0 8 3a5 5 0 0 0 0 10ZM8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z',
  trace: 'M3 12.5h3.5v-4h3v-4H13',
  map: 'M8 8 3.6 4.4M8 8l4.6-2.6M8 8l1.4 4.6M8 9.6a1.6 1.6 0 1 0 0-3.2 1.6 1.6 0 0 0 0 3.2ZM3 4.8a1 1 0 1 0 0-2 1 1 0 0 0 0 2ZM13.2 6a1 1 0 1 0 0-2 1 1 0 0 0 0 2ZM9.7 14.4a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z',
  diagram: 'M2.5 3h4v3h-4zM9.5 10h4v3h-4zM4.5 6v5.5h5M9.5 3h4v3h-4zM6.5 4.5h3',
  overview: 'M3 13V8M6.4 13V3.5M9.8 13V6.5M13 13v-3',
  windows: 'M2.5 3h6v4.5h-6zM10.5 5.2h3M10.5 5.2v0M7.5 9.5h6V13h-6zM2.5 11.2h5',
  fit: 'M3 6V3h3M10 3h3v3M13 10v3h-3M6 13H3v-3',
  incoming: 'M13 3 5 11M5 5.5V11h5.5',
  outgoing: 'M3.5 12.5l8-8M6 4.5h5.5V10',
  outside: 'M9 3h4v4M13 3 7.5 8.5M11 9.5V13H3V5h3.5',
  warning: 'M8 3 2.5 12.8h11L8 3ZM8 7v2.7M8 11.2v.1',
  trash: 'M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5',
  copy: 'M6 6h7v7H6zM10 6V3H3v7h3',
  folder: 'M2.5 12.5v-9H6l1.5 1.8h6v7.2z',
  more: 'M3.5 8h.1M8 8h.1M12.5 8h.1',
  check: 'M3.5 8.5 6.5 11.5 12.5 4.5',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}
