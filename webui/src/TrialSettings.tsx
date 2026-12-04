import { useState } from 'react'
import { Collapsible } from '@base-ui/react/collapsible'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { isMobile } from './ui/mobile'
import { Icon } from './ui/Icon'
import type { InputDescriptor, Job } from './types'

type Row = { key: string; label: string; value: unknown }

function isDescriptor(value: unknown): value is InputDescriptor {
  return value !== null && typeof value === 'object' && 'digest' in value && 'filename' in value
}
function isEmpty(value: unknown) {
  return value === null || value === undefined || (Array.isArray(value) && value.length === 0)
}
// `unset` is the display language's word for a value that is not set.
export function formatValue(value: unknown, unset: string): string {
  if (value === null || value === undefined) return unset
  if (typeof value === 'string') return value
  if (isDescriptor(value)) return value.filename
  if (Array.isArray(value) && value.length > 0 && value.every(isDescriptor)) return value.map(item => item.filename).join('\n')
  return JSON.stringify(value)
}

function rows(job: Job, t: TFunction<'playground'>): Row[] {
  return [
    ...Object.entries(job.parameters).map(([key, value]) => ({ key: `parameters.${key}`, label: key, value })),
    { key: 'iterations', label: t('settings.iterations'), value: job.iterations ?? 1 },
    { key: 'max_concurrency', label: t('settings.maxConcurrency'), value: job.max_concurrency ?? 8 },
    ...(job.matrix_axes == null ? [] : [{ key: 'matrix_axes', label: t('settings.matrixAxes'), value: job.matrix_axes }]),
  ]
}

// Values that differ from the earlier trial of the same model, so a refinement step reads at a glance.
function changedKeys(job: Job, t: TFunction<'playground'>, previous?: Job) {
  if (!previous) return new Set<string>()
  const before = new Map(rows(previous, t).map(row => [row.key, JSON.stringify(row.value ?? null)]))
  const after = rows(job, t)
  const keys = new Set([...before.keys(), ...after.map(row => row.key)])
  const now = new Map(after.map(row => [row.key, JSON.stringify(row.value ?? null)]))
  return new Set([...keys].filter(key => (before.get(key) ?? 'null') !== (now.get(key) ?? 'null')))
}

// Open beside the result on wide screens; on phones the result comes first and the settings open on request.
export function TrialSettings({ job, previous }: { job: Job; previous?: Job }) {
  const { t } = useTranslation('playground')
  const [defaultOpen] = useState(() => !isMobile())
  const changed = changedKeys(job, t, previous)
  // A parameter the earlier trial set and this one left out is listed as unset.
  const dropped = previous ? Object.keys(previous.parameters).filter(key => !(key in job.parameters)).map(key => ({ key: `parameters.${key}`, label: key, value: undefined })) : []
  // Unset values stay out of the list unless this trial is the one that cleared them.
  const shown = [...rows(job, t), ...dropped].filter(row => !isEmpty(row.value) || changed.has(row.key))
  const changes = shown.filter(row => changed.has(row.key)).length
  return <Collapsible.Root className="trial-settings" defaultOpen={defaultOpen}>
    <Collapsible.Trigger className="trial-settings-trigger">
      <span>{t('settings.title')}</span>
      {changes > 0 && <span className="settings-changes">{t('settings.changes', { count: changes })}</span>}
      <Icon name="chevronDown" />
    </Collapsible.Trigger>
    <Collapsible.Panel>
      <dl className="settings-list">
        {shown.map(row => {
          const text = formatValue(row.value, t('settings.unset'))
          // Prose such as a prompt takes the full width of the list instead of the value column.
          return <div key={row.key} className="settings-row" data-changed={changed.has(row.key) || undefined} data-long={text.length > 32 || text.includes('\n') || undefined}>
            <dt>{row.label}</dt>
            <dd>{text}{changed.has(row.key) && <span className="sr-only">{' '}{t('settings.changed')}</span>}</dd>
          </div>
        })}
      </dl>
    </Collapsible.Panel>
  </Collapsible.Root>
}
