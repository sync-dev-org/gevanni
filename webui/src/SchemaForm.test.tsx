import { act, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { SchemaForm } from './SchemaForm'
import falImage from './fixtures/fal-image.json'
import openaiDecisions from './fixtures/openai-decisions.json'
import nullableParameters from './fixtures/nullable-parameters.json'
import falEdit from './fixtures/fal-edit.json'
import falGeminiTts from './fixtures/fal-gemini-tts.json'
import falMinimax from './fixtures/fal-minimax-reference-to-video.json'
import { json, uploadedInput } from './testApi'
import type { ErrorSchema, RJSFSchema } from '@rjsf/utils'

// A field that takes a stored input as well as a path (SP-GEVANNI-106), as the REST API's schemas show one.
const storedInputOptions = (((falEdit as RJSFSchema).properties!.image_urls as RJSFSchema).items as RJSFSchema).anyOf!
function storedInput(title: string, extra: RJSFSchema = {}): RJSFSchema {
  return { title, anyOf: storedInputOptions, ...extra }
}
// Whether `later` comes after `earlier` in the page, as a reader meets them.
function follows(earlier: Element, later: Element) {
  return Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING)
}
// The text that names a field: its label, its legend or its checkbox's text. It is found even while it is folded away.
function fieldName(title: string) {
  return screen.getAllByText(title, { exact: true })[0]
}
const folded = (element: Element) => Boolean(element.closest('[hidden]'))
// The fold that holds the fields neither required nor marked important (SP-GEVANNI-161), which a user opens to edit them.
const additionalSettings = () => screen.getByRole('button', { name: /^Additional Settings/ })
const openAdditionalSettings = () => userEvent.click(additionalSettings())

// kling/v4/flash/text-to-video's Resolution, whose schema allows only 720p.
test('[SP-GEVANNI-88] a field fixed to one value by const shows its name, then its read-only value', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    resolution: { type: 'string', title: 'Resolution', const: '720p', default: '720p', description: 'Output resolution. Flash is 720p only.' },
  } }} value={{}} onChange={vi.fn()} />)
  const name = screen.getByText('Resolution', { selector: 'label' }) as HTMLLabelElement
  const value = screen.getByRole('textbox', { name: 'Resolution' }) as HTMLInputElement
  expect(name.htmlFor).toBe(value.id)
  expect(follows(name, value), 'the value follows the name').toBe(true)
  expect([value.value, value.readOnly]).toEqual(['720p', true])
})

// One field of each kind of control, each with a description (SP-GEVANNI-163).
const describedFields: RJSFSchema = { type: 'object', properties: {
  prompt: { type: 'string', title: 'Prompt', description: 'What to draw.' },
  seed: { type: 'integer', title: 'Seed', description: 'The same seed repeats a result.' },
  duration: { type: 'integer', title: 'Duration', minimum: 3, maximum: 20, default: 5, description: 'Video duration in seconds (3-20).' },
  resolution: { type: 'string', title: 'Resolution', enum: ['480P', '768P'], default: '768P', description: 'The output height.' },
  safety: { type: 'boolean', title: 'Enable Safety Checker', default: true, description: 'Checks the output.' },
  audio: storedInput('Target Audio', { default: null, anyOf: [...storedInputOptions, { type: 'null' }], description: 'An audio clip to keep.' }),
  references: { type: 'array', title: 'Reference Images', items: { anyOf: storedInputOptions }, description: 'Images to refer to.' },
  mixed: { title: 'Mixed', anyOf: [{ type: 'string', title: 'Text' }, { type: 'number', title: 'Number' }, { type: 'null' }], default: null, description: 'A name or a count.' },
  camera: { type: 'object', title: 'Camera', description: 'How the camera moves.', properties: { speed: { type: 'number', title: 'Speed' } } },
  quality: { type: 'string', title: 'Quality', const: 'high', default: 'high', description: 'Only high is offered.' },
} }
const describedText = (name: string) => ((describedFields.properties![name] as RJSFSchema).description)!
// The (i) that opens a field's description (SP-GEVANNI-163).
const infoButton = (name: string) => screen.getByRole('button', { name: `${name} description` })
const infoButtons = () => screen.queryAllByRole('button', { name: / description$/ })
// Whether a text is drawn: some element holds it that no hidden ancestor keeps out of sight.
const drawn = (text: string) => screen.queryAllByText(text).some(element => !element.closest('[hidden]'))
// The text an element's aria-describedby points at, as assistive technology reads it with the element.
const description = (element: Element) => (element.getAttribute('aria-describedby') ?? '').split(' ').map(id => id && document.getElementById(id)?.textContent).filter(Boolean).join(' ')

// For each kind: the field's description, the text that names the field, the control a person uses next, and every
// control that the description describes. A checkbox's name is the text right of its checkbox, after the checkbox.
const kinds = [
  { kind: 'a text field', field: 'prompt', title: 'Prompt', name: () => fieldName('Prompt'), next: () => screen.getByRole('textbox', { name: 'Prompt' }), controls: () => [screen.getByRole('textbox', { name: 'Prompt' })] },
  { kind: 'a number field', field: 'seed', title: 'Seed', name: () => fieldName('Seed'), next: () => screen.getByRole('spinbutton', { name: 'Seed' }), controls: () => [screen.getByRole('spinbutton', { name: 'Seed' })] },
  { kind: 'a slider field', field: 'duration', title: 'Duration', name: () => fieldName('Duration'), next: () => screen.getByRole('slider', { name: 'Duration' }), controls: () => [screen.getByRole('slider', { name: 'Duration' }), screen.getByRole('spinbutton', { name: 'Duration' })] },
  { kind: 'a select field', field: 'resolution', title: 'Resolution', name: () => fieldName('Resolution'), next: () => screen.getByRole('combobox', { name: 'Resolution' }), controls: () => [screen.getByRole('combobox', { name: 'Resolution' })] },
  { kind: 'a checkbox field', field: 'safety', title: 'Enable Safety Checker', name: () => fieldName('Enable Safety Checker'), next: () => fieldName('Target Audio'), controls: () => [screen.getByRole('checkbox', { name: 'Enable Safety Checker' })] },
  { kind: 'a file field', field: 'audio', title: 'Target Audio', name: () => fieldName('Target Audio'), next: () => screen.getByRole('textbox', { name: 'Target Audio' }), controls: () => [screen.getByRole('textbox', { name: 'Target Audio' }), screen.getByLabelText('Upload file for Target Audio')] },
  { kind: 'a list field', field: 'references', title: 'Reference Images', name: () => fieldName('Reference Images'), next: () => screen.getByRole('button', { name: 'Add Reference Images' }), controls: () => [screen.getByRole('group', { name: 'Reference Images' })] },
  { kind: 'a field of several types', field: 'mixed', title: 'Mixed', name: () => fieldName('Mixed format'), next: () => screen.getByRole('combobox', { name: 'Mixed format' }), controls: () => [screen.getByRole('combobox', { name: 'Mixed format' })] },
  { kind: 'a group of fields', field: 'camera', title: 'Camera', name: () => fieldName('Camera'), next: () => screen.getByRole('spinbutton', { name: 'Speed' }), controls: () => [screen.getByRole('group', { name: 'Camera' })] },
  { kind: 'a field fixed to one value', field: 'quality', title: 'Quality', name: () => fieldName('Quality'), next: () => screen.getByRole('textbox', { name: 'Quality' }), controls: () => [screen.getByRole('textbox', { name: 'Quality' })] },
]

