import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Input } from '@base-ui/react/input'
import { Checkbox } from '@base-ui/react/checkbox'
import { Collapsible } from '@base-ui/react/collapsible'
import { Field } from '@base-ui/react/field'
import { getInputProps, getSchemaType, findSchemaDefinition, canExpand, replaceStringParameters, ADDITIONAL_PROPERTY_FLAG, TranslatableString, type FieldPathList, type RJSFSchema, type WidgetProps, type FieldProps, type FieldTemplateProps, type ObjectFieldTemplateProps, type ObjectFieldTemplatePropertyType, type ArrayFieldTemplateProps, type ArrayFieldItemTemplateProps, type ErrorSchema, type WrapIfAdditionalTemplateProps, type MultiSchemaFieldTemplateProps, type Experimental_DefaultFormStateBehavior } from '@rjsf/utils'
import Form, { getDefaultRegistry } from '@rjsf/core'
import validator from '@rjsf/validator-ajv8'
import { request, errorMessage } from './api'
import { Button } from './ui/Button'
import { Select } from './ui/Controls'
import { Icon } from './ui/Icon'
import { InfoPopover } from './ui/InfoPopover'
import { rangeOf, RangeWidget } from './RangeField'
import { isSeed, SeedWidget } from './SeedField'
import { choicesOf, MatrixValues, toggleVary, VaryButton, type MatrixState, type ValueEditor } from './MatrixFields'
import { fieldTitle } from './TrialSettings'
import { indexOfField, type Axis, type ChoicesOf } from './matrix'
import type { InputDescriptor } from './types'
import type { UiSchema } from '@rjsf/utils'
import type { TFunction } from 'i18next'

export type Parameters = Record<string, unknown>
export type SchemaFormProps = {
  schema: RJSFSchema
  value: Parameters
  onChange: (value: Parameters) => void
  errors?: ErrorSchema
  disabled?: boolean
  uploadingId?: string | null
  onUploadStateChange?: (fieldId: string | null) => void
  // The job's matrix, which the parameters' Vary switches write (SP-GEVANNI-166). Without it the fields have no switch.
  matrix?: { axes: Axis[]; onChange: (axes: Axis[]) => void }
}
// The form's context for its fields. A value form edits one value of a varied field (`compact`, ValueForm), whose root
// control has the id `rootId`.
type FormContext = Pick<SchemaFormProps, 'uploadingId' | 'onUploadStateChange'> & { matrix?: MatrixState; compact?: boolean; rootId?: string }
const contextOf = (registry: { formContext?: unknown }) => (registry.formContext ?? {}) as FormContext

// RJSF renders [type, 'null'] directly, while anyOf adds a format selector.
// Visit schema keywords only: defaults and enum values may themselves contain objects.
function nullableFields(schema: RJSFSchema, root = schema): RJSFSchema {
  const result = { ...schema }
  const convert = (child: RJSFSchema | boolean) => typeof child === 'boolean' ? child : nullableFields(child, root)
  for (const key of ['properties', 'patternProperties', '$defs', 'definitions', 'dependentSchemas', 'dependencies']) {
    if (schema[key]) result[key] = Object.fromEntries(Object.entries(schema[key]).map(([name, child]) => [name, Array.isArray(child) ? child : convert(child as RJSFSchema | boolean)]))
  }
  for (const key of ['items', 'additionalItems', 'additionalProperties', 'contains', 'propertyNames', 'not', 'if', 'then', 'else', 'unevaluatedProperties', 'unevaluatedItems', 'allOf', 'oneOf', 'anyOf', 'prefixItems']) {
    if (schema[key] !== undefined) result[key] = Array.isArray(schema[key]) ? schema[key].map(convert) : convert(schema[key])
  }
  const options = result.anyOf
  if (options?.length !== 2 || !options.some(option => typeof option === 'object' && option.type === 'null')) return result
  const option = options.find(option => typeof option === 'object' && option.type !== 'null')
  if (!option || typeof option !== 'object') return result
  const definition = option.$ref ? findSchemaDefinition(option.$ref, root) : option
  const type = option.type ?? definition.type
  // Objects need the union selector: treating a null as an object makes rjsf fill its children.
  if (typeof type !== 'string' || type === 'null' || type === 'object' || definition.anyOf || definition.oneOf) return result
  const { anyOf: _anyOf, ...outer } = result
  const { const: constant, ...valueSchema } = option
  const normalized: RJSFSchema = { ...valueSchema, ...outer, type: [type, 'null'] }
  const choices = option.enum ?? definition.enum ?? (constant !== undefined ? [constant] : undefined)
  if (choices) normalized.enum = [null, ...choices.filter(value => value !== null)]
  return normalized
}

// The choices of each parameter of the form's schema as the form shows the field (choicesOf), or null for a field the
// person types in.
const fieldChoices = (formSchema: RJSFSchema): ChoicesOf => field => {
  const property = formSchema.properties?.[field]
  return property && typeof property === 'object' ? choicesOf(property, formSchema) : null
}
// The choices of each of a model's parameters, from the model's schema as the REST API gives it: a varied field with
// choices waits for any other value (SP-GEVANNI-166).
export const parameterChoices = (schema: RJSFSchema) => fieldChoices(nullableFields(schema))

