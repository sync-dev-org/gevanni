import { useCallback, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Input } from '@base-ui/react/input'
import { Checkbox } from '@base-ui/react/checkbox'
import { Field } from '@base-ui/react/field'
import { getInputProps, getSchemaType, findSchemaDefinition, canExpand, replaceStringParameters, ADDITIONAL_PROPERTY_FLAG, TranslatableString, type RJSFSchema, type WidgetProps, type FieldProps, type FieldTemplateProps, type ObjectFieldTemplateProps, type ArrayFieldTemplateProps, type ArrayFieldItemTemplateProps, type ErrorSchema, type WrapIfAdditionalTemplateProps, type Experimental_DefaultFormStateBehavior } from '@rjsf/utils'
import Form, { getDefaultRegistry } from '@rjsf/core'
import validator from '@rjsf/validator-ajv8'
import { request, errorMessage } from './api'
import { Button } from './ui/Button'
import { Select } from './ui/Controls'
import { Icon } from './ui/Icon'
import type { InputDescriptor } from './types'
import type { UiSchema } from '@rjsf/utils'

export type Parameters = Record<string, unknown>
export type SchemaFormProps = {
  schema: RJSFSchema
  value: Parameters
  onChange: (value: Parameters) => void
  errors?: ErrorSchema
  disabled?: boolean
  uploadingId?: string | null
  onUploadStateChange?: (fieldId: string | null) => void
}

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

function allowsNull(schema: RJSFSchema) {
  return Array.isArray(schema.type) && schema.type.includes('null')
}

// The uiSchema the form's schema implies: a field that takes a stored input (SP-GEVANNI-106) gets the descriptor field,
// and a union names its null choice `unset`. A union of one object and null is a choice of that object or none, which the
// selector names after the field alone.
function inputFields(schema: RJSFSchema, unset: string, root = schema): UiSchema {
  const resolved = schema.$ref ? findSchemaDefinition(schema.$ref, root) : schema
  if (resolved.anyOf?.some(option => typeof option === 'object' && option.properties?.digest && option.properties?.filename && option.properties?.mime_type)) {
    return { 'ui:field': DescriptorField, 'ui:fieldReplacesAnyOrOneOf': true }
  }
  const key = resolved.anyOf ? 'anyOf' : resolved.oneOf ? 'oneOf' : null
  const choices = key ? resolved[key] as (RJSFSchema | boolean)[] : []
  const isNull = (option: RJSFSchema | boolean) => typeof option === 'object' && option.type === 'null'
  return {
    ...(key ? {
      [key]: choices.map(option => typeof option === 'boolean' ? {} : isNull(option) ? { 'ui:title': unset } : inputFields(option, unset, root)),
      ...(choices.length === 2 && choices.some(isNull) && choices.some(option => typeof option === 'object' && (option.$ref || option.type === 'object')) ? { 'ui:options': { optionalChoice: true } } : {}),
    } : {}),
    ...Object.fromEntries(Object.entries(resolved.properties ?? {}).map(([name, child]) => [name, typeof child === 'boolean' ? {} : inputFields(child, unset, root)])),
    ...(resolved.items && !Array.isArray(resolved.items) && typeof resolved.items === 'object' ? { items: inputFields(resolved.items, unset, root) } : {}),
  }
}

// The REST API's schemas do not say which free text fields hold long text: a declared maximum length says it for some,
// and many prompts declare none. A free text field is multi-line when it allows at least LONG_TEXT_LENGTH characters,
// or, without a maximum, when its name is one of LONG_TEXT_FIELDS exactly. Every other text field is one line.
const LONG_TEXT_LENGTH = 200
const LONG_TEXT_FIELDS = new Set(['prompt', 'negative_prompt', 'system_prompt', 'system_instruction', 'input', 'text', 'lyrics', 'style_instructions'])
function longText(schema: RJSFSchema, name: string) {
  if (schema.enum || schema.const !== undefined || schema.format || schema.pattern) return false
  return typeof schema.maxLength === 'number' ? schema.maxLength >= LONG_TEXT_LENGTH : LONG_TEXT_FIELDS.has(name)
}

