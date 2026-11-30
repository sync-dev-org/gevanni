import { Button as BaseButton } from '@base-ui/react/button'
import type { ComponentProps } from 'react'

type Props = ComponentProps<typeof BaseButton> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger' }

export function Button({ variant = 'secondary', type = 'button', className = '', ...props }: Props) {
  return <BaseButton type={type} className={`ui-button ui-button-${variant} ${className}`} {...props} />
}