function allowsNull(schema: RJSFSchema) {
  return Array.isArray(schema.type) && schema.type.includes('null')
}

// The names the form gives the parts of a field of several types: `unset` for its null choice, and `typeName` for a type
// without a title of its own, from the title the field goes by (if any) and the type's place among the field's types.
type TypeNames = { unset: string; typeName: (title: string | undefined, index: number) => string }

// A type's own title, or its definition's.
const ownTitle = (option: RJSFSchema, root: RJSFSchema) => option.title ?? (option.$ref ? findSchemaDefinition(option.$ref, root).title : undefined)

// The uiSchema the form's schema implies: a field that takes a stored input (SP-GEVANNI-106) gets the descriptor field,
// and a union names its null choice `unset` and tells its selector which choice that is (`unsetChoice`). A union of one
// object and null is a choice of that object or none, which the selector names after the field alone. A type without a
// title of its own goes by the name the field's select gives it, `Image Size option 1`, so that its controls are named
// after it rather than after the field's key. `title` is the name the field goes by, when its parent gives it one.
function inputFields(schema: RJSFSchema, names: TypeNames, root = schema, title?: string): UiSchema {
  const resolved = schema.$ref ? findSchemaDefinition(schema.$ref, root) : schema
  if (resolved.anyOf?.some(option => typeof option === 'object' && option.properties?.digest && option.properties?.filename && option.properties?.mime_type)) {
    return { 'ui:field': DescriptorField, 'ui:fieldReplacesAnyOrOneOf': true }
  }
  const key = resolved.anyOf ? 'anyOf' : resolved.oneOf ? 'oneOf' : null
  const choices = key ? resolved[key] as (RJSFSchema | boolean)[] : []
  const isNull = (option: RJSFSchema | boolean) => typeof option === 'object' && option.type === 'null'
  const unsetChoice = choices.findIndex(isNull)
  const optionalChoice = choices.length === 2 && unsetChoice !== -1 && choices.some(option => typeof option === 'object' && (option.$ref || option.type === 'object'))
  const fieldTitle = title ?? schema.title ?? resolved.title
  const choiceFields = (option: RJSFSchema, index: number): UiSchema => {
    const typeTitle = ownTitle(option, root) ? undefined : names.typeName(fieldTitle, index)
    return { ...inputFields(option, names, root, typeTitle), ...(typeTitle ? { 'ui:title': typeTitle } : {}) }
  }
  return {
    ...(key ? {
      [key]: choices.map((option, index) => typeof option === 'boolean' ? {} : isNull(option) ? { 'ui:title': names.unset } : choiceFields(option, index)),
      ...(unsetChoice !== -1 ? { 'ui:options': { unsetChoice, ...(optionalChoice ? { optionalChoice: true } : {}) } } : {}),
    } : {}),
    ...Object.fromEntries(Object.entries(resolved.properties ?? {}).map(([name, child]) => [name, typeof child === 'boolean' ? {} : inputFields(child, names, root)])),
    ...(resolved.items && !Array.isArray(resolved.items) && typeof resolved.items === 'object' ? { items: inputFields(resolved.items, names, root) } : {}),
  }
}

// A text field is multi-line when the model's author marks its schema with `ui.field: "textarea"`, as fal's model
// definitions write it (SP-GEVANNI-162). Its name and its declared length play no part, and a field with choices keeps
// its select.
export function multiLine(schema: RJSFSchema) {
  return !schema.enum && (schema as FieldUi).ui?.field === 'textarea'
}

// Every message an error schema holds for a field and the fields within it.
function messages(errors: unknown): string[] {
  if (!errors || typeof errors !== 'object') return []
  return Object.entries(errors).flatMap(([key, value]) => key === '__errors' && Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : messages(value))
}

// The (i) after a field's name that opens the field's description (SP-GEVANNI-163), named after the field it describes.
// The description is also kept, out of sight, under the id `<field id>-help` that the field's controls name in
// aria-describedby, so a screen reader reads it on entering a control without the popover.
function FieldInfo({ label, text }: { label: string; text: string }) {
  const { t } = useTranslation('schemaForm')
  return <InfoPopover label={t('descriptionFor', { label })}>{text}</InfoPopover>
}
const helpText = (id: string, text: string | undefined) => text ? <span id={`${id}-help`} hidden>{text}</span> : null
// The (i) of a field of several types, which its selector draws after the name the selector goes by (SelectWidget).
const UnionInfo = createContext<ReactNode>(null)
// The Vary switch of a parameter whose name row a widget or a legend draws rather than FieldTemplate: a slider's
// heading row, a checkbox's row, a union's selector, a list's or group's legend. Fields within a parameter have none.
const VaryHere = createContext<ReactNode>(null)
// Whether a field lies within one of the parameters, rather than being a parameter itself.
const WithinParameter = createContext(false)

// rjsf names a list's item after the list and the item's place, `Image Urls-1` and `image_urls-0`. A stored input in a
// list goes by the list's title and the item's number instead, `Image Urls 1`.
function itemName(label: string, path: FieldPathList, t: TFunction<'schemaForm'>) {
  const index = path.at(-1)
  if (typeof index !== 'number') return label
  const suffix = [`-${index + 1}`, `-${index}`].find(ending => label.endsWith(ending))
  return suffix ? t('itemOf', { title: label.slice(0, -suffix.length), number: index + 1 }) : label
}

