import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { Trial } from './types'
import { Button } from './ui/Button'
import { ConfirmDialog } from './ui/ConfirmDialog'
import type { Refusal } from './useTrials'

export type Selection = ReturnType<typeof useSelection>

// Choosing jobs of a history to remove together (SP-GEVANNI-159). Selection starts from the history's heading and lays a
// checkbox over each item, whatever the item's shape, so the top page's tiles and the model page's rows take it as they
// are. Until selection starts, the history is unchanged.
export function useSelection(trials: Trial[], removeMany: (ids: string[]) => Promise<Refusal[]>) {
  const [active, setActive] = useState(false)
  const [chosen, setChosen] = useState<string[]>([])
  const [refused, setRefused] = useState<Refusal[]>([])
  // A job that left the history, by this screen or another, is no longer chosen.
  const present = chosen.filter(id => trials.some(trial => trial.id === id))
  return {
    active, chosen: present, refused,
    start() { setActive(true); setRefused([]) },
    stop() { setActive(false); setChosen([]); setRefused([]) },
    toggle(id: string) { setChosen(previous => previous.includes(id) ? previous.filter(item => item !== id) : [...previous, id]) },
    // The refused jobs stay chosen with their reasons, so they can be removed once the service has finished them.
    async removeChosen() {
      const result = await removeMany(present)
      setRefused(result)
      setChosen(result.map(item => item.id))
      if (result.length === 0) setActive(false)
    },
  }
}

// The history heading's controls: Select, or while selecting, the count, the removal and Done.
export function SelectionBar({ selection, disabled }: { selection: Selection; disabled?: boolean }) {
  const { t } = useTranslation('playground')
  if (!selection.active) return <Button size="small" variant="ghost" disabled={disabled} onClick={selection.start}>{t('selection.start')}</Button>
  const count = selection.chosen.length
  return <div className="selection-bar">
    <span className="selection-count" aria-live="polite">{t('selection.count', { count })}</span>
    <ConfirmDialog trigger={<Button size="small" variant="danger" disabled={count === 0}>{t('selection.remove')}</Button>}
      title={t('selection.confirmTitle', { count })} description={t('selection.confirmDescription', { count })}
      cancelLabel={t('removeJob.keep')} confirmLabel={t('selection.confirm', { count })} onConfirm={() => void selection.removeChosen()} />
    <Button size="small" variant="ghost" onClick={selection.stop}>{t('selection.done')}</Button>
  </div>
}

// Each job the service would not delete, by its model and ID, with the reason the service gave.
export function SelectionRefusals({ selection, trials }: { selection: Selection; trials: Trial[] }) {
  const { t } = useTranslation('playground')
  if (selection.refused.length === 0) return null
  return <div className="ui-error ui-message history-error selection-refusals" role="alert">
    <p>{t('selection.refused', { count: selection.refused.length })}</p>
    <ul>{selection.refused.map(item => {
      const trial = trials.find(candidate => candidate.id === item.id)
      return <li key={item.id}>{t('selection.refusedJob', { model: trial?.job?.app_id ?? trial?.model ?? '', id: item.id, reason: item.message })}</li>
    })}</ul>
  </div>
}

// One history item. While selecting, the item is not operable and a checkbox covers it, so pressing anywhere on it
// chooses it.
export function Selectable({ selection, trial, children }: { selection?: Selection; trial: Trial; children: ReactNode }) {
  const { t } = useTranslation('playground')
  if (!selection?.active) return children
  const checked = selection.chosen.includes(trial.id)
  return <div className="selectable" data-selected={checked || undefined}>
    <div className="selectable-item" inert>{children}</div>
    <label className="selectable-cover">
      <input type="checkbox" className="selectable-check" checked={checked} onChange={() => selection.toggle(trial.id)} />
      <span className="sr-only">{t('selection.item', { model: trial.job?.app_id ?? trial.model ?? '', id: trial.id })}</span>
    </label>
  </div>
}