function DescriptorField(props: FieldProps) {
  const { t } = useTranslation('schemaForm')
  const { schema, formData, fieldPathId, onChange, registry, name } = props
  const array = schema.anyOf?.find(option => typeof option === 'object' && option.type === 'array') as RJSFSchema | undefined
  const many = Array.isArray(formData)
  const nullable = schema.anyOf?.some(option => typeof option === 'object' && option.type === 'null')
  function messages(errors: unknown): string[] {
    if (!errors || typeof errors !== 'object') return []
    return Object.entries(errors).flatMap(([key, value]) => key === '__errors' && Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : messages(value))
  }
  const nestedErrors = Object.entries(props.errorSchema ?? {}).flatMap(([key, value]) => key === '__errors' ? [] : messages(value))
  return <>
    {array && <Select id={`${fieldPathId.$id}_format`} label={t('format', { label: schema.title ?? name })} value={many ? 'many' : 'single'} options={[{ value: 'single', label: t('file') }, { value: 'many', label: t('files') }]} onValueChange={next => onChange(next === 'many' ? [] : undefined, fieldPathId.path)} disabled={props.disabled || props.readonly} />}
    {many && array ? <DefaultArrayField {...props} schema={array} uiSchema={inputFields(array, t('unset'), registry.rootSchema)} /> : <TextWidget id={fieldPathId.$id} name={name} label={schema.title ?? name} value={formData} required={props.required} disabled={props.disabled} readonly={props.readonly} autofocus={props.autofocus} schema={{ type: nullable ? ['string', 'null'] : 'string' }} options={{ storedInput: true }} registry={registry} onChange={next => onChange(next, fieldPathId.path)} onBlur={props.onBlur} onFocus={props.onFocus} rawErrors={[...(props.rawErrors ?? []), ...nestedErrors]} />}
    {!many && nestedErrors.map((message, index) => <p className="ui-error" role="alert" key={index}>{message}</p>)}
  </>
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
  const { uploadingId, onUploadStateChange } = props.registry.formContext as Pick<SchemaFormProps, 'uploadingId' | 'onUploadStateChange'>
  const uploading = uploadingId === id
  const type = getSchemaType(schema)
  const numeric = type === 'number' || type === 'integer'
  const empty = allowsNull(schema) ? null : undefined
  const inputProps = getInputProps(schema, numeric ? 'number' : 'text')
  const storedInput = Boolean(props.options.storedInput)
  const descriptor = value && typeof value === 'object' && 'digest' in value ? value as InputDescriptor : undefined
  async function upload(file: File) {
    onUploadStateChange?.(id)
    setUploadError('')
    try {
      const body = new FormData()
      body.append('file', file)
      const result = await request<{ input: InputDescriptor; size_bytes: number }>('/api/uploads', { method: 'POST', body })
      onChange(result.input)
    } catch (error) {
      setUploadError(errorMessage(error))
    } finally { onUploadStateChange?.(null) }
  }
  return <>
    <Input {...inputProps} render={!numeric && !storedInput && longText(schema, props.name) ? <textarea rows={4} /> : undefined} id={id} className="ui-input" value={descriptor?.digest ?? value ?? ''} disabled={disabled || uploading} readOnly={readonly || schema.const !== undefined} aria-label={label} aria-invalid={Boolean(rawErrors?.length) || undefined} aria-describedby={`${id}-help ${id}-error`} onChange={event => onChange(event.target.value === '' ? empty : numeric ? Number(event.target.value) : descriptor && event.target.value.startsWith('sha256:') ? { ...descriptor, digest: event.target.value } : event.target.value)} onBlur={event => onBlur(id, event.target.value)} onFocus={event => onFocus(id, event.target.value)} />
    {storedInput && <label className="ui-upload"><Icon name="upload" />{uploading ? t('uploading') : t('upload')}<input type="file" disabled={disabled || readonly || uploading} aria-label={t('uploadFor', { label })} onChange={event => { const file = event.target.files?.[0]; if (file) void upload(file); event.target.value = '' }} /></label>}
    {uploadError && <p className="ui-error" role="alert">{uploadError}</p>}
  </>
}

function SelectWidget({ id, label, options, value, onChange, disabled, readonly, rawErrors, schema }: WidgetProps) {
  const { t } = useTranslation('schemaForm')
  const choices = options.enumOptions ?? []
  const nullable = allowsNull(schema)
  const selected = choices.findIndex(option => option.value === (nullable && value === undefined ? null : value))
  const union = /__(anyof|oneof)_select$/.test(id)
  return <Select id={id} label={union && !options.optionalChoice ? t('format', { label }) : label} labelledElsewhere={!union} options={choices.map((option, index) => ({ value: String(index), label: nullable && option.value === null ? t('unset') : option.label }))} value={selected === -1 ? null : String(selected)} onValueChange={next => onChange(next === null ? undefined : choices[Number(next)].value)} disabled={disabled || readonly} invalid={Boolean(rawErrors?.length)} descriptionId={`${id}-error`} />
}

function CheckboxWidget(props: WidgetProps) {
  const { id, label, value, onChange, disabled, readonly, schema } = props
  if (schema.enum && allowsNull(schema)) return <SelectWidget {...props} />
  return <label className="ui-check-field" htmlFor={id}><Checkbox.Root id={id} className="ui-checkbox" checked={Boolean(value)} onCheckedChange={checked => onChange(checked)} disabled={disabled || readonly}><Checkbox.Indicator><Icon name="check" width="14" height="14" strokeWidth="2.4" /></Checkbox.Indicator></Checkbox.Root><span>{label}</span></label>
}