// The object URL of an image file the browser holds, made while it is shown and revoked after.
function useImageUrl(file: File | null) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!file?.type.startsWith('image/')) { setUrl(null); return }
    const made = URL.createObjectURL(file)
    setUrl(made)
    return () => URL.revokeObjectURL(made)
  }, [file])
  return url
}

// A stored input (SP-GEVANNI-106) that the field holds, as the person knows it: its file's name and type. The digest that
// names its bytes in the store is cut short, whole in the title. The image the person chose for it in this form, when
// the browser still holds it, shows as a small picture; nothing is read from the service to show it.
function StoredInput({ id, label, descriptor, preview, disabled, onClear }: { id: string; label: string; descriptor: InputDescriptor; preview: string | null; disabled?: boolean; onClear: () => void }) {
  const { t } = useTranslation('schemaForm')
  return <div id={id} className="stored-input" role="group" aria-label={label} aria-describedby={`${id}-help ${id}-error`}>
    {preview && <img className="stored-input-preview" src={preview} alt="" />}
    <span className="stored-input-text">
      <span className="stored-input-name">{descriptor.filename}</span>
      <span className="stored-input-meta"><span>{descriptor.mime_type}</span><span className="stored-input-digest" title={descriptor.digest}>{t('digestShort', { digest: descriptor.digest.slice(0, 15) })}</span></span>
    </span>
    <Button size="small" variant="ghost" disabled={disabled} aria-label={t('clearFor', { label })} onClick={onClear}>{t('clear')}</Button>
  </div>
}

function DescriptorField(props: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const typeNames = useTypeNames()
  const { schema, formData, fieldPathId, onChange, registry, name } = props
  const label = itemName(schema.title ?? props.title ?? name, fieldPathId.path, t)
  const array = schema.anyOf?.find(option => typeof option === 'object' && option.type === 'array') as RJSFSchema | undefined
  const many = Array.isArray(formData)
  const nullable = schema.anyOf?.some(option => typeof option === 'object' && option.type === 'null')
  const nestedErrors = Object.entries(props.errorSchema ?? {}).flatMap(([key, value]) => key === '__errors' ? [] : messages(value))
  const single = <>
    <TextWidget id={fieldPathId.$id} name={name} label={label} value={formData} required={props.required} disabled={props.disabled} readonly={props.readonly} autofocus={props.autofocus} schema={{ type: nullable ? ['string', 'null'] : 'string' }} options={{ storedInput: true }} registry={registry} onChange={next => onChange(next, fieldPathId.path)} onBlur={props.onBlur} onFocus={props.onFocus} rawErrors={[...(props.rawErrors ?? []), ...nestedErrors]} />
    {!many && nestedErrors.map((message, index) => <p className="ui-error" role="alert" key={index}>{message}</p>)}
  </>
  if (!array) return single
  // A varied value's File and Files select is named by the value's place for assistive technology alone, as the value's
  // type select is (SelectWidget): the list or the table already shows the field's name.
  const variedValue = fieldPathId.$id === contextOf(registry).rootId
  // The File and Files select chooses between the field's two forms, as a field of several types chooses its type
  // (UnionTemplate): the select, then the chosen form's controls. The select is a field of its own, so that its own label
  // names it: within the field's Field, Base UI would name it by the field's name and give the field's input the select's
  // id.
  return <div className="schema-union">
    <Field.Root><Select id={`${fieldPathId.$id}_format`} label={t('format', { label: schema.title ?? name })} hideLabel={variedValue} value={many ? 'many' : 'single'} options={[{ value: 'single', label: t('file') }, { value: 'many', label: t('files') }]} onValueChange={next => onChange(next === 'many' ? [] : undefined, fieldPathId.path)} disabled={props.disabled || props.readonly} descriptionId={`${fieldPathId.$id}-help`} /></Field.Root>
    {many ? <DefaultArrayField {...props} schema={array} uiSchema={inputFields(array, typeNames, registry.rootSchema)} /> : <div className="stored-input-controls">{single}</div>}
  </div>
}

const DefaultArrayField = getDefaultRegistry().fields.ArrayField

function NullableArrayField(props: FieldProps) {
  const { schema, fieldPathId, onChange } = props
  const change: FieldProps['onChange'] = (value, path, errors, id) => {
    // Changes to nested fields carry their own path and must retain their values.
    const empty = allowsNull(schema) && Array.isArray(value) && value.length === 0 && path.length === fieldPathId.path.length && path.every((part, index) => part === fieldPathId.path[index])
    onChange(empty ? null : value, path, errors, id)
  }
  return <DefaultArrayField {...props} onChange={change} />
}

const defaultFormStateBehavior: Experimental_DefaultFormStateBehavior = {
  arrayMinItems: { populate: 'requiredOnly', computeSkipPopulate: (_validator, schema) => allowsNull(schema) },
}