test.each(kinds)('[SP-GEVANNI-163] $kind keeps its description out of sight until the (i) after its name opens the whole text', async ({ field, title, name, next }) => {
  const user = userEvent.setup()
  render(<SchemaForm schema={describedFields} value={{}} onChange={vi.fn()} />)
  const text = describedText(field)
  expect(drawn(text), 'the description before the (i) is pressed').toBe(false)
  const info = infoButton(title)
  expect(follows(name(), info), 'the (i) follows the name').toBe(true)
  expect(follows(info, next()), 'the field goes on after the (i)').toBe(true)
  await user.click(info)
  const popover = await screen.findByRole('dialog', { name: `${title} description` })
  expect(popover.textContent).toBe(text)
  expect(drawn(text), 'the description in the popover').toBe(true)
})

test.each(kinds)('[SP-GEVANNI-163] $kind ties its controls to its description with aria-describedby', ({ field, controls }) => {
  render(<SchemaForm schema={describedFields} value={{}} onChange={vi.fn()} />)
  for (const control of controls()) expect(description(control), control.outerHTML.slice(0, 80)).toBe(describedText(field))
})

test('[SP-GEVANNI-88] a field of several types ties its selector to the validation failure shown at the field', () => {
  const failure = 'Input should be a valid number'
  const errors: ErrorSchema = { mixed: {} }
  errors.mixed!.__errors = [failure]
  render(<SchemaForm schema={{ type: 'object', properties: {
    mixed: { title: 'Mixed', anyOf: [{ type: 'string', title: 'Text' }, { type: 'number', title: 'Number' }, { type: 'null' }], default: null },
  } }} value={{}} onChange={vi.fn()} errors={errors} />)
  const selector = screen.getByRole('combobox', { name: 'Mixed format' })
  expect(selector.getAttribute('aria-invalid')).toBe('true')
  expect(description(selector)).toBe(failure)
})

test('[SP-GEVANNI-163] a checkbox field puts its (i) after the words right of the checkbox, and pressing the (i) leaves the checkbox as it was', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={{ type: 'object', properties: { safety: describedFields.properties!.safety } }} initial={{ safety: true }} />)
  const checkbox = screen.getByRole('checkbox', { name: 'Enable Safety Checker' })
  const words = fieldName('Enable Safety Checker')
  const info = infoButton('Enable Safety Checker')
  expect(follows(checkbox, words) && follows(words, info), 'the checkbox, its words, then the (i)').toBe(true)
  expect(info.closest('label'), 'the (i) is outside the label that toggles the checkbox').toBeNull()
  await user.click(info)
  expect(await screen.findByRole('dialog', { name: 'Enable Safety Checker description' })).toBeTruthy()
  expect(checkbox.getAttribute('aria-checked')).toBe('true')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ safety: true })
})

test('[SP-GEVANNI-163] a field without a description has no (i)', () => {
  const plain = Object.fromEntries(Object.entries(describedFields.properties!).map(([name, field]) => {
    const { description: _description, ...rest } = field as RJSFSchema
    return [name, rest]
  }))
  render(<SchemaForm schema={{ type: 'object', properties: plain }} value={{}} onChange={vi.fn()} />)
  expect(infoButtons()).toEqual([])
})

test('[SP-GEVANNI-163] opening and closing every description leaves the values the form sends as they were', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={describedFields} initial={{ prompt: 'A cat', duration: 8, resolution: '480P', safety: false, mixed: 'wide', camera: { speed: 2 } }} />)
  const before = screen.getByTestId('parameters').textContent
  expect(infoButtons()).toHaveLength(kinds.length)
  for (const info of infoButtons()) {
    await user.click(info)
    expect(await screen.findByRole('dialog')).toBeTruthy()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  }
  expect(screen.getByTestId('parameters').textContent).toBe(before)
})

test('[SP-GEVANNI-163] the minimax form draws no field description until its (i) is pressed, and the (i) opens the whole text', async () => {
  const user = userEvent.setup()
  const schema = falMinimax as RJSFSchema
  render(<SchemaForm schema={schema} value={{}} onChange={vi.fn()} />)
  await openAdditionalSettings()
  for (const field of Object.values(schema.properties!) as RJSFSchema[]) {
    expect(drawn(field.description!), field.title).toBe(false)
    expect(infoButton(field.title!), field.title).toBeTruthy()
  }
  const audio = (schema.properties!.target_audio_url as RJSFSchema).description!
  await user.click(infoButton('Target Audio Url'))
  expect((await screen.findByRole('dialog', { name: 'Target Audio Url description' })).textContent).toBe(audio)
})

test('[SP-GEVANNI-88] the description of the whole parameter object appears once', () => {
  render(<SchemaForm schema={{ type: 'object', description: 'Proteus video enhancement.', properties: { prompt: { type: 'string', title: 'Prompt' } } }} value={{}} onChange={vi.fn()} />)
  expect(screen.getAllByText('Proteus video enhancement.')).toHaveLength(1)
})

test('[SP-GEVANNI-88] an optional object without a title is chosen between Not set and the object, not numbered options', async () => {
  render(<EditingForm schema={{
    type: 'object',
    $defs: { ExternalStorage: { type: 'object', title: 'ExternalStorage', properties: { bucket: { type: 'string', title: 'Bucket' } }, required: ['bucket'] } },
    properties: { destination_external: { default: null, anyOf: [{ $ref: '#/$defs/ExternalStorage' }, { type: 'null' }] } },
  }} />)
  const select = screen.getByRole('combobox', { name: 'destination_external' })
  expect(select.textContent).toContain('Not set')
  expect(screen.queryByText(/option \d/i)).toBeNull()
  expect(screen.queryByText(/ format$/)).toBeNull()
  await userEvent.click(select)
  expect((await screen.findAllByRole('option')).map(option => option.textContent?.replace('✓', ''))).toEqual(['ExternalStorage', 'Not set'])
  await userEvent.click(screen.getByRole('option', { name: 'ExternalStorage' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Bucket' }), 'renders')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).destination_external).toEqual({ bucket: 'renders' })
})

test('[SP-GEVANNI-89] only a field that takes a stored input offers an upload, whatever the names of the others', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    audio_bitrate: { type: 'string', title: 'Audio Bitrate' },
    video_bitrate: { anyOf: [{ type: 'string' }, { type: 'null' }], default: null, title: 'Video Bitrate' },
    video_profile: { type: 'string', title: 'Video Profile' },
    webhook_url: { anyOf: [{ type: 'string' }, { type: 'null' }], default: null, title: 'Webhook Url' },
    source_path: storedInput('Source Path'),
  } }} value={{}} onChange={vi.fn()} />)
  expect(screen.getByLabelText('Upload file for Source Path')).toBeTruthy()
  for (const name of ['Audio Bitrate', 'Video Bitrate', 'Video Profile', 'Webhook Url']) expect(screen.queryByLabelText(`Upload file for ${name}`), name).toBeNull()
  expect(screen.getAllByText('Upload file')).toHaveLength(1)
})

test('[SP-GEVANNI-88] React 19 renders the schema form and returns edited parameters', async () => {
  const onChange = vi.fn()
  render(<SchemaForm schema={{ type: 'object', properties: { prompt: { type: 'string', title: 'Prompt' } } }} value={{ prompt: 'Bird' }} onChange={onChange} />)
  const prompt = screen.getByRole('textbox', { name: /Prompt/ })
  expect((prompt as HTMLInputElement).value).toBe('Bird')
  await userEvent.type(prompt, 's')
  expect(onChange).toHaveBeenLastCalledWith({ prompt: 'Birds' })
})

