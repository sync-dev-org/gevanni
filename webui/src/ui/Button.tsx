import { Button as BaseButton } from '@base-ui/react/button'
import { isValidElement, type ComponentProps } from 'react'

type Props = ComponentProps<typeof BaseButton> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; size?: 'normal' | 'small' }

// As filmstrip's shared Button: rendered as an anchor or a React Router Link, it keeps native link semantics and keys.
export function Button({ variant = 'secondary', size = 'normal', type = 'button', className = '', render, nativeButton, ...props }: Props) {
  const link = isValidElement<{ to?: unknown }>(render) && (render.type === 'a' || 'to' in render.props)
  return <BaseButton type={type} className={`ui-button ui-button-${variant} ui-button-${size} ${className}`} {...props}
    render={render} nativeButton={link ? false : nativeButton} role={link ? undefined : props.role}
    onKeyDown={link ? event => { props.onKeyDown?.(event); event.preventBaseUIHandler() } : props.onKeyDown}
    onKeyUp={link ? event => { props.onKeyUp?.(event); event.preventBaseUIHandler() } : props.onKeyUp} />
}

// filmstrip's IconButton, with the browser's own tooltip in place of filmstrip's: the label names the icon's action.
export function IconButton({ label, className = '', ...props }: Props & { label: string }) {
  return <Button {...props} aria-label={label} title={label} className={`ui-icon-button ${className}`} />
}