function TextWidget(props: WidgetProps) {
  const { t } = useTranslation('schemaForm')
  const { id, label, value, onChange, onBlur, onFocus, schema, disabled, readonly, rawErrors } = props
  const [uploadError, setUploadError] = useState('')
  // The file last uploaded through this field, and the stored input the service made of it.
  const [chosen, setChosen] = useState<{ digest: string; file: File } | null>(null)
  const { uploadingId, onUploadStateChange, rootId } = contextOf(props.registry)
  const uploading = uploadingId === id
  const type = getSchemaType(schema)
  const numeric = type === 'number' || type === 'integer'
  const storedInput = Boolean(props.options.storedInput)
  // A varied text field's value is the text, an empty one included: its value of null would keep the job's value.
  const empty = id === rootId && !numeric && !storedInput ? '' : allowsNull(schema) ? null : undefined
  const inputProps = getInputProps(schema, numeric ? 'number' : 'text')
  const descriptor = value && typeof value === 'object' && 'digest' in value ? value as InputDescriptor : undefined
  async function upload(file: File) {
    onUploadStateChange?.(id)
    setUploadError('')
    try {
      const body = new FormData()
      body.append('file', file)
      const result = await request<{ input: InputDescriptor; size_bytes: number }>('/api/uploads', { method: 'POST', body })
      setChosen({ digest: result.input.digest, file })
      onChange(result.input)
    } catch (error) {
      setUploadError(errorMessage(error))
    } finally { onUploadStateChange?.(null) }
  }
  const preview = useImageUrl(descriptor && chosen?.digest === descriptor.digest ? chosen.file : null)
  return <>
    {descriptor
      ? <StoredInput id={id} label={label} descriptor={descriptor} preview={preview} disabled={disabled || readonly || uploading} onClear={() => onChange(empty)} />
      : <Input {...inputProps} render={!numeric && !storedInput && multiLine(schema) ? <textarea rows={id === rootId ? 3 : 4} /> : undefined} id={id} className="ui-input" value={value ?? ''} disabled={disabled || uploading} readOnly={readonly || schema.const !== undefined} aria-label={label} aria-invalid={Boolean(rawErrors?.length) || undefined} aria-describedby={`${id}-help ${id}-error`} onChange={event => onChange(event.target.value === '' ? empty : numeric ? Number(event.target.value) : event.target.value)} onBlur={event => onBlur(id, event.target.value)} onFocus={event => onFocus(id, event.target.value)} />}
    {storedInput && <label className="ui-upload"><Icon name="upload" />{uploading ? t('uploading') : descriptor ? t('replace') : t('upload')}<input type="file" disabled={disabled || readonly || uploading} aria-label={t(descriptor ? 'replaceFor' : 'uploadFor', { label })} aria-describedby={`${id}-help`} onChange={event => { const file = event.target.files?.[0]; if (file) void upload(file); event.target.value = '' }} /></label>}
    {uploadError && <p className="ui-error" role="alert">{uploadError}</p>}
  </>
}

// The model's seed takes its own number field with New seed; a number with a range takes a slider beside its number
// field; every other value keeps its text or number field. A varied field's values take the number field alone, to stay
// compact in a list or a table.
function ValueWidget(props: WidgetProps) {
  const vary = useContext(VaryHere)
  const compact = contextOf(props.registry).compact
  if (isSeed(props.schema) && !compact) return <SeedWidget {...props} />
  const range = compact ? null : rangeOf(props.schema)
  const { description } = props.schema
  return range ? <RangeWidget {...props} range={range} vary={vary} info={description ? <FieldInfo label={props.label} text={description} /> : null} /> : <TextWidget {...props} />
}

// The select of a field of several types, which rjsf names after the field. It is described by the field's description
// and by the validation failure shown at the field (FieldTemplate's `<field id>-help` and `<field id>-error`).
const unionSelector = /__(anyof|oneof)_select$/

function SelectWidget({ id, label, options, value, onChange, disabled, readonly, rawErrors, schema, registry }: WidgetProps) {
  const { t } = useTranslation('schemaForm')
  const unionInfo = useContext(UnionInfo)
  const vary = useContext(VaryHere)
  const choices = options.enumOptions ?? []
  const nullable = allowsNull(schema)
  const selected = choices.findIndex(option => option.value === (nullable && value === undefined ? null : value))
  const union = unionSelector.test(id)
  const field = id.replace(unionSelector, '')
  // A varied value's type select is its control's first part: the list or the table already shows the field's name, so
  // the name that says the value's place is for assistive technology alone, as with the value's other controls. The
  // select of the chosen type at the value's root goes by the type's name, as the type's text and number fields do
  // (TextWidget), also for assistive technology alone: the type select above it shows that name.
  const { rootId } = contextOf(registry)
  const valueTypeSelect = union && field === rootId
  const typeValueSelect = !union && id === rootId
  return <Select id={id} label={union && !options.optionalChoice ? t('format', { label }) : label} hideLabel={valueTypeSelect || typeValueSelect} labelledElsewhere={!union && !typeValueSelect} info={union && (unionInfo || vary) ? <>{unionInfo}{vary}</> : undefined} options={choices.map((option, index) => ({ value: String(index), label: nullable && option.value === null ? t('unset') : option.label, unset: (nullable && option.value === null) || (union && option.value === options.unsetChoice) }))} value={selected === -1 ? null : String(selected)} onValueChange={next => onChange(next === null ? undefined : choices[Number(next)].value)} disabled={disabled || readonly} invalid={Boolean(rawErrors?.length)} descriptionId={`${field}-help ${field}-error`} />
}

