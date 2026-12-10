import { Select as BaseSelect } from '@base-ui/react/select'
import { Input } from '@base-ui/react/input'
import { Menu as BaseMenu } from '@base-ui/react/menu'
import { useId, type ComponentProps, type ReactElement, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Icon, type IconName } from './Icon'

// An option whose value is null stands for no choice, as Base UI's null item. An option with `lang` is text in that
// language, such as a language's name in its own language. An `unset` option, such as a form's Not set, names the
// absence of a value though it has a value of its own.
type SelectOption = { value: string | null; label: string; lang?: string; unset?: boolean }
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
  // The select holds no value while it shows Choose…, the null option or an unset option; `data-unset` draws that in a
  // quieter color.
  const chosen = options.find(item => item.value === value)
  const unset = !chosen || chosen.value === null || chosen.unset
  const labelElement = <label className={hideLabel ? 'sr-only' : 'ui-label'} htmlFor={controlId}>{label}</label>
  return <div className="ui-select-field">
    {!labelledElsewhere && (info && !hideLabel ? <div className="ui-select-head">{labelElement}{info}</div> : labelElement)}
    <BaseSelect.Root items={options} value={value} onValueChange={onValueChange} disabled={disabled}>
      <BaseSelect.Trigger id={controlId} className="ui-select" data-unset={unset || undefined} aria-invalid={invalid || undefined} aria-describedby={descriptionId}>
        <BaseSelect.Value>{shown}</BaseSelect.Value><BaseSelect.Icon className="ui-select-icon"><Icon name="chevronDown" /></BaseSelect.Icon>
      </BaseSelect.Trigger>
      <BaseSelect.Portal><BaseSelect.Positioner sideOffset={4} alignItemWithTrigger={false} className="ui-positioner"><BaseSelect.Popup className="ui-select-popup"><BaseSelect.List>
        {options.map(option => <BaseSelect.Item value={option.value} key={option.value ?? ''} className="ui-select-item"><BaseSelect.ItemText lang={option.lang}>{option.label}</BaseSelect.ItemText><BaseSelect.ItemIndicator className="ui-select-indicator"><Icon name="check" /></BaseSelect.ItemIndicator></BaseSelect.Item>)}
      </BaseSelect.List></BaseSelect.Popup></BaseSelect.Positioner></BaseSelect.Portal>
    </BaseSelect.Root>
  </div>
}

// `description` is a line under the input that says something about the field, such as why it cannot be changed.
export function TextField({ label, error, description, ...props }: ComponentProps<typeof Input> & { label: string; error?: string; description?: string }) {
  const generated = useId()
  const id = props.id ?? generated
  const describedBy = [description && `${id}-description`, error && `${id}-error`].filter(Boolean).join(' ') || undefined
  return <div className="ui-field"><label className="ui-label" htmlFor={id}>{label}</label><Input {...props} id={id} className="ui-input" aria-invalid={Boolean(error) || undefined} aria-describedby={describedBy} />{description && <p id={`${id}-description`} className="ui-description">{description}</p>}{error && <p id={`${id}-error`} className="ui-error">{error}</p>}</div>
}

// filmstrip's shared Menu (Base UI's Menu, as SP-GEVANNI-94 has it): the items in groups, a line between the groups, and
// an item that leads somewhere rendered as its link. `label` names the menu for assistive technology; `trigger` is the
// button that opens it, which names the menu it opens. The menu opens under the button with their right edges in
// line, and above it when there is no room below. A disabled menu does not open.
export type MenuItem = { label: string; onSelect?: () => void; danger?: boolean; disabled?: boolean; icon?: IconName; href?: string; render?: ReactElement }
export function Menu({ label, groups, trigger, disabled }: { label: string; groups: MenuItem[][]; trigger: ReactElement; disabled?: boolean }) {
  return <BaseMenu.Root disabled={disabled}>
    <BaseMenu.Trigger render={trigger} />
    <BaseMenu.Portal><BaseMenu.Positioner side="bottom" align="end" sideOffset={4} className="ui-positioner"><BaseMenu.Popup aria-label={label} className="ui-menu">
      {groups.filter(group => group.length > 0).map((group, index) => <BaseMenu.Group key={index}>
        {index > 0 && <BaseMenu.Separator className="ui-menu-separator" />}
        {group.map(item => <BaseMenu.Item key={item.label} disabled={item.disabled} nativeButton={!item.href && !item.render}
          render={item.render ?? (item.href ? <a href={item.href} /> : <button type="button" />)} onClick={item.onSelect}
          className={'ui-menu-item' + (item.danger ? ' ui-menu-danger' : '')}>{item.icon && <Icon name={item.icon} />}{item.label}</BaseMenu.Item>)}
      </BaseMenu.Group>)}
    </BaseMenu.Popup></BaseMenu.Positioner></BaseMenu.Portal>
  </BaseMenu.Root>
}
