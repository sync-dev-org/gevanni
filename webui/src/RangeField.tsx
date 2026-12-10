import { useRef, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Field } from '@base-ui/react/field'
import { Input } from '@base-ui/react/input'
import { Slider } from '@base-ui/react/slider'
import { Switch } from '@base-ui/react/switch'
import { getInputProps, getSchemaType, type RJSFSchema, type WidgetProps } from '@rjsf/utils'
import { isSeed } from './SeedField'

// A numeric parameter the form sets with a slider beside its number field (issue #56, the slider-shape ruling): one with
// both bounds and at most 1000 steps between them, which for an integer also has more than 8 values. The schema alone
// decides it, never the field's name. Other numeric parameters keep the number field alone.
export type Range = {
  // The schema's bounds, and whether each is exclusive.
  lower: number
  upper: number
  openLower: boolean
  openUpper: boolean
  // The slider's ends: the bounds, or the step-grid value just inside an exclusive bound.
  min: number
  max: number
  step: number
  defaultValue: number | null
  // Each value of an integer parameter of at most 20 values, marked under the track so that a step can be counted.
  marks: number[] | null
  nullable: boolean
}

const MAX_STEPS = 1000
const MAX_CHOICES = 8
const MAX_MARKED = 20
// A drag that comes this close to the default, as a share of the slider's width, stops on the default.
const DETENT = 0.02

function decimals(value: number) {
  const [digits, exponent] = String(value).split('e-')
  return (digits.split('.')[1]?.length ?? 0) + Number(exponent ?? 0)
}
// The step grid is the multiples of the step, as JSON Schema's multipleOf is, not steps counted from the lower bound.
const onGrid = (value: number, step: number) => Number((Math.round(value / step) * step).toFixed(decimals(step)))

export function rangeOf(schema: RJSFSchema): Range | null {
  const type = getSchemaType(schema)
  // A seed's values have no order a slider could show: the model's seed keeps its number field (SeedWidget).
  if ((type !== 'number' && type !== 'integer') || schema.enum || schema.const !== undefined || isSeed(schema)) return null
  const lower = schema.minimum ?? schema.exclusiveMinimum
  const upper = schema.maximum ?? schema.exclusiveMaximum
  if (typeof lower !== 'number' || typeof upper !== 'number' || upper <= lower) return null
  const integer = type === 'integer'
  const step = schema.multipleOf ?? (integer ? 1 : 10 ** Math.floor(Math.log10((upper - lower) / 100)))
  if ((upper - lower) / step > MAX_STEPS) return null
  const openLower = typeof schema.minimum !== 'number'
  const openUpper = typeof schema.maximum !== 'number'
  const min = openLower ? onGrid(Math.floor(lower / step) * step + step, step) : lower
  const max = openUpper ? onGrid(Math.ceil(upper / step) * step - step, step) : upper
  if (max <= min) return null
  const count = Math.round((max - min) / step) + 1
  if (integer && count <= MAX_CHOICES) return null
  const defaultValue = typeof schema.default === 'number' ? schema.default : null
  const marks = integer && count <= MAX_MARKED ? Array.from({ length: count }, (_, index) => min + index * step) : null
  const nullable = Array.isArray(schema.type) && schema.type.includes('null')
  return { lower, upper, openLower, openUpper, min, max, step, defaultValue, marks, nullable }
}

const within = (range: Range, value: number) => Math.min(range.max, Math.max(range.min, value))

// The value a slider movement sets: on the step grid, within the ends, and the default when a drag comes close to it.
export function slideTo(range: Range, raw: number, reason: string): number {
  const value = within(range, onGrid(raw, range.step))
  const { defaultValue } = range
  if (reason === 'drag' && defaultValue !== null && defaultValue >= range.min && defaultValue <= range.max && Math.abs(value - defaultValue) <= (range.max - range.min) * DETENT) return defaultValue
  return value
}