function CheckboxWidget(props: WidgetProps) {
  const { id, label, value, onChange, disabled, readonly, schema } = props
  const vary = useContext(VaryHere)
  // A varied field's value goes by its place in the list or the table, which shows the field's name.
  const compact = contextOf(props.registry).compact
  if (schema.enum && allowsNull(schema)) return <SelectWidget {...props} />
  // The (i) follows the words right of the checkbox, outside the label that toggles it (SP-GEVANNI-163).
  return <div className="field-check-row">
    <label className="ui-check-field" htmlFor={id}><Checkbox.Root id={id} className="ui-checkbox" checked={Boolean(value)} onCheckedChange={checked => onChange(checked)} disabled={disabled || readonly} aria-describedby={`${id}-help ${id}-error`}><Checkbox.Indicator><Icon name="check" width="14" height="14" strokeWidth="2.4" /></Checkbox.Indicator></Checkbox.Root><span className={compact ? 'sr-only' : undefined}>{label}</span></label>
    {schema.description && !compact && <FieldInfo label={label} text={schema.description} />}{vary}
  </div>
}

function FieldTemplate(props: FieldTemplateProps) {
  const { t } = useTranslation('schemaForm')
  const { id, hidden, children, rawErrors, help, schema, uiSchema, registry } = props
  const within = useContext(WithinParameter)
  const label = uiSchema?.['ui:field'] === DescriptorField ? itemName(props.label, props.fieldPathId.path, t) : props.label
  if (hidden) return <div hidden>{children}</div>
  const errors = rawErrors?.map((error, index) => <p className="ui-error" role="alert" id={index === 0 ? `${id}-error` : undefined} key={index}>{error}</p>)
  const { matrix, compact } = contextOf(registry)
  // A varied field's one value: its control alone, named by its place in the list or the table (SP-GEVANNI-166).
  if (compact && props.fieldPathId.path.length === 0) return <Field.Root name={id} className="schema-field" invalid={Boolean(rawErrors?.length)}>{children}{errors}</Field.Root>
  const name = props.fieldPathId.path[0]
  const parameter = !within && props.fieldPathId.path.length === 1 && typeof name === 'string' && matrix ? name : null
  const varied = parameter !== null && indexOfField(matrix!.axes, parameter) !== -1
  const vary = parameter !== null ? <VaryButton title={label} pressed={varied} disabled={props.disabled || props.readonly} onPressedChange={on => toggleVary(matrix!, parameter, on)} /> : null
  const type = getSchemaType(schema)
  const container = type === 'object' || type === 'array'
  const union = Boolean((schema.oneOf || schema.anyOf) && !uiSchema?.['ui:field'])
  const checkbox = type === 'boolean' && !schema.enum
  // rjsf's displayLabel is false for booleans and custom fields, which still need their names here. A field that const
  // fixes to one value is named like any other: only its control, the read-only value, differs.
  const named = !container && !union && !checkbox
  // The (i) of the field's description follows the field's name. A slider field draws its own name, in a row with its
  // Reset and switch (RangeWidget); a checkbox field names itself with the words right of the checkbox (CheckboxWidget);
  // a field of several types goes by its selector's name (SelectWidget); a list or a group of fields by its legend
  // (ArrayTemplate, ObjectTemplate). A varied value has no slider (ValueWidget), so a number field with a range within
  // it, such as the width of an object type, takes its name row here.
  const ranged = named && !compact && rangeOf(schema) !== null
  const text = container ? undefined : schema.description
  const info = text ? <FieldInfo label={label} text={text} /> : null
  // A varied parameter shows its values in its place, under its name, its (i) and its Vary switch. Its own control
  // stays out of sight, keeping the job's value that a value of null keeps.
  if (varied) return <AdditionalTemplate {...props}><div className="schema-field" data-varied="">
    <div className="field-head"><span className="ui-label">{label}</span>{schema.description ? <FieldInfo label={label} text={schema.description} /> : null}{vary}</div>
    {helpText(id, schema.description)}
    <MatrixValues state={matrix!} field={parameter} editor={valueEditor(registry, props.disabled || props.readonly)} disabled={props.disabled || props.readonly} />
  </div></AdditionalTemplate>
  const heading = named && !ranged
  return <AdditionalTemplate {...props}><Field.Root name={id} className="schema-field" invalid={Boolean(rawErrors?.length)}>
    {heading && <div className="field-head"><Field.Label className="ui-label" htmlFor={id}>{label}</Field.Label>{info}{vary}</div>}
    {helpText(id, text)}
    <WithinParameter.Provider value={props.fieldPathId.path.length > 0}><VaryHere.Provider value={heading ? null : vary}>
      <UnionInfo.Provider value={union ? info : null}>{children}</UnionInfo.Provider>
    </VaryHere.Provider></WithinParameter.Provider>
    {errors}{help}
  </Field.Root></AdditionalTemplate>
}

