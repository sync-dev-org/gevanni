import { useId, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Checkbox } from '@base-ui/react/checkbox'
import { Field } from '@base-ui/react/field'
import { findSchemaDefinition, getSchemaType, type RJSFSchema } from '@rjsf/utils'
import { Button, IconButton } from './ui/Button'
import { Menu } from './ui/Controls'
import { Icon } from './ui/Icon'
import { formatValue } from './TrialSettings'
import { fieldsOf, group, indexOfField, isGroup, replaceAxis, ungroup, unvary, vary, type Axis } from './matrix'

// What the form's fields need to write the job's matrix (SP-GEVANNI-166): its axes, the job's parameters, which a value
// of null keeps, the order the form shows the fields in, and the fields' names.
export type MatrixState = {
  axes: Axis[]
  onChange: (axes: Axis[]) => void
  parameters: Record<string, unknown>
  order: string[]
  titleOf: (field: string) => string
  schemaOf: (field: string) => RJSFSchema
}
// Draws the editor of one value of a field, named `label`, as the form draws the field itself.
export type ValueEditor = (props: { id: string; label: string; field: string; value: unknown; onChange: (value: unknown) => void }) => ReactNode

const copy = <T,>(value: T): T => value === undefined ? value : structuredClone(value)

// The choices of a field whose values the person picks rather than types: its enum's values, or true and false.
export function choicesOf(schema: RJSFSchema, root: RJSFSchema): unknown[] | null {
  const resolved = schema.$ref ? findSchemaDefinition(schema.$ref, root) : schema
  if (resolved.anyOf || resolved.oneOf) return null
  if (Array.isArray(resolved.enum)) return resolved.enum.filter(choice => choice !== null)
  const types = [getSchemaType(resolved)].flat().filter(type => type !== 'null')
  return types.length === 1 && types[0] === 'boolean' ? [true, false] : null
}

// A new value of a field: the job's value of it, or an empty text for a text field without one. Any other field without
// a value waits for the person to enter one.
function firstValue(state: MatrixState, field: string): unknown {
  const value = state.parameters[field]
  if (value !== null && value !== undefined) return copy(value)
  const types = [getSchemaType(state.schemaOf(field))].flat()
  return types.includes('string') && !state.schemaOf(field).anyOf ? '' : undefined
}

export function VaryButton({ title, pressed, disabled, onPressedChange }: { title: string; pressed: boolean; disabled?: boolean; onPressedChange: (pressed: boolean) => void }) {
  const { t } = useTranslation('schemaForm')
  return <button type="button" className="vary-toggle" aria-pressed={pressed} aria-label={t('matrix.varyField', { title })} disabled={disabled} onClick={() => onPressedChange(!pressed)}>{t('matrix.vary')}</button>
}

// Turns Vary on or off for a field: on, the field varies from the value it had; off, it keeps the job's value again.
export function toggleVary(state: MatrixState, field: string, root: RJSFSchema, on: boolean) {
  if (!on) return state.onChange(unvary(state.axes, field))
  const value = firstValue(state, field)
  const choices = choicesOf(state.schemaOf(field), root)
  // A field with choices starts with the choice it had, and with none when it had none.
  state.onChange(choices ? [...state.axes, { field, values: choices.includes(value) ? [value] : [] }] : vary(state.axes, field, value))
}

// The job's value of a field, which a value of null keeps (SP-GEVANNI-44), with that value beside it.
function JobValue({ value }: { value: unknown }) {
  const { t } = useTranslation('schemaForm')
  return <span className="matrix-job-value"><span className="matrix-job-label">{t('matrix.jobValue')}</span><span className="matrix-job-base">{formatValue(value, t('unset'))}</span></span>
}

const Missing = () => {
  const { t } = useTranslation('schemaForm')
  return <p className="ui-error matrix-missing">{t('matrix.missing')}</p>
}

// Joins the field's axis to another axis as one table.
function GroupMenu({ state, field, disabled }: { state: MatrixState; field: string; disabled?: boolean }) {
  const { t } = useTranslation('schemaForm')
  const own = indexOfField(state.axes, field)
  const others = state.axes.filter((_, index) => index !== own)
  if (others.length === 0) return null
  const title = state.titleOf(field)
  return <Menu label={t('matrix.groupMenu', { title })} disabled={disabled}
    trigger={<Button size="small" variant="ghost" className="matrix-group-trigger">{t('matrix.groupWith')}</Button>}
    groups={[others.map(axis => ({ label: fieldsOf(axis).map(state.titleOf).join(t('matrix.fieldSeparator')), onSelect: () => state.onChange(group(state.axes, field, fieldsOf(axis)[0])) }))]} />
}