function EditingForm({ schema, initial = {} }: { schema: RJSFSchema; initial?: Record<string, unknown> }) {
  const [value, setValue] = useState(initial)
  return <><SchemaForm schema={schema} value={value} onChange={setValue} /><output data-testid="parameters">{JSON.stringify(value)}</output></>
}

test('[SP-GEVANNI-88] nullable numbers, text and booleans show their inputs, defaults and bounds without a format selector', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={nullableParameters as RJSFSchema} />)
  const seed = screen.getByRole('spinbutton', { name: 'Seed' }) as HTMLInputElement
  const temperature = screen.getByRole('spinbutton', { name: 'Temperature' }) as HTMLInputElement
  const instruction = screen.getByRole('textbox', { name: 'System Instruction' }) as HTMLInputElement
  const cache = screen.getByRole('checkbox', { name: 'Use Cache' })
  expect(seed.value).toBe('')
  expect(seed.min).toBe('0')
  expect(seed.max).toBe('2147483647')
  expect(screen.getByText('Seed for reproducible images.')).toBeTruthy()
  expect(temperature.value).toBe('0.5')
  expect(temperature.min).toBe('0')
  expect(temperature.max).toBe('2')
  expect(temperature.step).toBe('0.1')
  expect(instruction.value).toBe('')
  expect(cache.getAttribute('aria-checked')).toBe('false')
  expect(screen.queryByRole('combobox', { name: /format/ })).toBeNull()
  expect(screen.queryByText(/option [12]/i)).toBeNull()
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toMatchObject({ seed: null, temperature: 0.5, system_instruction: null, use_cache: null })
  await userEvent.type(seed, '0')
  await user.click(instruction)
  await user.paste('Be concise')
  await userEvent.click(cache)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toMatchObject({ seed: 0, system_instruction: 'Be concise', use_cache: true })
  await userEvent.clear(seed)
  await userEvent.clear(temperature)
  await userEvent.clear(instruction)
  await userEvent.click(cache)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toMatchObject({ seed: null, temperature: null, system_instruction: null, use_cache: false })
})

test.each([
  { type: 'string', values: ['1:1', '16:9'] },
  { type: 'integer', values: [0, 2] },
  { type: 'boolean', values: [false, true] },
])('[SP-GEVANNI-88] a nullable $type enum uses one select for typed choices and Not set', async ({ type, values }) => {
  const schema = { type: 'object', properties: { choice: { anyOf: [{ type, enum: values, title: 'Choice' }, { type: 'null' }], default: null } } } as RJSFSchema
  render(<EditingForm schema={schema} />)
  const select = screen.getByRole('combobox', { name: 'Choice' })
  expect(screen.getAllByRole('combobox')).toHaveLength(1)
  expect(select.textContent).toContain('Not set')
  await userEvent.click(select)
  expect((await screen.findAllByRole('option')).map(option => option.textContent?.replace('✓', ''))).toEqual(['Not set', ...values.map(String)])
  await userEvent.click(screen.getByRole('option', { name: String(values[0]) }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ choice: values[0] })
  await userEvent.click(select)
  await userEvent.click(await screen.findByRole('option', { name: 'Not set' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ choice: null })
  expect(screen.queryByText(/option [12]/i)).toBeNull()
})

test('[SP-GEVANNI-88] a nullable Thinking Level const offers high and Not set in one select', async () => {
  render(<EditingForm schema={nullableParameters as RJSFSchema} initial={{ thinking_level: null }} />)
  const select = screen.getByRole('combobox', { name: 'Thinking Level' })
  expect(select.textContent).toContain('Not set')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).thinking_level).toBeNull()
  expect(screen.queryByRole('textbox', { name: 'Thinking Level' })).toBeNull()
  expect(screen.queryByRole('combobox', { name: 'Thinking Level format' })).toBeNull()
  await userEvent.click(select)
  expect((await screen.findAllByRole('option')).map(option => option.textContent?.replace('✓', ''))).toEqual(['Not set', 'high'])
  await userEvent.click(screen.getByRole('option', { name: 'high' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).thinking_level).toBe('high')
})

// Whether a select marks the value it shows as unset, which its stylesheet draws in an empty field's placeholder color.
const markedUnset = (select: HTMLElement) => select.hasAttribute('data-unset')

test('[SP-GEVANNI-94] a nullable select marks its Not set as unset, and a chosen value is not marked', async () => {
  render(<EditingForm schema={nullableParameters as RJSFSchema} initial={{ thinking_level: null }} />)
  const select = screen.getByRole('combobox', { name: 'Thinking Level' })
  expect(select.textContent).toContain('Not set')
  expect(markedUnset(select)).toBe(true)
  await userEvent.click(select)
  await userEvent.click(await screen.findByRole('option', { name: 'high' }))
  expect(markedUnset(select)).toBe(false)
  await userEvent.click(select)
  await userEvent.click(await screen.findByRole('option', { name: 'Not set' }))
  expect(markedUnset(select)).toBe(true)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).thinking_level).toBeNull()
})

test.each([
  { name: 'Mixed format', chosen: 'Text', key: 'mixed', property: { title: 'Mixed', anyOf: [{ type: 'string', title: 'Text' }, { type: 'number', title: 'Number' }, { type: 'null' }], default: null } },
  { name: 'destination_external', chosen: 'ExternalStorage', key: 'destination_external', property: { default: null, anyOf: [{ $ref: '#/$defs/ExternalStorage' }, { type: 'null' }] } },
])('[SP-GEVANNI-94] the selector of a union with null, $name, marks its Not set choice as unset, and another choice is not marked', async ({ name, chosen, key, property }) => {
  render(<EditingForm schema={{
    type: 'object',
    $defs: { ExternalStorage: { type: 'object', title: 'ExternalStorage', properties: { bucket: { type: 'string', title: 'Bucket' } } } },
    properties: { [key]: property },
  } as RJSFSchema} />)
  const select = screen.getByRole('combobox', { name })
  expect(select.textContent).toContain('Not set')
  expect(markedUnset(select)).toBe(true)
  await userEvent.click(select)
  await userEvent.click(await screen.findByRole('option', { name: chosen }))
  expect(markedUnset(screen.getByRole('combobox', { name }))).toBe(false)
})

test('[SP-GEVANNI-94] a select of choices without a value marks its Choose… as unset, and a chosen value is not marked', async () => {
  render(<EditingForm schema={{ type: 'object', properties: { style: { type: 'string', title: 'Style', enum: ['vivid', 'natural'] } } }} />)
  const select = screen.getByRole('combobox', { name: 'Style' })
  expect(select.textContent).toContain('Choose…')
  expect(markedUnset(select)).toBe(true)
  await userEvent.click(select)
  await userEvent.click(await screen.findByRole('option', { name: 'vivid' }))
  expect(markedUnset(select)).toBe(false)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ style: 'vivid' })
})