// A field of several types: its type select, then the chosen type's controls, set apart as the form's fields are.
function UnionTemplate({ selector, optionSchemaField }: MultiSchemaFieldTemplateProps) {
  return <div className="schema-union">{selector}{optionSchemaField}</div>
}

// The legend of a list or a group of fields: its title, then the (i) of its description. With an (i), the title alone
// names the fieldset (`<id>-title`, fieldsetProps), so that the (i)'s own name stays out of the group's name.
function Legend({ id, title, text }: { id: string; title?: string; text?: string }) {
  const vary = useContext(VaryHere)
  if (!text && !vary) return <legend>{title}</legend>
  return <legend className="field-head"><span id={`${id}-title`}>{title}</span>{text && <FieldInfo label={title ?? ''} text={text} />}{vary}</legend>
}
// A legend that holds a Vary switch also leaves the switch's name out of the group's name.
const fieldsetProps = (id: string, text: string | undefined, vary?: ReactNode) => ({ ...(text || vary ? { 'aria-labelledby': `${id}-title` } : {}), ...(text ? { 'aria-describedby': `${id}-help` } : {}) })

const propertyRow = (property: ObjectFieldTemplatePropertyType) => <div key={property.name} hidden={property.hidden}>{property.content}</div>

// The UI metadata a field's schema may carry, written as fal's model definitions write it.
type FieldUi = { ui?: { important?: unknown; field?: unknown } }

// A parameter the form shows first (SP-GEVANNI-160, 161): a required one, or one whose schema the model's author marked
// with `ui.important`. Its name plays no part.
function shownFirst(schema: RJSFSchema, name: string) {
  const field = schema.properties?.[name]
  return Boolean(schema.required?.includes(name) || (field && typeof field === 'object' && (field as FieldUi).ui?.important === true))
}

// Whether two form values are equal as JSON: objects and arrays by their items, ignoring keys left undefined.
function sameValue(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || Array.isArray(a) !== Array.isArray(b)) return false
  const entries = (value: object) => Object.entries(value).filter(([, item]) => item !== undefined)
  const left = entries(a)
  const right = new Map(entries(b))
  return left.length === right.size && left.every(([key, item]) => right.has(key) && sameValue(item, right.get(key)))
}

// A value left out takes the field's default, and a field without a default is at it while not set (null).
const changedFromDefault = (value: unknown, initial: unknown) => value !== undefined && !sameValue(value, initial ?? null)

// The model's parameters, as fal.ai's model pages lay them out: the fields shown first in schema order, then the other
// fields folded into one Additional Settings whose heading counts them and those changed from the form's defaults. With
// no other field there is nothing to fold, and a schema that marks no field shows every field. Folded fields stay
// mounted, so folding never changes the values the form sends, and a validation failure among them opens the fold.
function ParameterFields({ schema, properties, formData, errorSchema, registry }: ObjectFieldTemplateProps) {
  const { t } = useTranslation('schemaForm')
  const first = properties.filter(property => shownFirst(schema, property.name))
  const rest = properties.filter(property => !shownFirst(schema, property.name))
  const folded = first.length > 0 ? rest.filter(property => !property.hidden) : []
  const defaults = useMemo(() => registry.schemaUtils.getDefaultFormState(registry.rootSchema, undefined) as Record<string, unknown> | undefined, [registry.schemaUtils, registry.rootSchema])
  const values = (formData ?? {}) as Record<string, unknown>
  // A varied field counts as changed: it no longer holds one value (SP-GEVANNI-166).
  const axes = contextOf(registry).matrix?.axes ?? []
  const changed = folded.filter(property => indexOfField(axes, property.name) !== -1 || changedFromDefault(values[property.name], defaults?.[property.name])).length
  const failing = folded.filter(property => messages(errorSchema?.[property.name]).length > 0).map(property => property.name).join(' ')
  // A folded field that varies opens the fold too, as when a job with a matrix is put back into the form.
  const varying = folded.filter(property => indexOfField(axes, property.name) !== -1).map(property => property.name).join(' ')
  const [open, setOpen] = useState(false)
  const [shownFailures, setShownFailures] = useState('')
  const [shownVarying, setShownVarying] = useState('')
  if (failing !== shownFailures) {
    setShownFailures(failing)
    if (failing) setOpen(true)
  }
  if (varying !== shownVarying) {
    setShownVarying(varying)
    if (varying) setOpen(true)
  }
  if (folded.length === 0) return properties.map(propertyRow)
  return <>
    {first.map(propertyRow)}
    <Collapsible.Root className="schema-more" open={open} onOpenChange={setOpen}>
      <Collapsible.Trigger className="schema-more-trigger">
        <span className="schema-more-title">{t('additionalSettings')}</span>{' '}
        <span className="schema-more-count">{t('fieldCount', { count: folded.length })}</span>
        {changed > 0 && <>{' '}<span className="schema-more-changes">{t('changedCount', { count: changed })}</span></>}
        <Icon name="chevronDown" />
      </Collapsible.Trigger>
      <Collapsible.Panel className="schema-more-panel" hiddenUntilFound>
        <div className="schema-more-fields">{rest.map(propertyRow)}</div>
      </Collapsible.Panel>
    </Collapsible.Root>
  </>
}