function FieldTemplate(props: FieldTemplateProps) {
  const { id, hidden, label, children, description, rawErrors, help, schema, uiSchema } = props
  if (hidden) return <div hidden>{children}</div>
  const type = getSchemaType(schema)
  const container = type === 'object' || type === 'array'
  const union = Boolean((schema.oneOf || schema.anyOf) && !uiSchema?.['ui:field'])
  const checkbox = type === 'boolean' && !schema.enum
  // rjsf's displayLabel is false for booleans and custom fields, which still need their names here.
  const named = !container && !union && !checkbox && schema.const === undefined
  const descriptionBlock = !container && description ? <div id={`${id}-help`} className="ui-description">{description}</div> : null
  return <AdditionalTemplate {...props}><Field.Root name={id} className="schema-field" invalid={Boolean(rawErrors?.length)}>
    {named && <Field.Label className="ui-label" htmlFor={id}>{label}</Field.Label>}
    {!(union || checkbox) && descriptionBlock}{children}{(union || checkbox) && descriptionBlock}
    {rawErrors?.map((error, index) => <p className="ui-error" role="alert" id={index === 0 ? `${id}-error` : undefined} key={index}>{error}</p>)}{help}
  </Field.Root></AdditionalTemplate>
}

function ObjectTemplate(props: ObjectFieldTemplateProps) {
  const { t } = useTranslation('schemaForm')
  const { title, properties, description, fieldPathId, onAddProperty, disabled, readonly, optionalDataControl } = props
  return <fieldset className="schema-object"><legend>{title}</legend>{description && <div className="ui-description">{description}</div>}{optionalDataControl}{properties.map(property => <div key={property.name} hidden={property.hidden}>{property.content}</div>)}{canExpand(props.schema, props.uiSchema, props.formData) && <Button className="ui-add-item" size="small" disabled={disabled || readonly} onClick={onAddProperty}><Icon name="plus" />{t('addProperty')}</Button>}<span id={fieldPathId.$id} /></fieldset>
}

function ArrayTemplate({ title, items, canAdd, onAddClick, disabled, readonly, optionalDataControl, schema }: ArrayFieldTemplateProps) {
  const { t } = useTranslation('schemaForm')
  return <fieldset className="schema-array"><legend>{title}</legend>{schema.description && <div className="ui-description">{schema.description}</div>}{optionalDataControl}{items}{canAdd && <Button className="ui-add-item" size="small" onClick={onAddClick} disabled={disabled || readonly}><Icon name="plus" />{title ? t('addNamed', { title }) : t('addItem')}</Button>}</fieldset>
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

const widgets = { TextWidget, URLWidget: TextWidget, EmailWidget: TextWidget, UpDownWidget: TextWidget, TextareaWidget: TextWidget, SelectWidget, CheckboxWidget }
const fields = { ArrayField: NullableArrayField }
const templates = { FieldTemplate, ObjectFieldTemplate: ObjectTemplate, ArrayFieldTemplate: ArrayTemplate, ArrayFieldItemTemplate: ArrayItemTemplate, WrapIfAdditionalTemplate: AdditionalTemplate }

// rjsf's own words, such as the "Option 1" names of union choices, come from the dictionary under their rjsf names.
const rjsfNames = new Map(Object.entries(TranslatableString).map(([name, text]) => [text, name as keyof typeof TranslatableString]))

export function SchemaForm({ schema, value, onChange, errors, disabled, uploadingId, onUploadStateChange }: SchemaFormProps) {
  const { t } = useTranslation('schemaForm')
  const translateString = useCallback((text: TranslatableString, params?: string[]) => {
    const name = rjsfNames.get(text)
    return replaceStringParameters(name ? t(`rjsf.${name}`) : text, params)
  }, [t])
  const formSchema = useMemo(() => nullableFields(schema), [schema])
  const uiSchema = useMemo(() => inputFields(formSchema, t('unset')), [formSchema, t])
  return <Form schema={formSchema} uiSchema={uiSchema} formData={value} validator={validator} widgets={widgets} fields={fields} templates={templates} experimental_defaultFormStateBehavior={defaultFormStateBehavior} formContext={{ uploadingId, onUploadStateChange }} translateString={translateString} tagName="div" idPrefix="parameters" noValidate noHtml5Validate extraErrors={errors} showErrorList={false} disabled={disabled} onChange={event => onChange(event.formData ?? {})}>
    <span />
  </Form>
}
