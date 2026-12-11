import { Collapsible } from '@base-ui/react/collapsible'
import type { RJSFSchema } from '@rjsf/utils'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { Icon } from './ui/Icon'
import { DEFAULT_ITERATIONS, DEFAULT_MAX_CONCURRENCY } from './jobDefaults'
import type { InputDescriptor, Job } from './types'

// `lines` holds a matrix's axes, one line each, in place of its JSON.
type Row = { key: string; label: string; value: unknown; lines?: string[] | null }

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

// A parameter's name as the form shows it (SP-GEVANNI-88): its schema title, or its key where the schema gives none.
export function fieldTitle(schema: RJSFSchema | undefined, key: string) {
  const field = schema?.properties?.[key]
  return field && typeof field === 'object' && typeof field.title === 'string' && field.title ? field.title : key
}

// One line for each axis of a matrix (SP-GEVANNI-44): the parameters it varies, how many values it takes and the values,
// as "Aspect Ratio × 3: 16:9, 1:1, 9:16". An axis that varies several parameters together lists each set of values in
// parentheses. A value of null, which keeps the parameter at the job's value, reads as the form names it. A matrix of any
// other shape has no lines and shows as its JSON.
function matrixLines(matrix: unknown, name: (key: string) => string, t: TFunction<'playground'>): string[] | null {
  const axes = matrix && typeof matrix === 'object' ? (matrix as { axes?: unknown }).axes : undefined
  if (!Array.isArray(axes)) return null
  const jobValue = t('matrix.jobValue', { ns: 'schemaForm' })
  const list = (values: unknown[]) => values.map(value => formatValue(value, jobValue)).join(t('settings.valueSeparator'))
  const lines: string[] = []
  for (const axis of axes) {
    const { field, values, fields, value_set: sets } = (axis && typeof axis === 'object' ? axis : {}) as Record<string, unknown>
    if (typeof field === 'string' && Array.isArray(values)) {
      lines.push(t('settings.matrixAxis', { fields: name(field), size: values.length, values: list(values) }))
    } else if (Array.isArray(fields) && fields.every(item => typeof item === 'string') && Array.isArray(sets) && sets.every(Array.isArray)) {
      const groups = sets.map(set => t('settings.matrixGroup', { values: list(set) })).join(t('settings.valueSeparator'))
      lines.push(t('settings.matrixAxis', { fields: fields.map(name).join(t('settings.fieldSeparator')), size: sets.length, values: groups }))
    } else return null
  }
  return lines
}

function rows(job: Job, t: TFunction<'playground'>, schema?: RJSFSchema): Row[] {
  const name = (key: string) => fieldTitle(schema, key)
  return [
    ...Object.entries(job.parameters).map(([key, value]) => ({ key: `parameters.${key}`, label: name(key), value })),
    { key: 'iterations', label: t('settings.iterations'), value: job.iterations ?? DEFAULT_ITERATIONS },
    { key: 'max_concurrency', label: t('settings.maxConcurrency'), value: job.max_concurrency ?? DEFAULT_MAX_CONCURRENCY },
    ...(job.matrix_axes == null ? [] : [{ key: 'matrix_axes', label: t('settings.matrixAxes'), value: job.matrix_axes, lines: matrixLines(job.matrix_axes, name, t) }]),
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

// Whether the settings are open is the trial's to keep (TrialEntry). The model's `schema` names the parameters by their
// titles, as the form does.
type Props = { job: Job; schema?: RJSFSchema; previous?: Job; open: boolean; onOpenChange: (open: boolean) => void }

export function TrialSettings({ job, schema, previous, open, onOpenChange }: Props) {
  const { t } = useTranslation('playground')
  const changed = changedKeys(job, t, previous)
  // A parameter the earlier trial set and this one left out is listed as unset.
  const dropped: Row[] = previous ? Object.keys(previous.parameters).filter(key => !(key in job.parameters)).map(key => ({ key: `parameters.${key}`, label: fieldTitle(schema, key), value: undefined })) : []
  // Unset values stay out of the list unless this trial is the one that cleared them.
  const shown = [...rows(job, t, schema), ...dropped].filter(row => !isEmpty(row.value) || changed.has(row.key))
  const changes = shown.filter(row => changed.has(row.key)).length
  return <Collapsible.Root className="trial-settings" open={open} onOpenChange={onOpenChange}>
    <Collapsible.Trigger className="trial-settings-trigger">
      <span>{t('settings.title')}</span>
      {changes > 0 && <span className="settings-changes">{t('settings.changes', { count: changes })}</span>}
      <Icon name="chevronDown" />
    </Collapsible.Trigger>
    <Collapsible.Panel>
      <dl className="settings-list">
        {shown.map(row => {
          const text = row.lines ? row.lines.join('\n') : formatValue(row.value, t('unset', { ns: 'schemaForm' }))
          // Prose such as a prompt, and a matrix's lines, take the full width of the list instead of the value column.
          return <div key={row.key} className="settings-row" data-changed={changed.has(row.key) || undefined} data-long={text.length > 32 || text.includes('\n') || undefined}>
            <dt>{row.label}</dt>
            <dd>{row.lines ? <ul className="matrix-lines">{row.lines.map((line, index) => <li key={index}>{line}</li>)}</ul> : text}{changed.has(row.key) && <span className="sr-only">{' '}{t('settings.changed')}</span>}</dd>
          </div>
        })}
      </dl>
    </Collapsible.Panel>
  </Collapsible.Root>
}
