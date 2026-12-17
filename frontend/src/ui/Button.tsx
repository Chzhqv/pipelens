import type { ButtonHTMLAttributes, ReactNode, Ref } from 'react'
import { Icon, type IconName } from './Icon'

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: 'plain' | 'solid' | 'main'
  icon?: IconName
  on?: boolean
  children?: ReactNode
  ref?: Ref<HTMLButtonElement>
}

export function Button({ look = 'plain', icon, on, className = '', children, ...rest }: Props) {
  const classes = ['button', look !== 'plain' && `is-${look}`, on && 'is-on', !children && 'is-icon', className].filter(Boolean)
  return (
    <button type="button" className={classes.join(' ')} {...rest}>
      {icon && <Icon name={icon} />}
      {children}
    </button>
  )
}

/** A button that is only an icon. Its name is needed: it is the tooltip and what a screen reader says. */
export function IconButton({ name, icon, keys, ...rest }: Omit<Props, 'children' | 'name'> & { name: string; icon: IconName; keys?: string }) {
  return <Button icon={icon} aria-label={name} title={keys ? `${name}  (${keys})` : name} {...rest} />
}