type FieldProps = { state: MatrixState; field: string; root: RJSFSchema; editor: ValueEditor; disabled?: boolean }

// A field with choices takes several of them, and the job's value (SP-GEVANNI-166). The values keep their order, a
// choice picked later coming after the others, so that a job put back into the form sends its values as they were.
function ChoiceValues({ state, field, root, disabled }: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const id = useId()
  const index = indexOfField(state.axes, field)
  const axis = state.axes[index] as { field: string; values: unknown[] }
  const title = state.titleOf(field)
  const options = [...(choicesOf(state.schemaOf(field), root) ?? []).map(choice => ({ choice, label: String(choice) })), { choice: null, label: t('matrix.jobValue') }]
  const change = (choice: unknown, on: boolean) => state.onChange(replaceAxis(state.axes, index, { field, values: on ? [...axis.values, choice] : axis.values.filter(value => value !== choice) }))
  return <fieldset className="matrix-values">
    <legend className="sr-only">{t('matrix.values', { title })}</legend>
    <div className="matrix-choices">
      {/* Each choice is a Field of its own: in the form's Field it would take the form's label and control ids. */}
      {options.map((option, number) => <Field.Root key={number} className="matrix-choice"><label className="ui-check-field" htmlFor={`${id}-${number}`}>
        <Checkbox.Root id={`${id}-${number}`} className="ui-checkbox" checked={axis.values.includes(option.choice)} disabled={disabled} onCheckedChange={on => change(option.choice, on)}><Checkbox.Indicator><Icon name="check" width="14" height="14" strokeWidth="2.4" /></Checkbox.Indicator></Checkbox.Root>
        <span className={option.choice === null ? 'matrix-job-label' : undefined}>{option.label}</span>
      </label></Field.Root>)}
    </div>
    {axis.values.length === 0 && <p className="ui-error">{t('matrix.noChoice')}</p>}
    <div className="matrix-actions"><GroupMenu state={state} field={field} disabled={disabled} /></div>
  </fieldset>
}

// Any other field takes a list of values, each in the field's own control, and the job's value.
function ValueList({ state, field, editor, disabled }: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const id = useId()
  const index = indexOfField(state.axes, field)
  const axis = state.axes[index] as { field: string; values: unknown[] }
  const title = state.titleOf(field)
  const set = (values: unknown[]) => state.onChange(replaceAxis(state.axes, index, { field, values }))
  const last = [...axis.values].reverse().find(value => value !== null && value !== undefined)
  return <fieldset className="matrix-values">
    <legend className="sr-only">{t('matrix.values', { title })}</legend>
    <ol className="matrix-list">
      {axis.values.map((value, number) => <li key={number} className="matrix-item" data-missing={value === undefined || undefined}>
        <span className="matrix-index" aria-hidden="true">{number + 1}</span>
        <div className="matrix-item-value">
          {value === null ? <JobValue value={state.parameters[field]} /> : editor({ id: `${id}-${number}`, label: t('matrix.valueName', { title, number: number + 1 }), field, value, onChange: next => set(axis.values.map((item, at) => at === number ? next : item)) })}
          {value === undefined && <Missing />}
        </div>
        <IconButton size="small" variant="ghost" className="matrix-remove" label={t('matrix.removeValue', { title, number: number + 1 })} disabled={disabled} onClick={() => set(axis.values.filter((_, at) => at !== number))}><Icon name="close" /></IconButton>
      </li>)}
    </ol>
    {axis.values.length === 0 && <p className="ui-error">{t('matrix.noValue')}</p>}
    <div className="matrix-actions">
      <Button size="small" className="ui-add-item" disabled={disabled} onClick={() => set([...axis.values, last === undefined ? firstValue(state, field) : copy(last)])}><Icon name="plus" />{t('matrix.addValue')}</Button>
      <Button size="small" variant="ghost" disabled={disabled} onClick={() => set([...axis.values, null])}>{t('matrix.addJobValue')}</Button>
      <GroupMenu state={state} field={field} disabled={disabled} />
    </div>
  </fieldset>
}

