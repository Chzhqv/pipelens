/** For what cannot be taken back: the first press asks, the second one does it. Going elsewhere takes the question back. */
import { useState } from 'react'
import { Button, IconButton } from './Button'
import type { IconName } from './Icon'

interface Props {
  /** What the button says, or the name of the icon button. */
  name: string
  question: string
  icon?: IconName
  disabled?: boolean
  onConfirm: () => void
}

export function ConfirmButton({ name, question, icon, disabled, onConfirm }: Props) {
  const [asking, setAsking] = useState(false)
  if (asking) {
    return <Button look="solid" className="is-asking" autoFocus disabled={disabled} onBlur={() => setAsking(false)} onClick={() => { setAsking(false); onConfirm() }}>{question}</Button>
  }
  return icon ? <IconButton icon={icon} name={name} disabled={disabled} onClick={() => setAsking(true)} /> : <Button disabled={disabled} onClick={() => setAsking(true)}>{name}</Button>
}