// The field's heading row (its name, the (i) of its description, Reset, the switch of a parameter that may be unset,
// and the parameter's Vary switch), then the slider with the number field at its right and the bounds under the track. The number field keeps
// what was typed, a value outside the range included, for the REST API's validation to judge. Clearing it, or turning
// the switch off, unsets a parameter that may be null; turning the switch on, or pressing the track, sets a value again.
export function RangeWidget({ id, label, value, onChange, onBlur, onFocus, schema, disabled, readonly, rawErrors, range, info, vary }: WidgetProps & { range: Range; info?: ReactNode; vary?: ReactNode }) {
  const { t } = useTranslation('schemaForm')
  const current = typeof value === 'number' ? value : null
  const last = useRef<number | null>(current)
  if (current !== null) last.current = current
  const off = Boolean(disabled || readonly)
  const unset = range.nullable && current === null
  const changed = current !== null && range.defaultValue !== null && current !== range.defaultValue
  const resting = last.current ?? range.defaultValue ?? onGrid((range.min + range.max) / 2, range.step)
  const position = (input: number) => `${((within(range, input) - range.min) / (range.max - range.min)) * 100}%`
  const bound = (input: number, open: boolean, key: 'aboveBound' | 'belowBound') => open ? t(key, { value: String(input) }) : String(input)
  const marked = range.defaultValue !== null && range.defaultValue >= range.min && range.defaultValue <= range.max
  const labelId = `${id}-label`
  return <div className="range-field" data-unset={unset || undefined} data-invalid={Boolean(rawErrors?.length) || undefined}>
    <div className="range-head">
      <label id={labelId} className="ui-label" htmlFor={id}>{label}</label>{info}
      {(changed || range.nullable || vary) && <div className="range-head-actions">
        {changed && <button type="button" className="range-reset" disabled={off} aria-describedby={labelId} onClick={() => onChange(range.defaultValue)}>{t('resetTo', { value: String(range.defaultValue) })}</button>}
        {range.nullable && <Field.Root className="range-switch"><Switch.Root className="ui-switch" checked={!unset} disabled={off} aria-label={t('setValue', { label })} onCheckedChange={on => onChange(on ? resting : null)}><Switch.Thumb className="ui-switch-thumb" /></Switch.Root></Field.Root>}
        {vary}
      </div>}
    </div>
    <div className="range-body">
      {/* The slider and the switch are Fields of their own: in the field's Field they would take the number field's id. */}
      <Field.Root className="range-slider"><Slider.Root className="ui-slider" value={within(range, current ?? resting)} min={range.min} max={range.max} step={range.step} disabled={off} onValueChange={(next, details) => onChange(slideTo(range, next, details.reason))}>
        <Slider.Control className="ui-slider-control">
          <Slider.Track className="ui-slider-track">
            <Slider.Indicator className="ui-slider-indicator" />
            <Slider.Thumb className="ui-slider-thumb" aria-label={label} aria-describedby={`${id}-help ${id}-error`} />
          </Slider.Track>
          <div className="range-marks" aria-hidden="true">
            {range.marks?.map(mark => <span key={mark} className="range-tick" style={{ left: position(mark) }} />)}
            {marked && <span className="range-default" style={{ left: position(range.defaultValue!) }} />}
          </div>
        </Slider.Control>
      </Slider.Root></Field.Root>
      <Input {...getInputProps(schema, 'number')} id={id} className="ui-input range-number" value={current ?? ''} placeholder={unset ? t('unset') : undefined} disabled={disabled} readOnly={readonly} aria-invalid={Boolean(rawErrors?.length) || undefined} aria-describedby={`${id}-help ${id}-error`}
        onChange={event => onChange(event.target.value === '' ? (range.nullable ? null : undefined) : Number(event.target.value))}
        onBlur={event => onBlur(id, event.target.value)} onFocus={event => onFocus(id, event.target.value)} />
      <div className="range-scale" aria-hidden="true">
        <span>{bound(range.lower, range.openLower, 'aboveBound')}</span>
        <span>{bound(range.upper, range.openUpper, 'belowBound')}</span>
      </div>
    </div>
  </div>
}