// The fields grouped into one axis: a table with a column for each field and a row for each set of values. A cell can
// keep the field at the job's value.
function GroupTable({ state, field, editor, disabled }: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const id = useId()
  const index = indexOfField(state.axes, field)
  const axis = state.axes[index] as { fields: string[]; value_set: unknown[][] }
  const name = t('matrix.values', { title: axis.fields.map(state.titleOf).join(t('matrix.fieldSeparator')) })
  const set = (sets: unknown[][]) => state.onChange(replaceAxis(state.axes, index, { fields: axis.fields, value_set: sets }))
  const setCell = (row: number, column: number, value: unknown) => set(axis.value_set.map((values, at) => at === row ? values.map((item, place) => place === column ? value : item) : values))
  const lastRow = axis.value_set.at(-1)
  return <fieldset className="matrix-values matrix-group">
    <legend id={`${id}-name`} className="sr-only">{name}</legend>
    <div className="matrix-table-scroll">
      <table className="matrix-table" aria-labelledby={`${id}-name`}>
        <thead><tr><th scope="col" className="matrix-row-number">{t('matrix.row')}</th>{axis.fields.map(name => <th scope="col" key={name}>{state.titleOf(name)}</th>)}<td /></tr></thead>
        <tbody>{axis.value_set.map((values, row) => <tr key={row}>
          <th scope="row" className="matrix-row-number">{row + 1}</th>
          {values.map((value, column) => {
            const name = axis.fields[column]
            const label = t('matrix.cellName', { title: state.titleOf(name), number: row + 1 })
            return <td key={column} data-missing={value === undefined || undefined}><div className="matrix-cell">
              <div className="matrix-cell-value">{value === null ? <JobValue value={state.parameters[name]} /> : editor({ id: `${id}-${row}-${column}`, label, field: name, value, onChange: next => setCell(row, column, next) })}</div>
              <IconButton size="small" variant="ghost" className="matrix-keep" aria-pressed={value === null} label={t('matrix.useJobValue', { title: state.titleOf(name), number: row + 1 })} disabled={disabled} onClick={() => setCell(row, column, value === null ? firstValue(state, name) : null)}><Icon name="arrowLeft" /></IconButton>
            </div>{value === undefined && <Missing />}</td>
          })}
          <td className="matrix-row-actions"><IconButton size="small" variant="ghost" className="matrix-remove" label={t('matrix.removeRow', { number: row + 1 })} disabled={disabled} onClick={() => set(axis.value_set.filter((_, at) => at !== row))}><Icon name="close" /></IconButton></td>
        </tr>)}</tbody>
      </table>
    </div>
    {axis.value_set.length === 0 && <p className="ui-error">{t('matrix.noValue')}</p>}
    <div className="matrix-actions">
      <Button size="small" className="ui-add-item" disabled={disabled} onClick={() => set([...axis.value_set, lastRow ? copy(lastRow) : axis.fields.map(name => firstValue(state, name))])}><Icon name="plus" />{t('matrix.addRow')}</Button>
      <Button size="small" variant="ghost" disabled={disabled} onClick={() => state.onChange(ungroup(state.axes, index))}>{t('matrix.ungroup')}</Button>
      <GroupMenu state={state} field={field} disabled={disabled} />
    </div>
  </fieldset>
}

// The values of a varied field, in the field's place: a multiple choice, a list, or the table it is grouped into. The
// table stands at the first of its fields the form shows; the others say where it is.
export function MatrixValues(props: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const { state, field, root } = props
  const axis = state.axes[indexOfField(state.axes, field)]
  if (!isGroup(axis)) return choicesOf(state.schemaOf(field), root) ? <ChoiceValues {...props} /> : <ValueList {...props} />
  const first = [...axis.fields].sort((a, b) => state.order.indexOf(a) - state.order.indexOf(b))[0]
  if (first === field) return <GroupTable {...props} />
  return <p className="ui-description matrix-note">{t('matrix.inTable', { fields: axis.fields.filter(name => name !== field).map(state.titleOf).join(t('matrix.fieldSeparator')) })}</p>
}