function ObjectTemplate(props: ObjectFieldTemplateProps) {
  const { t } = useTranslation('schemaForm')
  const { title, properties, description, fieldPathId, onAddProperty, disabled, readonly, optionalDataControl } = props
  // The parameters themselves are the root object, which is not a field: the model's description of them stays in sight
  // at the top of the form. Objects within them list their fields as they come, with their (i) in their legend.
  const root = fieldPathId.path.length === 0 && !contextOf(props.registry).compact
  const fields = root ? <ParameterFields {...props} /> : properties.map(propertyRow)
  const text = root ? undefined : props.schema.description
  const vary = useContext(VaryHere)
  return <fieldset className="schema-object" {...fieldsetProps(fieldPathId.$id, text, vary)}><Legend id={fieldPathId.$id} title={title} text={text} />{helpText(fieldPathId.$id, text)}{root && description && <div className="ui-description">{description}</div>}{optionalDataControl}{fields}{canExpand(props.schema, props.uiSchema, props.formData) && <Button className="ui-add-item" size="small" disabled={disabled || readonly} onClick={onAddProperty}><Icon name="plus" />{t('addProperty')}</Button>}<span id={fieldPathId.$id} /></fieldset>
}

function ArrayTemplate({ title, items, canAdd, onAddClick, disabled, readonly, optionalDataControl, schema, fieldPathId }: ArrayFieldTemplateProps) {
  const { t } = useTranslation('schemaForm')
  const id = fieldPathId.$id
  const vary = useContext(VaryHere)
  return <fieldset className="schema-array" {...fieldsetProps(id, schema.description, vary)}><Legend id={id} title={title} text={schema.description} />{helpText(id, schema.description)}{optionalDataControl}{items}{canAdd && <Button className="ui-add-item" size="small" onClick={onAddClick} disabled={disabled || readonly}><Icon name="plus" />{title ? t('addNamed', { title }) : t('addItem')}</Button>}</fieldset>
}

function ArrayItemTemplate({ children, hasToolbar, buttonsProps, index }: ArrayFieldItemTemplateProps) {
  const { t } = useTranslation('schemaForm')
  const { hasRemove, hasMoveUp, hasMoveDown, onRemoveItem, onMoveUpItem, onMoveDownItem, disabled, readonly } = buttonsProps
  return <div className="schema-array-item"><div className="schema-array-content">{children}</div>{hasToolbar && <div className="schema-array-actions">
    {hasMoveUp && <Button size="small" variant="ghost" aria-label={t('moveUp', { number: index + 1 })} onClick={onMoveUpItem} disabled={disabled || readonly}>↑</Button>}
    {hasMoveDown && <Button size="small" variant="ghost" aria-label={t('moveDown', { number: index + 1 })} onClick={onMoveDownItem} disabled={disabled || readonly}>↓</Button>}
    {hasRemove && <Button size="small" aria-label={t('removeItem', { number: index + 1 })} variant="ghost" onClick={onRemoveItem} disabled={disabled || readonly}>{t('remove')}</Button>}
  </div>}</div>
}

function AdditionalTemplate({ children, schema, label, onKeyRename, onRemoveProperty, disabled, readonly }: WrapIfAdditionalTemplateProps) {
  const { t } = useTranslation('schemaForm')
  return <div>{ADDITIONAL_PROPERTY_FLAG in schema && <div className="schema-property-actions"><Input className="ui-input" aria-label={t('propertyName')} defaultValue={label} onBlur={event => onKeyRename(event.target.value)} disabled={disabled || readonly} /><Button size="small" variant="ghost" onClick={onRemoveProperty} disabled={disabled || readonly}>{t('removeProperty')}</Button></div>}{children}</div>
}

const widgets = { TextWidget: ValueWidget, URLWidget: TextWidget, EmailWidget: TextWidget, UpDownWidget: ValueWidget, TextareaWidget: TextWidget, SelectWidget, CheckboxWidget }
const fields = { ArrayField: NullableArrayField }
const templates = { FieldTemplate, ObjectFieldTemplate: ObjectTemplate, ArrayFieldTemplate: ArrayTemplate, ArrayFieldItemTemplate: ArrayItemTemplate, WrapIfAdditionalTemplate: AdditionalTemplate, MultiSchemaFieldTemplate: UnionTemplate }

// rjsf's own words, such as the "Option 1" names of union choices, come from the dictionary under their rjsf names.
const rjsfNames = new Map(Object.entries(TranslatableString).map(([name, text]) => [text, name as keyof typeof TranslatableString]))

function useTranslateString() {
  const { t } = useTranslation('schemaForm')
  return useCallback((text: TranslatableString, params?: string[]) => {
    const name = rjsfNames.get(text)
    return replaceStringParameters(name ? t(`rjsf.${name}`) : text, params)
  }, [t])
}

// The names of a union's parts in the form's language (TypeNames): Not set, and the name rjsf's select gives a type
// without a title of its own, after the field's title and the type's place, or after the place alone.
function useTypeNames(): TypeNames {
  const { t } = useTranslation('schemaForm')
  const translateString = useTranslateString()
  return useMemo(() => ({
    unset: t('unset'),
    typeName: (title, index) => title
      ? translateString(TranslatableString.TitleOptionPrefix, [title, String(index + 1)])
      : translateString(TranslatableString.OptionPrefix, [String(index + 1)]),
  }), [t, translateString])
}