test('[SP-GEVANNI-88] unions with multiple value types and oneOf keep their format selectors', async () => {
  render(<EditingForm schema={{ type: 'object', properties: {
    mixed: { title: 'Mixed', anyOf: [{ type: 'string', title: 'Text' }, { type: 'number', title: 'Number' }, { type: 'null' }], default: null },
    exclusive: { title: 'Exclusive', oneOf: [{ type: 'string', title: 'Text' }, { type: 'null' }], default: null },
  } }} />)
  await userEvent.click(screen.getByRole('combobox', { name: 'Mixed format' }))
  await userEvent.click(await screen.findByRole('option', { name: 'Number' }))
  await userEvent.type(screen.getByRole('spinbutton', { name: 'Number' }), '12')
  await userEvent.click(screen.getByRole('combobox', { name: 'Exclusive format' }))
  await userEvent.click(await screen.findByRole('option', { name: 'Text' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Text' }), 'Hello')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ mixed: 12, exclusive: 'Hello' })
})

test('[SP-GEVANNI-166] [SP-GEVANNI-88] a varied value of a field whose null type comes first numbers its other types as the field does, without the null type, since a value of null keeps the job’s value', async () => {
  const shapes: RJSFSchema = { type: 'object', properties: {
    shape: { title: 'Shape', anyOf: [{ type: 'null' }, { type: 'string', enum: ['round', 'square'] }, { type: 'integer' }], default: null },
  } }
  const optionNames = async (select: HTMLElement) => {
    await userEvent.click(select)
    const names = (await screen.findAllByRole('option')).map(option => option.textContent)
    await userEvent.keyboard('{Escape}')
    return names
  }
  const outside = render(<SchemaForm schema={shapes} value={{}} onChange={vi.fn()} />)
  const types = await optionNames(screen.getByRole('combobox', { name: 'Shape format' }))
  expect(types).toEqual(['Not set', 'Shape option 2', 'Shape option 3'])
  outside.unmount()
  render(<SchemaForm schema={shapes} value={{}} onChange={vi.fn()} matrix={{ axes: [{ field: 'shape', values: ['round'] }], onChange: vi.fn() }} />)
  const value = screen.getByRole('combobox', { name: 'Shape value 1 format' })
  expect(value.textContent).toBe('Shape option 2')
  expect(await optionNames(value)).toEqual(types.slice(1))
})

// fal's openai/gpt-image-2.5/flare/text-to-image Image Size, as the REST API gives it: a preset name, or a width and a
// height whose bounds give each a slider outside a varied field.
const imageSizes: RJSFSchema = { type: 'object', required: ['prompt'], properties: {
  prompt: { type: 'string', title: 'Prompt' },
  image_size: { title: 'Image Size', anyOf: [{ type: 'string', enum: ['square_hd', 'square', 'landscape_4_3', 'auto'] }, { $ref: '#/$defs/ImageSize' }], default: 'landscape_4_3', description: 'The size of the generated image.' },
}, $defs: { ImageSize: { title: 'ImageSize', type: 'object', additionalProperties: false, properties: {
  width: { title: 'Width', type: 'integer', default: 1024, exclusiveMinimum: 0, maximum: 3840, multipleOf: 16, description: 'The width of the generated image.' },
  height: { title: 'Height', type: 'integer', default: 1024, exclusiveMinimum: 0, maximum: 3840, multipleOf: 16, description: 'The height of the generated image.' },
} } } }
// Whether a field's name is in sight: drawn, rather than kept for assistive technology alone.
const inSight = (name: Element) => !name.closest('.sr-only, [hidden]')

test('[SP-GEVANNI-166] [SP-GEVANNI-88] in a varied field’s list and in its table, the select within a value’s type is named after the type for assistive technology, as the type’s other controls are, and the fields within an object type show their names and (i) as they do outside', () => {
  const check = (preset: HTMLElement, size: HTMLElement) => {
    // The type select shows the type's name in sight, so the select within the type keeps that name for assistive
    // technology alone, as the type's text and number fields do.
    const select = within(preset).getByRole('combobox', { name: 'Image Size option 1' })
    expect(select.textContent).toBe('square')
    expect(inSight(document.querySelector(`label[for="${CSS.escape(select.id)}"]`)!)).toBe(false)
    for (const title of ['Width', 'Height']) {
      const field = within(size).getByRole('spinbutton', { name: title })
      const name = within(size).getByText(title, { selector: 'label' }) as HTMLLabelElement
      expect([name.htmlFor, inSight(name)]).toEqual([field.id, true])
      expect(within(size).getByRole('button', { name: `${title} description` })).toBeTruthy()
    }
  }
  const listed = render(<SchemaForm schema={imageSizes} value={{ prompt: 'Bird' }} onChange={vi.fn()} matrix={{ axes: [{ field: 'image_size', values: ['square', { width: 512, height: 768 }] }], onChange: vi.fn() }} />)
  const items = within(screen.getByRole('group', { name: 'Image Size values' })).getAllByRole('listitem')
  check(items[0], items[1])
  listed.unmount()
  render(<SchemaForm schema={imageSizes} value={{ prompt: 'Bird' }} onChange={vi.fn()} matrix={{ axes: [{ fields: ['prompt', 'image_size'], value_set: [['Bird', 'square'], ['Heron', { width: 512, height: 768 }]] }], onChange: vi.fn() }} />)
  const cell = (row: number) => within(screen.getByRole('table')).getAllByRole('row')[row].querySelectorAll('td')[1] as HTMLElement
  check(cell(1), cell(2))
})

test('[SP-GEVANNI-88] [SP-GEVANNI-166] a field of several types lays out its type select and the chosen type’s controls as rows of one grid, outside and in a varied value', async () => {
  const rowsOf = (select: HTMLElement) => {
    const union = select.closest('.ui-select-field')!.parentElement!
    expect(union.classList.contains('schema-union')).toBe(true)
    return union.children.length
  }
  const outside = render(<SchemaForm schema={imageSizes} value={{ prompt: 'Bird', image_size: { width: 512, height: 768 } }} onChange={vi.fn()} />)
  await openAdditionalSettings()
  expect(rowsOf(screen.getByRole('combobox', { name: 'Image Size format' }))).toBe(2)
  outside.unmount()
  render(<SchemaForm schema={imageSizes} value={{ prompt: 'Bird' }} onChange={vi.fn()} matrix={{ axes: [{ field: 'image_size', values: ['square'] }], onChange: vi.fn() }} />)
  expect(rowsOf(screen.getByRole('combobox', { name: 'Image Size value 1 format' }))).toBe(2)
})

test('[SP-GEVANNI-166] [SP-GEVANNI-89] a varied value of a field that takes one stored input or a list of them names its File and Files select by the value’s place for assistive technology alone, as the value’s type select is named, while outside the varied field the select’s name is in sight', () => {
  const schema: RJSFSchema = { type: 'object', required: ['prompt', 'image'], properties: {
    prompt: { type: 'string', title: 'Prompt' },
    image: storedInput('Image', { anyOf: [...storedInputOptions, { type: 'array', items: { anyOf: storedInputOptions } }] }),
  } }
  const nameOf = (select: HTMLElement) => document.querySelector(`label[for="${CSS.escape(select.id)}"]`)!
  const outside = render(<SchemaForm schema={schema} value={{ prompt: 'Bird' }} onChange={vi.fn()} />)
  expect(inSight(screen.getByText('Image format', { selector: 'label' }))).toBe(true)
  outside.unmount()
  const listed = render(<SchemaForm schema={schema} value={{ prompt: 'Bird' }} onChange={vi.fn()} matrix={{ axes: [{ field: 'image', values: [uploadedInput] }], onChange: vi.fn() }} />)
  expect(inSight(nameOf(screen.getByRole('combobox', { name: 'Image value 1 format' })))).toBe(false)
  listed.unmount()
  render(<SchemaForm schema={schema} value={{ prompt: 'Bird' }} onChange={vi.fn()} matrix={{ axes: [{ fields: ['prompt', 'image'], value_set: [['Bird', uploadedInput]] }], onChange: vi.fn() }} />)
  expect(inSight(nameOf(within(screen.getByRole('table')).getByRole('combobox', { name: 'Image in row 1 format' })))).toBe(false)
})

test('[SP-GEVANNI-88] [SP-GEVANNI-166] outside a varied field, the controls of a type without a title of its own go by the name the type select shows for that type, in sight, as a type with a title goes by its title and as the varied field’s list and table name them', async () => {
  // Image Size's preset names: the type select shows the type as Image Size option 1, and the preset select under it
  // goes by that name, never by the field's key.
  const sizes = render(<SchemaForm schema={imageSizes} value={{ prompt: 'Bird' }} onChange={vi.fn()} />)
  await openAdditionalSettings()
  expect(screen.getByRole('combobox', { name: 'Image Size format' }).textContent).toBe('Image Size option 1')
  const preset = screen.getByRole('combobox', { name: 'Image Size option 1' })
  expect(preset.textContent).toBe('landscape_4_3')
  expect(inSight(document.querySelector(`label[for="${CSS.escape(preset.id)}"]`)!)).toBe(true)
  expect(screen.queryByText('image_size')).toBeNull()
  sizes.unmount()
  // A text type and a number type without titles of their own are named the same way.
  render(<EditingForm schema={{ type: 'object', properties: { amount: { title: 'Amount', anyOf: [{ type: 'string' }, { type: 'integer' }], default: 'all' } } }} />)
  expect((screen.getByRole('textbox', { name: 'Amount option 1' }) as HTMLInputElement).value).toBe('all')
  await userEvent.click(screen.getByRole('combobox', { name: 'Amount format' }))
  await userEvent.click(await screen.findByRole('option', { name: 'Amount option 2' }))
  await userEvent.type(screen.getByRole('spinbutton', { name: 'Amount option 2' }), '3')
  expect(screen.queryByText('amount')).toBeNull()
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).amount).toBe(3)
})

test('[SP-GEVANNI-89] outside a varied field, the File and Files select of a field that takes one stored input or a list of them goes by its own name, the field’s title and format, apart from the field’s input, which the field’s name labels', () => {
  const schema: RJSFSchema = { type: 'object', required: ['prompt', 'image'], properties: {
    prompt: { type: 'string', title: 'Prompt' },
    image: storedInput('Image', { anyOf: [...storedInputOptions, { type: 'array', items: { anyOf: storedInputOptions } }] }),
  } }
  const one = render(<SchemaForm schema={schema} value={{ prompt: 'Bird' }} onChange={vi.fn()} />)
  const select = screen.getByRole('combobox', { name: 'Image format' })
  expect(select.textContent).toBe('File')
  const input = screen.getByRole('textbox', { name: 'Image' })
  expect((screen.getByText('Image', { selector: 'label' }) as HTMLLabelElement).htmlFor).toBe(input.id)
  expect(input.id).not.toBe(select.id)
  expect(document.querySelectorAll(`#${CSS.escape(input.id)}`)).toHaveLength(1)
  one.unmount()
  render(<SchemaForm schema={schema} value={{ prompt: 'Bird', image: [uploadedInput] }} onChange={vi.fn()} />)
  expect(screen.getByRole('combobox', { name: 'Image format' }).textContent).toBe('Files')
})

test('[SP-GEVANNI-89] [SP-GEVANNI-166] a field that takes one stored input or a list of them lays out its File and Files select and the chosen form’s controls as rows of one grid, as a field of several types does, outside and in a varied field’s list and table', () => {
  const schema: RJSFSchema = { type: 'object', required: ['prompt', 'image'], properties: {
    prompt: { type: 'string', title: 'Prompt' },
    image: storedInput('Image', { anyOf: [...storedInputOptions, { type: 'array', items: { anyOf: storedInputOptions } }] }),
  } }
  // The select's row, then one row holding the file's input or the uploaded file with its Upload.
  const rows = (select: HTMLElement) => {
    const union = select.closest('.schema-union')!
    expect(union.closest('.schema-field')).toBe(select.closest('.schema-field'))
    expect(union.children).toHaveLength(2)
    expect(union.children[0].contains(select)).toBe(true)
    return union.children[1] as HTMLElement
  }
  const outside = render(<SchemaForm schema={schema} value={{ prompt: 'Bird' }} onChange={vi.fn()} />)
  const control = rows(document.getElementById('parameters_image_format')!)
  expect(within(control).getByRole('textbox', { name: 'Image' })).toBeTruthy()
  expect(within(control).getByLabelText('Upload file for Image')).toBeTruthy()
  outside.unmount()
  const listed = render(<SchemaForm schema={schema} value={{ prompt: 'Bird' }} onChange={vi.fn()} matrix={{ axes: [{ field: 'image', values: [uploadedInput] }], onChange: vi.fn() }} />)
  expect(within(rows(screen.getByRole('combobox', { name: 'Image value 1 format' }))).getByRole('group', { name: 'Image value 1' })).toBeTruthy()
  listed.unmount()
  render(<SchemaForm schema={schema} value={{ prompt: 'Bird' }} onChange={vi.fn()} matrix={{ axes: [{ fields: ['prompt', 'image'], value_set: [['Bird', uploadedInput]] }], onChange: vi.fn() }} />)
  expect(within(rows(screen.getByRole('combobox', { name: 'Image in row 1 format' }))).getByRole('group', { name: 'Image in row 1' })).toBeTruthy()
})

test('[SP-GEVANNI-88] nullable questions stay null until an item is added and return to null after its removal', async () => {
  render(<EditingForm schema={openaiDecisions as RJSFSchema} />)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions).toBeNull()
  await openAdditionalSettings()
  await userEvent.click(screen.getByRole('button', { name: 'Add Questions' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions).toHaveLength(1)
  expect(screen.getByRole('combobox', { name: 'questions-0 format' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'Remove item 1' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions).toBeNull()
})

test('[SP-GEVANNI-88] fal image presets switch to width and height with the server schema defaults and bounds', async () => {
  render(<EditingForm schema={falImage as RJSFSchema} />)
  await openAdditionalSettings()
  expect((screen.getByRole('spinbutton', { name: /^Num Images/ }) as HTMLInputElement).value).toBe('1')
  const size = screen.getByRole('combobox', { name: 'Image Size format' })
  await userEvent.click(size)
  await userEvent.click(await screen.findByRole('option', { name: 'ImageSize' }))
  const width = screen.getByRole('spinbutton', { name: /^Width/ }) as HTMLInputElement
  expect(width.value).toBe('512')
  expect(width.getAttribute('max')).toBe('14142')
  await userEvent.clear(width)
  await userEvent.type(width, '768')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).image_size).toEqual({ width: 768, height: 512 })
})

test('[SP-GEVANNI-88] OpenAI object arrays and discriminated question unions preserve typed values when edited', async () => {
  render(<EditingForm schema={openaiDecisions as RJSFSchema} initial={{ input: 'Classify', questions: [{ type: 'choice', instructions: 'Choose a color', choices: [{ value: 'red' }, { value: true }] }] }} />)
  await openAdditionalSettings()
  const instructions = screen.getByRole('textbox', { name: /^Instructions/ })
  await userEvent.type(instructions, '!')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions[0]).toMatchObject({ type: 'choice', instructions: 'Choose a color!', choices: [{ value: 'red' }, { value: true }] })
  expect((screen.getByRole('textbox', { name: 'Type' }) as HTMLInputElement).readOnly).toBe(true)
  await userEvent.click(screen.getByRole('combobox', { name: 'questions-0 format' }))
  await userEvent.click(await screen.findByRole('option', { name: 'ScoreQuestion' }))
  await screen.findByText('Levels', { exact: true })
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions[0].type).toBe('score')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions[0].choices).toBeUndefined()
})

