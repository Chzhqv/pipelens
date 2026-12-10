/** True when the system asks for less motion. Read fresh each time: the tour re-renders on every stop. */
export const prefersLessMotion = () =>
  typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
