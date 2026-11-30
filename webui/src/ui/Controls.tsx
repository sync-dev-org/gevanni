import { Select as BaseSelect } from '@base-ui/react/select'
import { Input } from '@base-ui/react/input'
import { useId, type ComponentProps } from 'react'

type SelectProps = {
  id?: string
  label: string
  value: string | null
  options: { value: string; label: string }[]
  onValueChange: (value: string | null) => void
  disabled?: boolean
  invalid?: boolean
  descriptionId?: string
}

export function Select({ id, label, options, value, onValueChange, disabled, invalid, descriptionId }: SelectProps) {
  const generated = useId()
  const controlId = id ?? generated
  return <div className="ui-select-field">
    <label className="ui-label" htmlFor={controlId}>{label}</label>
    <BaseSelect.Root items={options} value={value} onValueChange={onValueChange} disabled={disabled}>
      <BaseSelect.Trigger id={controlId} className="ui-select" aria-invalid={invalid || undefined} aria-describedby={descriptionId}>
        <BaseSelect.Value placeholder="選んでください" /><BaseSelect.Icon aria-hidden>⌄</BaseSelect.Icon>
      </BaseSelect.Trigger>
      <BaseSelect.Portal><BaseSelect.Positioner sideOffset={4} alignItemWithTrigger={false} className="ui-positioner"><BaseSelect.Popup className="ui-select-popup"><BaseSelect.List>
        {options.map(option => <BaseSelect.Item value={option.value} key={option.value} className="ui-select-item"><BaseSelect.ItemText>{option.label}</BaseSelect.ItemText><BaseSelect.ItemIndicator aria-hidden>✓</BaseSelect.ItemIndicator></BaseSelect.Item>)}
      </BaseSelect.List></BaseSelect.Popup></BaseSelect.Positioner></BaseSelect.Portal>
    </BaseSelect.Root>
  </div>
}

export function TextField({ label, error, ...props }: ComponentProps<typeof Input> & { label: string; error?: string }) {
  const generated = useId()
  const id = props.id ?? generated
  return <div className="ui-field"><label className="ui-label" htmlFor={id}>{label}</label><Input {...props} id={id} className="ui-input" aria-invalid={Boolean(error) || undefined} aria-describedby={error ? `${id}-error` : undefined} />{error && <p id={`${id}-error`} className="ui-error">{error}</p>}</div>
}