test('[SP-GEVANNI-89] an upload finishing after a model change cannot alter the newly selected form', async () => {
  let finish!: (response: Response) => void
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(resolve => { finish = resolve })))
  const previous = vi.fn()
  const current = vi.fn()
  const schema: RJSFSchema = { type: 'object', properties: { image_url: storedInput('Image') } }
  const { rerender } = render(<SchemaForm key="previous" schema={schema} value={{}} onChange={previous} />)
  await userEvent.upload(screen.getByLabelText('Upload file for Image'), new File(['image'], 'image.png'))
  rerender(<SchemaForm key="current" schema={schema} value={{ image_url: 'uploads/current.png' }} onChange={current} />)
  await act(async () => { finish(json({ input: uploadedInput, size_bytes: 5 }, 201)) })
  expect(previous).not.toHaveBeenCalled()
  expect(current).not.toHaveBeenCalled()
  expect((screen.getByRole('textbox', { name: 'Image' }) as HTMLInputElement).value).toBe('uploads/current.png')
  vi.unstubAllGlobals()
})

test('[SP-GEVANNI-89] uploading an input puts the returned descriptor object into the corresponding parameter', async () => {
  const api = vi.fn(async (_url: string, _init?: RequestInit) => json({ input: uploadedInput, size_bytes: 5 }, 201))
  vi.stubGlobal('fetch', api)
  render(<EditingForm schema={{ type: 'object', properties: { image_url: storedInput('Image') } }} />)
  const file = new File(['image'], 'reference.png', { type: 'image/png' })
  await userEvent.upload(screen.getByLabelText('Upload file for Image'), file)
  await waitFor(() => expect(JSON.parse(screen.getByTestId('parameters').textContent!).image_url).toEqual(uploadedInput))
  expect(api.mock.calls[0][0]).toBe('/api/uploads')
  expect((api.mock.calls[0][1] as RequestInit).body).toBeInstanceOf(FormData)
  expect(((api.mock.calls[0][1] as RequestInit).body as FormData).get('file')).toBe(file)
  vi.unstubAllGlobals()
})

