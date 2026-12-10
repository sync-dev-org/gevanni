import { useTranslation } from 'react-i18next'
import { Input } from '@base-ui/react/input'
import { getInputProps, type RJSFSchema, type WidgetProps } from '@rjsf/utils'
import { Button } from './ui/Button'

// The largest seed the service draws itself when a job leaves the seed out (SP-GEVANNI-43), from 0 up.
const SERVICE_SEED_MAX = 2 ** 31 - 1

// Whether the model's author declared the field as the model's seed, which the REST API marks with `ui.seed`
// (SP-GEVANNI-167). Its name plays no part.
export function isSeed(schema: RJSFSchema) {
  return (schema as { ui?: { seed?: unknown } }).ui?.seed === true
}

// The whole numbers New seed draws from: the field's range, kept to the service's own seeds where the range reaches
// them, so that a provider's -1 for random is never drawn and an unbounded field takes the seeds the service would.
// A range wholly outside them keeps to the whole numbers JavaScript holds exactly.
export function seedRange(schema: RJSFSchema): [number, number] | null {
  const lower = Math.max(
    typeof schema.minimum === 'number' ? Math.ceil(schema.minimum) : -Infinity,
    typeof schema.exclusiveMinimum === 'number' ? Math.floor(schema.exclusiveMinimum) + 1 : -Infinity)
  const upper = Math.min(
    typeof schema.maximum === 'number' ? Math.floor(schema.maximum) : Infinity,
    typeof schema.exclusiveMaximum === 'number' ? Math.ceil(schema.exclusiveMaximum) - 1 : Infinity)
  const [low, high] = [Math.max(lower, 0), Math.min(upper, SERVICE_SEED_MAX)]
  if (low <= high) return [low, high]
  const [safeLow, safeHigh] = [Math.max(lower, Number.MIN_SAFE_INTEGER), Math.min(upper, Number.MAX_SAFE_INTEGER)]
  return safeLow <= safeHigh ? [safeLow, safeHigh] : null
}

const draw = ([low, high]: [number, number]) => low + Math.floor(Math.random() * (high - low + 1))

// The number field of the model's seed, which says Random while it is empty, as an empty seed has the service or the
// provider pick a new one for each generation (SP-GEVANNI-43). New seed at its right puts a seed of the field's range in
// it, to keep or to change again; clearing the field returns it to Random. What the field holds is the value sent.
export function SeedWidget({ id, label, value, onChange, onBlur, onFocus, schema, disabled, readonly, rawErrors }: WidgetProps) {
  const { t } = useTranslation('schemaForm')
  const range = seedRange(schema)
  const empty = Array.isArray(schema.type) && schema.type.includes('null') ? null : undefined
  return <div className="seed-field">
    <Input {...getInputProps(schema, 'number')} id={id} className="ui-input seed-number" value={value ?? ''} placeholder={t('random')} disabled={disabled} readOnly={readonly} aria-label={label} aria-invalid={Boolean(rawErrors?.length) || undefined} aria-describedby={`${id}-help ${id}-error`}
      onChange={event => onChange(event.target.value === '' ? empty : Number(event.target.value))}
      onBlur={event => onBlur(id, event.target.value)} onFocus={event => onFocus(id, event.target.value)} />
    <Button disabled={disabled || readonly || !range} aria-label={t('newSeedFor', { label })} onClick={() => { if (range) onChange(draw(range)) }}>{t('newSeed')}</Button>
  </div>
}
