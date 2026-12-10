import { useTranslation } from 'react-i18next'
import type { StatusTone } from './ui/Display'

// The job and task states the service reports; any other state is shown as the service wrote it.
const labels = {
  running: 'status.running', in_progress: 'status.in_progress', waiting: 'status.waiting', not_submitted: 'status.not_submitted',
  completed: 'status.completed', finished: 'status.finished', partial_failure: 'status.partial_failure', failed: 'status.failed',
  rejected: 'status.rejected', incomplete: 'status.incomplete', interrupted: 'status.interrupted', cancelled: 'status.cancelled',
  storage_failed: 'status.storage_failed', record_failed: 'status.record_failed',
} as const
// Colors follow filmstrip's status roles: green for results, straw for states that need a decision, danger for failures.
// Processing, waiting and never sent read apart: processing in the progress color, waiting in the quiet
// pending color, and a task the service never sent as a hollow mark.
const tones: Record<string, StatusTone> = {
  running: 'processing', in_progress: 'processing', waiting: 'pending', not_submitted: 'unsent',
  completed: 'ready', finished: 'ready',
  partial_failure: 'expired', interrupted: 'expired', incomplete: 'expired',
  failed: 'failed', rejected: 'failed', storage_failed: 'failed', record_failed: 'failed',
}

// The task states in which the service is generating; a task waits for a free slot in `waiting` (SP-GEVANNI-90).
export const GENERATING = ['running', 'in_progress']

export function useStatusLabel() {
  const { t } = useTranslation('playground')
  return (status: string) => Object.hasOwn(labels, status) ? t(labels[status as keyof typeof labels]) : status
}
export function statusTone(status: string): StatusTone { return tones[status] ?? 'pending' }