test('[SP-GEVANNI-89] scalar and array input descriptors survive other edits and show nested server errors at the input', async () => {
  const schema = falEdit as RJSFSchema
  const items = (schema.properties!.image_urls as RJSFSchema).items as RJSFSchema
  const onChange = vi.fn()
  const errors: ErrorSchema = { image: { digest: {} } }
  errors.image!.digest!.__errors = ['Stored input digest is missing']
  render(<SchemaForm schema={{ type: 'object', properties: { image: { ...items, title: 'Image' }, prompt: { type: 'string', title: 'Prompt' }, image_urls: schema.properties!.image_urls } }} value={{ image: uploadedInput, prompt: 'Bird', image_urls: [uploadedInput] }} onChange={onChange} errors={errors} />)
  expect(screen.queryByText('Filename')).toBeNull()
  await userEvent.type(screen.getByRole('textbox', { name: 'Prompt' }), '!')
  expect(onChange).toHaveBeenLastCalledWith({ image: uploadedInput, prompt: 'Bird!', image_urls: [uploadedInput] })
  const message = screen.getByText('Stored input digest is missing')
  expect(message.closest('.schema-field')?.contains(screen.getByRole('group', { name: 'Image' }))).toBe(true)
})

test('[SP-GEVANNI-89] clearing a nullable input descriptor returns null', async () => {
  const items = ((falEdit as RJSFSchema).properties!.image_urls as RJSFSchema).items as RJSFSchema
  render(<EditingForm schema={{ type: 'object', properties: { image: { title: 'Image', anyOf: [...items.anyOf!, { type: 'null' }], default: null } } }} initial={{ image: uploadedInput }} />)
  await userEvent.click(screen.getByRole('button', { name: 'Clear Image' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ image: null })
})

test('[SP-GEVANNI-88] an optional array with minItems starts without items and sends no value', async () => {
  const schema = { type: 'object', required: ['prompt'], properties: { prompt: { type: 'string', title: 'Prompt' }, images: { type: 'array', title: 'Images', minItems: 1, items: { type: 'object', title: 'ImageURL', properties: { image_url: { type: 'string', title: 'Image Url' } }, required: ['image_url'] } } } } as RJSFSchema
  render(<EditingForm schema={schema} initial={{ prompt: 'a photo' }} />)
  await openAdditionalSettings()
  expect(screen.getByRole('button', { name: 'Add Images' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Remove item 1' })).toBeNull()
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).images).toBeUndefined()
})

test('[SP-GEVANNI-88] an optional object stays null until selected even when its children have defaults and requirements', async () => {
  const schema: RJSFSchema = {
    type: 'object', required: ['prompt'],
    $defs: { Connection: { type: 'object', title: 'Connection', properties: { provider: { type: 'string', title: 'Provider', default: 's3' }, role: { type: 'string', title: 'Role' } }, required: ['role'] } },
    properties: { prompt: { type: 'string', title: 'Prompt' }, external: { title: 'External', anyOf: [{ $ref: '#/$defs/Connection' }, { type: 'null' }], default: null } },
  }
  render(<EditingForm schema={schema} />)
  await userEvent.type(screen.getByRole('textbox', { name: 'Prompt' }), 'A bird')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).external).toBeNull()
  await openAdditionalSettings()
  expect(screen.queryByRole('textbox', { name: 'Role' })).toBeNull()
  await userEvent.click(screen.getByRole('combobox', { name: 'External' }))
  await userEvent.click(await screen.findByRole('option', { name: 'Connection' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Role' }), 'example-role')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).external).toEqual({ provider: 's3', role: 'example-role' })
})

test('[SP-GEVANNI-162] a text field is multi-line only when its schema marks ui.field "textarea", whatever its name or declared length', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    caption: { type: 'string', title: 'Caption', ui: { field: 'textarea' } },
    system_instruction: { anyOf: [{ type: 'string' }, { type: 'null' }], default: null, title: 'System Instruction', ui: { field: 'textarea' } },
    prompt: { type: 'string', title: 'Prompt' },
    negative_prompt: { type: 'string', title: 'Negative Prompt' },
    style_instructions: { anyOf: [{ type: 'string', maxLength: 4000 }, { type: 'null' }], default: null, title: 'Style Instructions' },
    mode: { type: 'string', title: 'Mode', ui: { field: 'presets' } },
  } } as RJSFSchema} value={{}} onChange={vi.fn()} />)
  const tag = (name: string) => screen.getByRole('textbox', { name }).tagName
  expect(['Caption', 'System Instruction'].map(tag)).toEqual(['TEXTAREA', 'TEXTAREA'])
  expect(['Prompt', 'Negative Prompt', 'Style Instructions', 'Mode'].map(tag)).toEqual(['INPUT', 'INPUT', 'INPUT', 'INPUT'])
})

