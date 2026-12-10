import { Select as BaseSelect } from '@base-ui/react/select'
import { Input } from '@base-ui/react/input'
import { useId, type ComponentProps, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Icon } from './Icon'

// An option whose value is null stands for no choice, as Base UI's null item. An option with `lang` is text in that
// language, such as a language's name in its own language.
type SelectOption = { value: string | null; label: string; lang?: string }
type SelectProps = {
  id?: string
  label: string
  // The label still names the control for assistive technology when a heading already shows it.
  hideLabel?: boolean
  // A label element outside the select, pointing at its id, already names it, so the select draws none.
  labelledElsewhere?: boolean
  // Drawn after the label, in one row with it, such as an (i) that opens a description.
  info?: ReactNode
  value: string | null
  options: SelectOption[]
  onValueChange: (value: string | null) => void
  disabled?: boolean
  invalid?: boolean
  descriptionId?: string
}

export function Select({ id, label, hideLabel, labelledElsewhere, info, options, value, onValueChange, disabled, invalid, descriptionId }: SelectProps) {
  const { t } = useTranslation('ui')
  const generated = useId()
  const controlId = id ?? generated
  const shown = (selected: string | null) => {
    const option = options.find(item => item.value === selected)
    return option ? <span lang={option.lang}>{option.label}</span> : t('actions.choose')
  }
  const labelElement = <label className={hideLabel ? 'sr-only' : 'ui-label'} htmlFor={controlId}>{label}</label>
  return <div className="ui-select-field">
    {!labelledElsewhere && (info && !hideLabel ? <div className="ui-select-head">{labelElement}{info}</div> : labelElement)}
    <BaseSelect.Root items={options} value={value} onValueChange={onValueChange} disabled={disabled}>
      <BaseSelect.Trigger id={controlId} className="ui-select" aria-invalid={invalid || undefined} aria-describedby={descriptionId}>
        <BaseSelect.Value>{shown}</BaseSelect.Value><BaseSelect.Icon className="ui-select-icon"><Icon name="chevronDown" /></BaseSelect.Icon>
      </BaseSelect.Trigger>
      <BaseSelect.Portal><BaseSelect.Positioner sideOffset={4} alignItemWithTrigger={false} className="ui-positioner"><BaseSelect.Popup className="ui-select-popup"><BaseSelect.List>
        {options.map(option => <BaseSelect.Item value={option.value} key={option.value ?? ''} className="ui-select-item"><BaseSelect.ItemText lang={option.lang}>{option.label}</BaseSelect.ItemText><BaseSelect.ItemIndicator className="ui-select-indicator"><Icon name="check" /></BaseSelect.ItemIndicator></BaseSelect.Item>)}
      </BaseSelect.List></BaseSelect.Popup></BaseSelect.Positioner></BaseSelect.Portal>
    </BaseSelect.Root>
  </div>
}

export function TextField({ label, error, ...props }: ComponentProps<typeof Input> & { label: string; error?: string }) {
  const generated = useId()
  const id = props.id ?? generated
  return <div className="ui-field"><label className="ui-label" htmlFor={id}>{label}</label><Input {...props} id={id} className="ui-input" aria-invalid={Boolean(error) || undefined} aria-describedby={error ? `${id}-error` : undefined} />{error && <p id={`${id}-error`} className="ui-error">{error}</p>}</div>
}
