import { act, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { SchemaForm } from './SchemaForm'
import falImage from './fixtures/fal-image.json'
import openaiDecisions from './fixtures/openai-decisions.json'
import nullableParameters from './fixtures/nullable-parameters.json'
import falEdit from './fixtures/fal-edit.json'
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

test('[SP-GEVANNI-88] every field shows its description under its name, whatever control it uses', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    prompt: { type: 'string', title: 'Prompt', description: 'What to draw.' },
    resolution: { type: 'string', title: 'Resolution', enum: ['480P', '768P'], default: '768P', description: 'The output height.' },
    safety: { type: 'boolean', title: 'Enable Safety Checker', default: true, description: 'Checks the output.' },
    audio: storedInput('Target Audio', { default: null, anyOf: [...storedInputOptions, { type: 'null' }], description: 'An audio clip to keep.' }),
    references: { type: 'array', title: 'Reference Images', items: { anyOf: storedInputOptions }, description: 'Images to refer to.' },
  } }} value={{}} onChange={vi.fn()} />)
  for (const [name, description] of [
    ['Prompt', 'What to draw.'],
    ['Resolution', 'The output height.'],
    ['Enable Safety Checker', 'Checks the output.'],
    ['Target Audio', 'An audio clip to keep.'],
    ['Reference Images', 'Images to refer to.'],
  ]) {
    expect(follows(screen.getByText(name), screen.getByText(description)), `${description} follows ${name}`).toBe(true)
  }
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

test('[SP-GEVANNI-88] nullable questions stay null until an item is added and return to null after its removal', async () => {
  render(<EditingForm schema={openaiDecisions as RJSFSchema} />)
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions).toBeNull()
  await userEvent.click(screen.getByRole('button', { name: 'Add Questions' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions).toHaveLength(1)
  expect(screen.getByRole('combobox', { name: 'questions-0 format' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'Remove item 1' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).questions).toBeNull()
})

test('[SP-GEVANNI-88] fal image presets switch to width and height with the server schema defaults and bounds', async () => {
  render(<EditingForm schema={falImage as RJSFSchema} />)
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
  expect(message.closest('.schema-field')?.querySelector('input')).toBe(screen.getByRole('textbox', { name: 'Image' }))
})

test('[SP-GEVANNI-89] clearing a nullable input descriptor returns null', async () => {
  const items = ((falEdit as RJSFSchema).properties!.image_urls as RJSFSchema).items as RJSFSchema
  render(<EditingForm schema={{ type: 'object', properties: { image: { title: 'Image', anyOf: [...items.anyOf!, { type: 'null' }], default: null } } }} initial={{ image: uploadedInput }} />)
  await userEvent.clear(screen.getByRole('textbox', { name: 'Image' }))
  expect(JSON.parse(screen.getByTestId('parameters').textContent!)).toEqual({ image: null })
})

test('[SP-GEVANNI-88] an optional array with minItems starts without items and sends no value', async () => {
  const schema = { type: 'object', required: ['prompt'], properties: { prompt: { type: 'string', title: 'Prompt' }, images: { type: 'array', title: 'Images', minItems: 1, items: { type: 'object', title: 'ImageURL', properties: { image_url: { type: 'string', title: 'Image Url' } }, required: ['image_url'] } } } } as RJSFSchema
  render(<EditingForm schema={schema} initial={{ prompt: 'a photo' }} />)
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
  expect(screen.queryByRole('textbox', { name: 'Role' })).toBeNull()
  await userEvent.click(screen.getByRole('combobox', { name: 'External' }))
  await userEvent.click(await screen.findByRole('option', { name: 'Connection' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Role' }), 'example-role')
  expect(JSON.parse(screen.getByTestId('parameters').textContent!).external).toEqual({ provider: 's3', role: 'example-role' })
})

test('[SP-GEVANNI-88] long text fields are multi-line by their declared length or their exact name, and other text fields are one line', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    prompt: { type: 'string', title: 'Prompt' },
    system_instruction: { anyOf: [{ type: 'string' }, { type: 'null' }], default: null, title: 'System Instruction' },
    caption: { type: 'string', maxLength: 2000, title: 'Caption' },
    prompt_expansion_mode: { type: 'string', default: 'balanced', title: 'Prompt Expansion Mode' },
    style_instructions_short: { type: 'string', maxLength: 80, title: 'Style Note' },
    video_profile: { type: 'string', title: 'Video Profile' },
  } }} value={{}} onChange={vi.fn()} />)
  const tag = (name: string) => screen.getByRole('textbox', { name }).tagName
  expect(['Prompt', 'System Instruction', 'Caption'].map(tag)).toEqual(['TEXTAREA', 'TEXTAREA', 'TEXTAREA'])
  expect(['Prompt Expansion Mode', 'Style Note', 'Video Profile'].map(tag)).toEqual(['INPUT', 'INPUT', 'INPUT'])
})