test('[SP-GEVANNI-162] a field of a list item is multi-line when its schema marks ui.field "textarea", and its other text fields are one line', () => {
  render(<EditingForm initial={{ turns: [{ speaker: 'Ana', caption: 'Hello' }] }} schema={{ type: 'object',
    $defs: { Turn: { type: 'object', title: 'Turn', required: ['speaker', 'caption'], properties: {
      speaker: { type: 'string', title: 'Speaker' },
      caption: { type: 'string', title: 'Caption', ui: { field: 'textarea' } },
    } } },
    properties: { turns: { type: 'array', title: 'Turns', items: { $ref: '#/$defs/Turn' } } },
  } as RJSFSchema} />)
  expect(screen.getByRole('textbox', { name: 'Caption' }).tagName).toBe('TEXTAREA')
  expect(screen.getByRole('textbox', { name: 'Speaker' }).tagName).toBe('INPUT')
})

test('[SP-GEVANNI-162] a field with choices keeps its select when its schema marks ui.field "textarea"', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    voice: { type: 'string', title: 'Voice', enum: ['Kore', 'Puck'], default: 'Kore', ui: { field: 'textarea' } },
    tone: { anyOf: [{ type: 'string', enum: ['calm', 'bright'] }, { type: 'null' }], default: null, title: 'Tone', ui: { field: 'textarea' } },
  } } as RJSFSchema} value={{}} onChange={vi.fn()} />)
  expect(screen.getByRole('combobox', { name: 'Voice' })).toBeTruthy()
  expect(screen.getByRole('combobox', { name: 'Tone' })).toBeTruthy()
  expect(screen.queryByRole('textbox')).toBeNull()
})

test('[SP-GEVANNI-88] [SP-GEVANNI-162] a multi-line field sends its text as typed, line breaks included, and null once cleared', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={{ type: 'object', properties: {
    style: { anyOf: [{ type: 'string' }, { type: 'null' }], default: null, title: 'Style', ui: { field: 'textarea' } },
  } } as RJSFSchema} />)
  const parameters = () => JSON.parse(screen.getByTestId('parameters').textContent!)
  const style = screen.getByRole('textbox', { name: 'Style' })
  expect(parameters()).toEqual({ style: null })
  await user.type(style, 'Warm{Enter}Slow')
  expect(parameters()).toEqual({ style: 'Warm\nSlow' })
  await user.clear(style)
  expect(parameters()).toEqual({ style: null })
})

// The fixtures are the REST API's schemas of two fal models, with `ui.important` on the fields that fal.ai's model
// pages show first (KB fal-playground-field-groups, SP-GEVANNI-161) and `ui.field: "textarea"` on their prompts
// (SP-GEVANNI-162), as the model definitions carry them.
const geminiTts = falGeminiTts as RJSFSchema
const minimax = falMinimax as RJSFSchema
// Whether the fields come in this order in the page, and stand before or inside the folded group as `shown` says.
function expectFields(titles: string[], shown: boolean) {
  const names = titles.map(fieldName)
  for (const [index, name] of names.entries()) {
    expect(folded(name), `${titles[index]} is ${shown ? 'shown' : 'folded'}`).toBe(!shown)
    expect(follows(name, additionalSettings()), `${titles[index]} is ${shown ? 'before' : 'inside'} Additional Settings`).toBe(shown)
    if (index > 0) expect(follows(names[index - 1], name), `${titles[index]} follows ${titles[index - 1]}`).toBe(true)
  }
}

test('[SP-GEVANNI-161] fal-ai/gemini-tts shows its required prompt and its important voice in schema order and folds the other seven fields', async () => {
  render(<EditingForm schema={geminiTts} />)
  expectFields(['Voice', 'Prompt'], true)
  expectFields(['Style Instructions', 'Language Code', 'Temperature', 'Output Format', 'Enable Safety Checker', 'Model', 'Speakers'], false)
  const trigger = additionalSettings()
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  expect(trigger.textContent).toContain('7 fields')
  expect(trigger.textContent).not.toMatch(/changed/)
  await userEvent.click(trigger)
  expect(trigger.getAttribute('aria-expanded')).toBe('true')
  for (const title of ['Style Instructions', 'Temperature', 'Speakers']) expect(folded(fieldName(title)), title).toBe(false)
  expect(screen.getByRole('spinbutton', { name: 'Temperature' })).toBeTruthy()
})

test('[SP-GEVANNI-161] minimax/h3-max/reference-to-video shows the twelve fields fal.ai shows first, in gevanni schema order, and folds the other five', () => {
  render(<EditingForm schema={minimax} />)
  expectFields(['Prompt', 'Duration', 'Resolution', 'Prompt Expansion Mode', 'Aspect Ratio', 'Reference Image Urls', 'Reference Video Urls', 'Reference Audio Urls', 'Image Url', 'End Image Url', 'Middle Image Url', 'Middle Frame Time'], true)
  expectFields(['Seed', 'Enable Safety Checker', 'Sync Mode', 'Target Audio Url', 'Reference Conditions'], false)
  expect(additionalSettings().textContent).toContain('5 fields')
})

test('[SP-GEVANNI-160] a field is shown first only by being required or marked important, never by its name', () => {
  render(<SchemaForm schema={{ type: 'object', required: ['text'], properties: {
    text: { type: 'string', title: 'Text' },
    image_size: { type: 'string', title: 'Image Size', enum: ['square', 'landscape'], default: 'square' },
    num_images: { type: 'integer', title: 'Num Images', default: 1 },
    duration: { type: 'number', title: 'Duration', default: 5 },
    style: { type: 'string', title: 'Style', ui: { important: false } },
    voice: { type: 'string', title: 'Voice', ui: { important: true } },
  } } as RJSFSchema} value={{}} onChange={vi.fn()} />)
  expectFields(['Text', 'Voice'], true)
  expectFields(['Image Size', 'Num Images', 'Duration', 'Style'], false)
  expect(additionalSettings().textContent).toContain('4 fields')
})

test('[SP-GEVANNI-161] a schema whose every field is shown first has no Additional Settings, and one other field is folded', () => {
  const { unmount } = render(<SchemaForm schema={{ type: 'object', required: ['prompt'], properties: {
    prompt: { type: 'string', title: 'Prompt' },
    voice: { type: 'string', title: 'Voice', ui: { important: true } },
  } } as RJSFSchema} value={{}} onChange={vi.fn()} />)
  expect(screen.queryByRole('button', { name: /Additional Settings/ })).toBeNull()
  expect(screen.queryByText('Additional Settings')).toBeNull()
  for (const title of ['Prompt', 'Voice']) expect(folded(fieldName(title)), title).toBe(false)
  unmount()
  render(<SchemaForm schema={{ type: 'object', required: ['prompt'], properties: {
    prompt: { type: 'string', title: 'Prompt' },
    seed: { anyOf: [{ type: 'integer' }, { type: 'null' }], default: null, title: 'Seed' },
  } } as RJSFSchema} value={{}} onChange={vi.fn()} />)
  expectFields(['Seed'], false)
  expect(additionalSettings().getAttribute('aria-expanded')).toBe('false')
  expect(additionalSettings().textContent).toContain('1 field')
  expect(additionalSettings().textContent).not.toContain('1 fields')
})

test('[SP-GEVANNI-161] the heading counts the folded fields changed from their defaults, through edits and back to the defaults', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={geminiTts} initial={{ prompt: 'Hello' }} />)
  const trigger = additionalSettings()
  await user.click(trigger)
  const temperature = screen.getByRole('spinbutton', { name: 'Temperature' })
  await user.clear(temperature)
  await user.type(temperature, '0.5')
  expect(trigger.textContent).toContain('1 changed')
  await user.click(screen.getByRole('checkbox', { name: 'Enable Safety Checker' }))
  expect(trigger.textContent).toContain('2 changed')
  await user.type(screen.getByRole('textbox', { name: 'Style Instructions' }), 'Warm')
  expect(trigger.textContent).toContain('3 changed')
  await user.clear(temperature)
  await user.type(temperature, '1')
  expect(trigger.textContent).toContain('2 changed')
  await user.click(screen.getByRole('checkbox', { name: 'Enable Safety Checker' }))
  await user.clear(screen.getByRole('textbox', { name: 'Style Instructions' }))
  expect(trigger.textContent).not.toMatch(/changed/)
  // Fields shown first are not counted.
  await user.type(screen.getByRole('textbox', { name: 'Prompt' }), '!')
  expect(trigger.textContent).not.toMatch(/changed/)
  expect(trigger.textContent).toContain('7 fields')
})