// One value of a varied field (SP-GEVANNI-166) is a value of the field's schema, other than null, which keeps the job's
// value. The field's default is left out, so that a value yet to be entered stays empty instead of taking it. The value
// goes by `title`, its place in the list or the table, while each type of a field of several types keeps the name the
// field's own select gives it (`typeName`, from the type's place among the field's types).
function valueSchema(field: RJSFSchema, root: RJSFSchema, title: string, typeName: (index: number) => string): RJSFSchema {
  const { default: _default, ...schema } = field
  if (Array.isArray(schema.type)) {
    const types = schema.type.filter(type => type !== 'null')
    schema.type = types.length === 1 ? types[0] : types
  }
  if (Array.isArray(schema.enum)) schema.enum = schema.enum.filter(choice => choice !== null)
  // A type keeps its own title or its definition's, and a type without one takes the name the field's select gives it.
  const asValueType = (option: RJSFSchema | boolean, index: number): (RJSFSchema | boolean)[] =>
    typeof option !== 'object' ? [option] : option.type === 'null' ? [] : [ownTitle(option, root) ? option : { ...option, title: typeName(index) }]
  let result: RJSFSchema = schema
  for (const key of ['anyOf', 'oneOf'] as const) {
    const options = schema[key]?.flatMap(asValueType)
    if (!options) continue
    if (options.length === 1 && typeof options[0] === 'object') {
      const { [key]: _options, ...rest } = result
      result = { ...options[0], ...rest }
    } else result = { ...result, [key]: options }
  }
  return { ...result, title, ...(root.$defs ? { $defs: root.$defs } : {}), ...(root.definitions ? { definitions: root.definitions } : {}) }
}

type ValueFormProps = { id: string; label: string; schema: RJSFSchema; root: RJSFSchema; value: unknown; onChange: (value: unknown) => void; disabled?: boolean } & Pick<SchemaFormProps, 'uploadingId' | 'onUploadStateChange'>

// The editor of one value of a varied field: the field's own control, as the form draws it, without its name row.
function ValueForm({ id, label, schema, root, value, onChange, disabled, uploadingId, onUploadStateChange }: ValueFormProps) {
  const translateString = useTranslateString()
  const typeNames = useTypeNames()
  // A type without a title of its own goes by the field's title and the type's place, as the field shows it.
  const formSchema = useMemo(() => valueSchema(schema, root, label, index => typeNames.typeName(schema.title, index)), [schema, root, label, typeNames])
  const uiSchema = useMemo(() => inputFields(formSchema, typeNames), [formSchema, typeNames])
  return <Form schema={formSchema} uiSchema={uiSchema} formData={value} validator={validator} widgets={widgets} fields={fields} templates={templates} experimental_defaultFormStateBehavior={defaultFormStateBehavior} formContext={{ uploadingId, onUploadStateChange, compact: true, rootId: id }} translateString={translateString} tagName="div" idPrefix={id} noValidate noHtml5Validate showErrorList={false} disabled={disabled} onChange={event => onChange(event.formData)}>
    <span />
  </Form>
}

function valueEditor(registry: FieldTemplateProps['registry'], disabled: boolean | undefined): ValueEditor {
  const { uploadingId, onUploadStateChange, matrix } = contextOf(registry)
  return ({ id, label, field, value, onChange }) => <ValueForm id={id} label={label} schema={matrix!.schemaOf(field)} root={registry.rootSchema} value={value} onChange={onChange} disabled={disabled} uploadingId={uploadingId} onUploadStateChange={onUploadStateChange} />
}

export function SchemaForm({ schema, value, onChange, errors, disabled, uploadingId, onUploadStateChange, matrix }: SchemaFormProps) {
  const translateString = useTranslateString()
  const typeNames = useTypeNames()
  const formSchema = useMemo(() => nullableFields(schema), [schema])
  const uiSchema = useMemo(() => inputFields(formSchema, typeNames), [formSchema, typeNames])
  // The fields in the order the form shows them: those shown first, then those under Additional Settings (ParameterFields).
  const order = useMemo(() => {
    const names = Object.keys(formSchema.properties ?? {})
    return [...names.filter(name => shownFirst(formSchema, name)), ...names.filter(name => !shownFirst(formSchema, name))]
  }, [formSchema])
  const matrixState: MatrixState | undefined = matrix && {
    ...matrix, parameters: value, order,
    titleOf: field => fieldTitle(formSchema, field),
    schemaOf: field => { const property = formSchema.properties?.[field]; return property && typeof property === 'object' ? property : {} },
    choicesOf: fieldChoices(formSchema),
  }
  return <Form schema={formSchema} uiSchema={uiSchema} formData={value} validator={validator} widgets={widgets} fields={fields} templates={templates} experimental_defaultFormStateBehavior={defaultFormStateBehavior} formContext={{ uploadingId, onUploadStateChange, matrix: matrixState }} translateString={translateString} tagName="div" idPrefix="parameters" noValidate noHtml5Validate extraErrors={errors} showErrorList={false} disabled={disabled} onChange={event => onChange(event.formData ?? {})}>
    <span />
  </Form>
}
