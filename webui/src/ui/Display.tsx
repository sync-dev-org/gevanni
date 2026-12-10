import type { ReactElement, ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

// The same shapes as filmstrip's shared EmptyState and StatusBadge.
export function EmptyState({ icon = 'image', title, description, action }: { icon?: IconName; title: string; description: string; action?: ReactElement }) {
  return <div className="ui-empty-state"><Icon name={icon} width="32" height="32" /><h3>{title}</h3><p>{description}</p>{action}</div>
}

// filmstrip's status tones, and gevanni's own `unsent` for a task the service never sent.
export type StatusTone = 'ready' | 'processing' | 'pending' | 'expired' | 'failed' | 'unsent'
export function StatusBadge({ tone, children }: { tone: StatusTone; children: ReactNode }) {
  return <span className={`ui-status ui-status-${tone}`}>{children}</span>
}