test('[SP-GEVANNI-161] a form restored from a job counts its changed folded fields before Additional Settings is opened', () => {
  render(<EditingForm schema={geminiTts} initial={{ prompt: 'Hello', voice: 'Puck', temperature: 0.3, output_format: 'wav', model: 'gemini-2.5-flash-tts' }} />)
  const trigger = additionalSettings()
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  expect(trigger.textContent).toContain('2 changed')
})

test('[SP-GEVANNI-88] [SP-GEVANNI-98] [SP-GEVANNI-161] folding and opening Additional Settings keeps the defaults, the set values and the input descriptors', async () => {
  const initial = { prompt: 'A bird', duration: 8, seed: 42, target_audio_url: uploadedInput, image_url: uploadedInput }
  render(<EditingForm schema={minimax} initial={initial} />)
  const before = screen.getByTestId('parameters').textContent!
  expect(JSON.parse(before)).toMatchObject({ ...initial, resolution: '768P', enable_safety_checker: true, sync_mode: false, prompt_expansion_mode: 'balanced', aspect_ratio: 'adaptive' })
  const trigger = additionalSettings()
  await userEvent.click(trigger)
  expect(screen.getByTestId('parameters').textContent).toBe(before)
  expect(within(screen.getByRole('group', { name: 'Target Audio Url' })).getByText(uploadedInput.filename)).toBeTruthy()
  await userEvent.type(screen.getByRole('spinbutton', { name: 'Seed' }), '7')
  await userEvent.click(trigger)
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  await userEvent.click(trigger)
  await userEvent.click(trigger)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ ...JSON.parse(before), seed: 427 })
})

test('[SP-GEVANNI-88] [SP-GEVANNI-161] a validation failure of a folded field opens Additional Settings and shows at the field', () => {
  const errors: ErrorSchema = { temperature: {} }
  errors.temperature!.__errors = ['Input should be less than or equal to 2']
  const { rerender } = render(<SchemaForm schema={geminiTts} value={{ prompt: 'Hello', temperature: 3 }} onChange={vi.fn()} />)
  expect(additionalSettings().getAttribute('aria-expanded')).toBe('false')
  rerender(<SchemaForm schema={geminiTts} value={{ prompt: 'Hello', temperature: 3 }} onChange={vi.fn()} errors={errors} />)
  expect(additionalSettings().getAttribute('aria-expanded')).toBe('true')
  const message = screen.getByText('Input should be less than or equal to 2')
  expect(folded(message)).toBe(false)
  expect(message.closest('.schema-field')?.contains(screen.getByRole('spinbutton', { name: 'Temperature' }))).toBe(true)
})

test('[SP-GEVANNI-88] [SP-GEVANNI-161] a validation failure of a field shown first leaves Additional Settings folded', () => {
  const errors: ErrorSchema = { prompt: {} }
  errors.prompt!.__errors = ['Field required']
  render(<SchemaForm schema={geminiTts} value={{}} onChange={vi.fn()} errors={errors} />)
  expect(additionalSettings().getAttribute('aria-expanded')).toBe('false')
  expect(folded(screen.getByText('Field required'))).toBe(false)
})

test('[SP-GEVANNI-161] a schema with neither required nor important fields shows every field without Additional Settings', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    prompt: { type: 'string', title: 'Prompt' },
    seed: { anyOf: [{ type: 'integer' }, { type: 'null' }], default: null, title: 'Seed' },
    sync_mode: { type: 'boolean', default: false, title: 'Sync Mode' },
  } } as RJSFSchema} value={{}} onChange={vi.fn()} />)
  expect(screen.queryByRole('button', { name: /Additional Settings/ })).toBeNull()
  for (const title of ['Prompt', 'Seed', 'Sync Mode']) expect(folded(fieldName(title)), title).toBe(false)
  expect(follows(fieldName('Prompt'), fieldName('Seed')) && follows(fieldName('Seed'), fieldName('Sync Mode'))).toBe(true)
})

test('[SP-GEVANNI-89] an uploaded input shows its file name and MIME type, with its digest shortened, and keeps the descriptor as its value', () => {
  render(<EditingForm schema={{ type: 'object', properties: { image_url: storedInput('Image') } }} initial={{ image_url: uploadedInput }} />)
  const input = screen.getByRole('group', { name: 'Image' })
  expect(within(input).getByText('reference.png')).toBeTruthy()
  expect(within(input).getByText('image/png')).toBeTruthy()
  expect(screen.queryByDisplayValue(uploadedInput.digest)).toBeNull()
  expect(screen.queryByText(uploadedInput.digest)).toBeNull()
  expect(within(input).getByTitle(uploadedInput.digest).textContent).toBe(`${uploadedInput.digest.slice(0, 15)}…`)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).image_url).toEqual(uploadedInput)
})

test('[SP-GEVANNI-89] an uploaded input in a list goes by the list’s title and its place, not by an internal name', () => {
  const second = { digest: `sha256:${'b'.repeat(64)}`, filename: 'second.jpg', mime_type: 'image/jpeg' }
  render(<EditingForm schema={{ type: 'object', required: ['image_urls'], properties: { image_urls: (falEdit as RJSFSchema).properties!.image_urls } }} initial={{ image_urls: [uploadedInput, second] }} />)
  expect(within(screen.getByRole('group', { name: 'Image Urls 1' })).getByText('reference.png')).toBeTruthy()
  expect(within(screen.getByRole('group', { name: 'Image Urls 2' })).getByText('second.jpg')).toBeTruthy()
  expect(screen.queryByText(/^(image_urls|Image Urls)-\d$/)).toBeNull()
  expect(screen.queryByLabelText(/(image_urls|Image Urls)-\d/)).toBeNull()
  expect(screen.getByLabelText('Replace file for Image Urls 2')).toBeTruthy()
})

test('[SP-GEVANNI-89] an image chosen and uploaded shows as a small picture the browser makes from the file, with no other request to the service', async () => {
  const api = vi.fn(async (_url: string, _init?: RequestInit) => json({ input: uploadedInput, size_bytes: 5 }, 201))
  vi.stubGlobal('fetch', api)
  const objectUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:chosen')
  try {
    render(<EditingForm schema={{ type: 'object', properties: { image_url: storedInput('Image') } }} />)
    const file = new File(['image'], 'reference.png', { type: 'image/png' })
    await userEvent.upload(screen.getByLabelText('Upload file for Image'), file)
    const input = await screen.findByRole('group', { name: 'Image' })
    expect(within(input).getByText('reference.png')).toBeTruthy()
    await waitFor(() => expect(input.querySelector('img')?.getAttribute('src')).toBe('blob:chosen'))
    expect(objectUrl).toHaveBeenCalledWith(file)
    expect(api.mock.calls.map(([url]) => url)).toEqual(['/api/uploads'])
  } finally { objectUrl.mockRestore(); vi.unstubAllGlobals() }
})
