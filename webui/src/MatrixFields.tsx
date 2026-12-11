import { useId, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { findSchemaDefinition, getSchemaType, type RJSFSchema } from '@rjsf/utils'
import { Button, IconButton } from './ui/Button'
import { Menu, Select } from './ui/Controls'
import { Icon } from './ui/Icon'
import { formatValue } from './TrialSettings'
import { fieldsOf, group, indexOfField, isGroup, replaceAxis, ungroup, unvary, vary, waits, type Axis, type ChoicesOf } from './matrix'

// What the form's fields need to write the job's matrix (SP-GEVANNI-166): its axes, the job's parameters, which a value
// of null keeps, the order the form shows the fields in, and the fields' names, schemas and choices.
export type MatrixState = {
  axes: Axis[]
  onChange: (axes: Axis[]) => void
  parameters: Record<string, unknown>
  order: string[]
  titleOf: (field: string) => string
  schemaOf: (field: string) => RJSFSchema
  choicesOf: ChoicesOf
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
// a value waits for the person to enter one. Given the field's choices, the job's value is one of them or the new value
// waits for the person to choose one.
function firstValue(state: MatrixState, field: string, choices: unknown[] | null = null): unknown {
  const value = state.parameters[field]
  if (choices) return choices.includes(value) ? value : undefined
  if (value !== null && value !== undefined) return copy(value)
  const types = [getSchemaType(state.schemaOf(field))].flat()
  return types.includes('string') && !state.schemaOf(field).anyOf ? '' : undefined
}

export function VaryButton({ title, pressed, disabled, onPressedChange }: { title: string; pressed: boolean; disabled?: boolean; onPressedChange: (pressed: boolean) => void }) {
  const { t } = useTranslation('schemaForm')
  return <button type="button" className="vary-toggle" aria-pressed={pressed} aria-label={t('matrix.varyField', { title })} disabled={disabled} onClick={() => onPressedChange(!pressed)}>{t('matrix.vary')}</button>
}

// Turns Vary on or off for a field: on, the field varies from the value it had; off, it keeps the job's value again.
export function toggleVary(state: MatrixState, field: string, on: boolean) {
  if (!on) return state.onChange(unvary(state.axes, field))
  state.onChange(vary(state.axes, field, firstValue(state, field, state.choicesOf(field))))
}

// The job's value of a field, which a value of null keeps (SP-GEVANNI-44), with that value beside it.
function JobValue({ value }: { value: unknown }) {
  const { t } = useTranslation('schemaForm')
  return <span className="matrix-job-value"><span className="matrix-job-label">{t('matrix.jobValue')}</span><span className="matrix-job-base">{formatValue(value, t('unset'))}</span></span>
}

const Missing = ({ choice }: { choice?: boolean }) => {
  const { t } = useTranslation('schemaForm')
  return <p className="ui-error matrix-missing">{t(choice ? 'matrix.missingChoice' : 'matrix.missing')}</p>
}

// The editor of one value of a field with choices: a select of the choices, as the form shows such a field, named by
// the value's place in the list.
function choiceEditor(choices: unknown[], disabled?: boolean): ValueEditor {
  const options = choices.map((choice, index) => ({ value: String(index), label: String(choice) }))
  return ({ id, label, value, onChange }) => {
    const chosen = choices.indexOf(value)
    return <Select id={id} label={label} hideLabel options={options} value={chosen === -1 ? null : String(chosen)} onValueChange={next => onChange(next === null ? undefined : choices[Number(next)])} disabled={disabled} />
  }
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

type FieldProps = { state: MatrixState; field: string; editor: ValueEditor; disabled?: boolean }

// A varied field takes a list of values, each in the field's own control, and the job's value (SP-GEVANNI-166). A field
// with choices takes each value in a select of its choices, so that a choice can come more than once and in any order.
function ValueList({ state, field, editor, disabled }: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const id = useId()
  const index = indexOfField(state.axes, field)
  const axis = state.axes[index] as { field: string; values: unknown[] }
  const title = state.titleOf(field)
  const choices = state.choicesOf(field)
  const edit = choices ? choiceEditor(choices, disabled) : editor
  const set = (values: unknown[]) => state.onChange(replaceAxis(state.axes, index, { field, values }))
  const last = [...axis.values].reverse().find(value => value !== null && !waits(value, choices))
  return <fieldset className="matrix-values">
    <legend className="sr-only">{t('matrix.values', { title })}</legend>
    <ol className="matrix-list">
      {axis.values.map((value, number) => <li key={number} className="matrix-item" data-missing={waits(value, choices) || undefined}>
        <span className="matrix-index" aria-hidden="true">{number + 1}</span>
        <div className="matrix-item-value">
          {value === null ? <JobValue value={state.parameters[field]} /> : edit({ id: `${id}-${number}`, label: t('matrix.valueName', { title, number: number + 1 }), field, value, onChange: next => set(axis.values.map((item, at) => at === number ? next : item)) })}
          {waits(value, choices) && <Missing choice={Boolean(choices)} />}
        </div>
        <IconButton size="small" variant="ghost" className="matrix-remove" label={t('matrix.removeValue', { title, number: number + 1 })} disabled={disabled} onClick={() => set(axis.values.filter((_, at) => at !== number))}><Icon name="close" /></IconButton>
      </li>)}
    </ol>
    {axis.values.length === 0 && <p className="ui-error">{t('matrix.noValue')}</p>}
    <div className="matrix-actions">
      <Button size="small" className="ui-add-item" disabled={disabled} onClick={() => set([...axis.values, last === undefined ? firstValue(state, field, choices) : copy(last)])}><Icon name="plus" />{t('matrix.addValue')}</Button>
      <Button size="small" variant="ghost" disabled={disabled} onClick={() => set([...axis.values, null])}>{t('matrix.addJobValue')}</Button>
      <GroupMenu state={state} field={field} disabled={disabled} />
    </div>
  </fieldset>
}

// The fields grouped into one axis: a table with a column for each field and a row for each set of values. A cell of a
// field with choices takes its value in a select of the choices, as the field's list does. A cell can keep the field at
// the job's value.
function GroupTable({ state, field, editor, disabled }: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const id = useId()
  const index = indexOfField(state.axes, field)
  const axis = state.axes[index] as { fields: string[]; value_set: unknown[][] }
  const name = t('matrix.values', { title: axis.fields.map(state.titleOf).join(t('matrix.fieldSeparator')) })
  const choices = axis.fields.map(name => state.choicesOf(name))
  const editors = choices.map(options => options ? choiceEditor(options, disabled) : editor)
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
            const missing = waits(value, choices[column])
            return <td key={column} data-missing={missing || undefined}><div className="matrix-cell">
              <div className="matrix-cell-value">{value === null ? <JobValue value={state.parameters[name]} /> : editors[column]({ id: `${id}-${row}-${column}`, label, field: name, value, onChange: next => setCell(row, column, next) })}</div>
              <IconButton size="small" variant="ghost" className="matrix-keep" aria-pressed={value === null} label={t('matrix.useJobValue', { title: state.titleOf(name), number: row + 1 })} disabled={disabled} onClick={() => setCell(row, column, value === null ? firstValue(state, name, choices[column]) : null)}><Icon name="arrowLeft" /></IconButton>
            </div>{missing && <Missing choice={Boolean(choices[column])} />}</td>
          })}
          <td className="matrix-row-actions"><IconButton size="small" variant="ghost" className="matrix-remove" label={t('matrix.removeRow', { number: row + 1 })} disabled={disabled} onClick={() => set(axis.value_set.filter((_, at) => at !== row))}><Icon name="close" /></IconButton></td>
        </tr>)}</tbody>
      </table>
    </div>
    {axis.value_set.length === 0 && <p className="ui-error">{t('matrix.noValue')}</p>}
    <div className="matrix-actions">
      <Button size="small" className="ui-add-item" disabled={disabled} onClick={() => set([...axis.value_set, lastRow ? copy(lastRow) : axis.fields.map((name, column) => firstValue(state, name, choices[column]))])}><Icon name="plus" />{t('matrix.addRow')}</Button>
      <Button size="small" variant="ghost" disabled={disabled} onClick={() => state.onChange(ungroup(state.axes, index))}>{t('matrix.ungroup')}</Button>
      <GroupMenu state={state} field={field} disabled={disabled} />
    </div>
  </fieldset>
}

// The values of a varied field, in the field's place: a list, or the table it is grouped into. The table stands at the
// first of its fields the form shows; the others say where it is.
export function MatrixValues(props: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const { state, field } = props
  const axis = state.axes[indexOfField(state.axes, field)]
  if (!isGroup(axis)) return <ValueList {...props} />
  const first = [...axis.fields].sort((a, b) => state.order.indexOf(a) - state.order.indexOf(b))[0]
  if (first === field) return <GroupTable {...props} />
  return <p className="ui-description matrix-note">{t('matrix.inTable', { fields: axis.fields.filter(name => name !== field).map(state.titleOf).join(t('matrix.fieldSeparator')) })}</p>
}
