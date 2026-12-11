import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { editModelPath, imageModel, imageModelPath, json, mockApi, renderAt, trial, uploadedInput } from './testApi'
import type { Job } from './types'
import falImage from './fixtures/fal-image.json'
import nullableParameters from './fixtures/nullable-parameters.json'

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

// The job as a person writes it in a job JSON file: every parameter the form shows with its schema default included.
function written(job: Job): Job {
  const parameters = { ...job.parameters }
  for (const [key, field] of Object.entries(falImage.properties) as [string, { default?: unknown }][]) if (!(key in parameters) && 'default' in field) parameters[key] = field.default
  return { ...job, parameters }
}
// The body of the form's request to the REST API's validation, and of its submission.
function sent(api: ReturnType<typeof mockApi>) {
  const body = (call: unknown[] | undefined) => JSON.parse(String((call?.[1] as RequestInit | undefined)?.body))
  return {
    validated: body(api.mock.calls.find(([url]) => String(url).endsWith('/jobs/validate'))),
    submitted: body(api.mock.calls.find(([url, init]) => String(url) === '/api/providers/fal/jobs' && init?.method === 'POST')),
  }
}
const generate = () => screen.getByRole('button', { name: 'Generate' }) as HTMLButtonElement
const valueOf = (element: HTMLElement) => (element as HTMLInputElement).value
// The values a varied field with choices shows, in order: each value's select reads its choice, and a value that keeps
// the job's value reads so.
const choicesShown = (group: HTMLElement) => within(group).getAllByRole('listitem').map(item => within(item).queryByRole('combobox')?.textContent ?? (within(item).queryByText('Job’s value') ? 'job' : null))
// Chooses an option in the select a varied field's value is chosen in.
async function choose(group: HTMLElement, name: string, option: string) {
  await act(async () => { fireEvent.click(within(group).getByRole('combobox', { name })) })
  const item = await screen.findByRole('option', { name: option })
  await act(async () => { fireEvent.pointerDown(item, { pointerType: 'mouse' }); fireEvent.click(item) })
}
// The names of a select's options, read from the select opened and closed again.
async function optionsOf(select: HTMLElement) {
  await act(async () => { fireEvent.click(select) })
  const names = screen.getAllByRole('option').map(option => option.textContent)
  await act(async () => { fireEvent.keyDown(select, { key: 'Escape' }) })
  return names
}
// Groups a varied field's values with another field's into one table, from the field's Group with… menu.
async function groupWith(values: HTMLElement, other: string) {
  await act(async () => { fireEvent.click(within(values).getByRole('button', { name: 'Group with…' })) })
  await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: other })) })
}

test('[SP-GEVANNI-166] the form has no field to write the matrix as JSON, and every parameter, folded ones included, has its Vary switch', async () => {
  mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  expect(screen.queryByRole('textbox', { name: /matrix/i })).toBeNull()
  expect(screen.queryByText(/JSON/, { selector: 'label' })).toBeNull()
  await user.click(screen.getByRole('button', { name: /^Additional Settings/ }))
  const switches = screen.getAllByRole('button', { name: /^Vary / }).map(button => button.getAttribute('aria-label'))
  expect(switches).toEqual(Object.values(falImage.properties).map(field => `Vary ${field.title}`))
  expect(screen.getAllByRole('button', { name: /^Vary / }).every(button => button.getAttribute('aria-pressed') === 'false')).toBe(true)
})

test('[SP-GEVANNI-166] [SP-GEVANNI-44] [SP-GEVANNI-88] fields varied in the form are sent as one axis each, with a value list, a list of choices that holds one choice twice, and the job’s value, as the same job the matrix written in JSON makes', async () => {
  const api = mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  expect(screen.getByText('1 task')).toBeTruthy()

  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  expect(screen.getByRole('button', { name: 'Vary Prompt' }).getAttribute('aria-pressed')).toBe('true')
  const prompts = screen.getByRole('group', { name: 'Prompt values' })
  expect(valueOf(within(prompts).getByRole('textbox', { name: 'Prompt value 1' }))).toBe('Bird')
  await user.click(within(prompts).getByRole('button', { name: 'Add value' }))
  const second = within(prompts).getByRole('textbox', { name: 'Prompt value 2' })
  await user.clear(second)
  await user.type(second, 'Heron')
  await user.click(within(prompts).getByRole('button', { name: 'Add job’s value' }))
  expect(within(prompts).getByText('Job’s value')).toBeTruthy()
  expect(screen.getByText('3 tasks')).toBeTruthy()

  // A field with choices takes a list of values too, each chosen in a select of the choices, so that a choice can come
  // more than once and in any order. Output Format is folded under Additional Settings.
  await user.click(screen.getByRole('button', { name: /^Additional Settings/ }))
  await user.click(screen.getByRole('button', { name: 'Vary Output Format' }))
  const formats = screen.getByRole('group', { name: 'Output Format values' })
  expect(within(formats).queryAllByRole('checkbox')).toEqual([])
  expect(choicesShown(formats)).toEqual(['png'])
  await user.click(within(formats).getByRole('button', { name: 'Add value' }))
  await user.click(within(formats).getByRole('button', { name: 'Add value' }))
  expect(choicesShown(formats)).toEqual(['png', 'png', 'png'])
  await choose(formats, 'Output Format value 2', 'webp')
  expect(choicesShown(formats)).toEqual(['png', 'webp', 'png'])
  expect(screen.getByText('3 × 3 = 9 tasks')).toBeTruthy()
  expect(generate().getAttribute('aria-describedby')).toBe(screen.getByText('3 × 3 = 9 tasks').id)

  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  const job = written({ app_id: imageModel, parameters: { prompt: 'Bird' }, iterations: 1, max_concurrency: 8, matrix_axes: { mode: 'cartesian', axes: [
    { field: 'prompt', values: ['Bird', 'Heron', null] },
    { field: 'output_format', values: ['png', 'webp', 'png'] },
  ] } })
  expect(sent(api)).toEqual({ validated: job, submitted: job })
})

test('[SP-GEVANNI-166] [SP-GEVANNI-44] a field with choices, or of true and false, without a value starts with one value to choose, which keeps the job from being sent until it is chosen, and takes each value in its own select, a choice as often as wanted', async () => {
  const api = mockApi([], url => url.includes('/schema?') ? json(nullableParameters) : undefined)
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.click(screen.getByRole('button', { name: 'Vary Aspect Ratio' }))
  const ratios = screen.getByRole('group', { name: 'Aspect Ratio values' })
  expect(within(ratios).getByRole('combobox', { name: 'Aspect Ratio value 1' }).textContent).toBe('Choose…')
  expect(within(ratios).getByText('Choose a value, or remove it.')).toBeTruthy()
  expect(generate().disabled).toBe(true)
  await choose(ratios, 'Aspect Ratio value 1', '16:9')
  expect(within(ratios).queryByText('Choose a value, or remove it.')).toBeNull()
  await user.click(within(ratios).getByRole('button', { name: 'Add value' }))
  await user.click(within(ratios).getByRole('button', { name: 'Add value' }))
  await choose(ratios, 'Aspect Ratio value 3', '1:1')
  expect(choicesShown(ratios)).toEqual(['16:9', '16:9', '1:1'])

  await user.click(screen.getByRole('button', { name: 'Vary Use Cache' }))
  const caches = screen.getByRole('group', { name: 'Use Cache values' })
  expect(generate().disabled).toBe(true)
  await choose(caches, 'Use Cache value 1', 'true')
  await user.click(within(caches).getByRole('button', { name: 'Add value' }))
  expect(choicesShown(caches)).toEqual(['true', 'true'])
  expect(screen.getByText('3 × 2 = 6 tasks')).toBeTruthy()

  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  const { validated, submitted } = sent(api)
  expect(submitted.matrix_axes).toEqual({ mode: 'cartesian', axes: [{ field: 'aspect_ratio', values: ['16:9', '16:9', '1:1'] }, { field: 'use_cache', values: [true, true] }] })
  expect(validated).toEqual(submitted)
})

test('[SP-GEVANNI-166] two varied fields grouped in the form become one table whose rows are the value sets, sent as one axis of fields and value sets', async () => {
  const api = mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  await user.click(within(screen.getByRole('group', { name: 'Prompt values' })).getByRole('button', { name: 'Add value' }))
  const heron = screen.getByRole('textbox', { name: 'Prompt value 2' })
  await user.clear(heron)
  await user.type(heron, 'Heron')
  await user.click(screen.getByRole('button', { name: /^Additional Settings/ }))
  await user.click(screen.getByRole('button', { name: 'Vary Num Images' }))
  const counts = screen.getByRole('group', { name: 'Num Images values' })
  expect(valueOf(within(counts).getByRole('spinbutton', { name: 'Num Images value 1' }))).toBe('1')
  await user.click(within(counts).getByRole('button', { name: 'Add value' }))
  const two = within(counts).getByRole('spinbutton', { name: 'Num Images value 2' })
  await user.clear(two)
  await user.type(two, '2')
  expect(screen.getByText('2 × 2 = 4 tasks')).toBeTruthy()

  await groupWith(screen.getByRole('group', { name: 'Prompt values' }), 'Num Images')
  expect(screen.queryByRole('group', { name: 'Prompt values' })).toBeNull()
  const block = screen.getByRole('group', { name: 'Prompt, Num Images values' })
  const table = within(block).getByRole('table', { name: 'Prompt, Num Images values' })
  expect(within(table).getAllByRole('columnheader').map(cell => cell.textContent)).toEqual(['#', 'Prompt', 'Num Images'])
  expect(valueOf(within(table).getByRole('textbox', { name: 'Prompt in row 2' }))).toBe('Heron')
  expect(valueOf(within(table).getByRole('spinbutton', { name: 'Num Images in row 2' }))).toBe('2')
  expect(screen.getByText('Varied with Prompt in the table above.')).toBeTruthy()
  expect(screen.getByText('2 tasks')).toBeTruthy()

  await user.click(within(block).getByRole('button', { name: 'Add row' }))
  const egret = within(table).getByRole('textbox', { name: 'Prompt in row 3' })
  await user.clear(egret)
  await user.type(egret, 'Egret')
  await user.click(within(table).getByRole('button', { name: 'Use job’s value for Num Images in row 3' }))
  expect(within(within(table).getAllByRole('row')[3]).getByText('Job’s value')).toBeTruthy()
  expect(screen.getByText('3 tasks')).toBeTruthy()

  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  const job = written({ app_id: imageModel, parameters: { prompt: 'Bird' }, iterations: 1, max_concurrency: 8, matrix_axes: { mode: 'cartesian', axes: [
    { fields: ['prompt', 'num_images'], value_set: [['Bird', 1], ['Heron', 2], ['Egret', null]] },
  ] } })
  expect(sent(api)).toEqual({ validated: job, submitted: job })
})

test('[SP-GEVANNI-166] [SP-GEVANNI-88] a field of several types names its types in each value of its list and in each cell of its table as the field names them outside, and a cell names its type select for assistive technology alone, under the column that names the field', async () => {
  mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.click(screen.getByRole('button', { name: /^Additional Settings/ }))
  // Image Size is a preset name or a width and height. Outside, its type select names the first type after the field.
  const outside = screen.getByRole('combobox', { name: 'Image Size format' })
  const types = await optionsOf(outside)
  expect(types).toEqual(['Image Size option 1', 'ImageSize'])
  expect(outside.textContent).toBe('Image Size option 1')

  await user.click(screen.getByRole('button', { name: 'Vary Image Size' }))
  const listed = within(screen.getByRole('group', { name: 'Image Size values' })).getByRole('combobox', { name: 'Image Size value 1 format' })
  expect(listed.textContent).toBe('Image Size option 1')
  expect(await optionsOf(listed)).toEqual(types)

  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  await groupWith(screen.getByRole('group', { name: 'Prompt values' }), 'Image Size')
  const table = screen.getByRole('table')
  const cell = () => within(table).getByRole('combobox', { name: 'Image Size in row 1 format' })
  expect(cell().textContent).toBe('Image Size option 1')
  expect(await optionsOf(cell())).toEqual(types)
  expect(within(cell().closest('td')!).getAllByRole('combobox')[1].textContent).toBe('square_hd')
  // The column's header names the field; the cell's name, which says the row, is for assistive technology alone.
  expect(document.querySelector(`label[for="${CSS.escape(cell().id)}"]`)!.classList.contains('sr-only')).toBe(true)
  await choose(table, 'Image Size in row 1 format', 'ImageSize')
  expect(cell().textContent).toBe('ImageSize')
})

test('[SP-GEVANNI-166] ungrouping a table gives each field its own axis again, with the table’s column as its values', async () => {
  const stored = trial('stored')
  stored.job = written({ app_id: imageModel, parameters: { prompt: 'Bird' }, iterations: 1, max_concurrency: 8, matrix_axes: { mode: 'cartesian', axes: [
    { fields: ['prompt', 'num_images'], value_set: [['Bird', 1], ['Heron', 2]] },
  ] } })
  const api = mockApi([stored])
  const user = userEvent.setup()
  renderAt('/jobs/stored')
  const block = await screen.findByRole('group', { name: 'Prompt, Num Images values' })
  await user.click(within(block).getByRole('button', { name: 'Ungroup' }))
  expect(screen.queryByRole('table')).toBeNull()
  expect(within(screen.getByRole('group', { name: 'Prompt values' })).getAllByRole('textbox').map(valueOf)).toEqual(['Bird', 'Heron'])
  expect(screen.getByText('2 × 2 = 4 tasks')).toBeTruthy()
  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  expect(sent(api).submitted.matrix_axes).toEqual({ mode: 'cartesian', axes: [{ field: 'prompt', values: ['Bird', 'Heron'] }, { field: 'num_images', values: [1, 2] }] })
})

test('[SP-GEVANNI-166] [SP-GEVANNI-92] [SP-GEVANNI-128] a job with a matrix, a table and a choice that comes twice included, put back into the form shows the same matrix in the same order, and exports and sends it unchanged', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const stored = trial('stored')
  stored.job = written({ app_id: imageModel, parameters: { prompt: 'Bird', num_images: 1 }, iterations: 1, max_concurrency: 8, matrix_axes: { mode: 'cartesian', axes: [
    { field: 'output_format', values: ['webp', 'png', 'webp', null] },
    { fields: ['prompt', 'num_images'], value_set: [['Bird', 2], [null, 3], ['Egret', null]] },
  ] } })
  const original = structuredClone(stored.job)
  const api = mockApi([stored])
  const user = userEvent.setup()
  renderAt('/jobs/stored')
  const table = await screen.findByRole('table', { name: 'Prompt, Num Images values' })
  const rows = within(table).getAllByRole('row').slice(1)
  expect(rows.map(row => within(row).queryAllByRole('textbox').map(valueOf).concat(within(row).queryAllByRole('spinbutton').map(valueOf), within(row).queryAllByText('Job’s value').map(() => 'job')))).toEqual([
    ['Bird', '2'], ['3', 'job'], ['Egret', 'job'],
  ])
  expect(screen.getByRole('button', { name: 'Vary Output Format' }).getAttribute('aria-pressed')).toBe('true')
  expect(choicesShown(screen.getByRole('group', { name: 'Output Format values' }))).toEqual(['webp', 'png', 'webp', 'job'])
  expect(screen.getByText('4 × 3 = 12 tasks')).toBeTruthy()

  await user.click(within(screen.getByRole('form', { name: 'Job editor' })).getByRole('button', { name: 'Export form JSON' }))
  expect(JSON.parse(await blobs[0].text())).toEqual(original)
  await user.click(generate())
  await waitFor(() => expect(window.location.pathname).toBe('/jobs/submitted'))
  expect(sent(api)).toEqual({ validated: original, submitted: original })
})

test('[SP-GEVANNI-166] [SP-GEVANNI-44] a field with choices takes each cell of its table in a select of its choices, and a row added to an empty table or a cell taken back from the job’s value waits to be chosen, in the table and in the list ungrouping gives, keeping the job from being sent until it is chosen', async () => {
  const api = mockApi([], url => url.includes('/schema?') ? json(nullableParameters) : undefined)
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  await user.click(screen.getByRole('button', { name: 'Vary Aspect Ratio' }))
  await choose(screen.getByRole('group', { name: 'Aspect Ratio values' }), 'Aspect Ratio value 1', '16:9')
  await groupWith(screen.getByRole('group', { name: 'Prompt values' }), 'Aspect Ratio')
  const block = screen.getByRole('group', { name: 'Prompt, Aspect Ratio values' })
  const table = within(block).getByRole('table', { name: 'Prompt, Aspect Ratio values' })
  const cell = () => within(table).getByRole('combobox', { name: 'Aspect Ratio in row 1' })
  expect(cell().textContent).toBe('16:9')

  // A row added to a table without rows starts from each field's job's value. Aspect Ratio has none, so it waits.
  await user.click(within(table).getByRole('button', { name: 'Remove row 1' }))
  await user.click(within(block).getByRole('button', { name: 'Add row' }))
  expect(valueOf(within(table).getByRole('textbox', { name: 'Prompt in row 1' }))).toBe('Bird')
  expect(cell().textContent).toBe('Choose…')
  expect(within(table).getByText('Choose a value, or remove it.')).toBeTruthy()
  expect(generate().disabled).toBe(true)
  await choose(table, 'Aspect Ratio in row 1', '1:1')
  expect(within(table).queryByText('Choose a value, or remove it.')).toBeNull()
  expect(generate().disabled).toBe(false)

  // A cell taken back from the job's value starts from the job's value again, which Aspect Ratio lacks.
  await user.click(within(table).getByRole('button', { name: 'Use job’s value for Aspect Ratio in row 1' }))
  expect(within(table).getByText('Job’s value')).toBeTruthy()
  await user.click(within(table).getByRole('button', { name: 'Use job’s value for Aspect Ratio in row 1' }))
  expect(cell().textContent).toBe('Choose…')
  expect(within(table).getByText('Choose a value, or remove it.')).toBeTruthy()
  expect(generate().disabled).toBe(true)

  await user.click(within(block).getByRole('button', { name: 'Ungroup' }))
  const ratios = screen.getByRole('group', { name: 'Aspect Ratio values' })
  expect(within(ratios).getByRole('combobox', { name: 'Aspect Ratio value 1' }).textContent).toBe('Choose…')
  expect(within(ratios).getByText('Choose a value, or remove it.')).toBeTruthy()
  expect(generate().disabled).toBe(true)
  await choose(ratios, 'Aspect Ratio value 1', '16:9')
  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  expect(sent(api).submitted.matrix_axes).toEqual({ mode: 'cartesian', axes: [{ field: 'prompt', values: ['Bird'] }, { field: 'aspect_ratio', values: ['16:9'] }] })
})

test('[SP-GEVANNI-166] [SP-GEVANNI-128] a job whose matrix holds a value other than a field’s choices, put back into the form, shows that value waiting to be chosen in the list and in the table, a field of true and false included, a new value copies the last chosen one, and the job is not sent until each is chosen', async () => {
  const stored = trial('stored')
  stored.job = { app_id: imageModel, parameters: { prompt: 'Bird' }, iterations: 1, max_concurrency: 8, matrix_axes: { mode: 'cartesian', axes: [
    { field: 'aspect_ratio', values: ['1:1', '4:3', null] },
    { fields: ['prompt', 'use_cache'], value_set: [['Bird', 'yes'], ['Heron', true]] },
  ] } }
  const api = mockApi([stored], url => url.includes('/schema?') ? json(nullableParameters) : undefined)
  const user = userEvent.setup()
  renderAt('/jobs/stored')
  const table = await screen.findByRole('table', { name: 'Prompt, Use Cache values' })
  const ratios = screen.getByRole('group', { name: 'Aspect Ratio values' })
  expect(choicesShown(ratios)).toEqual(['1:1', 'Choose…', 'job'])
  expect(within(ratios).getAllByText('Choose a value, or remove it.')).toHaveLength(1)
  await user.click(within(ratios).getByRole('button', { name: 'Add value' }))
  expect(choicesShown(ratios)).toEqual(['1:1', 'Choose…', 'job', '1:1'])
  expect(within(table).getByRole('combobox', { name: 'Use Cache in row 1' }).textContent).toBe('Choose…')
  expect(within(table).getByRole('combobox', { name: 'Use Cache in row 2' }).textContent).toBe('true')
  expect(within(table).getAllByText('Choose a value, or remove it.')).toHaveLength(1)
  const editor = screen.getByRole('form', { name: 'Job editor' })
  expect((within(editor).getByRole('button', { name: 'Export form JSON' }) as HTMLButtonElement).disabled).toBe(true)
  expect(generate().disabled).toBe(true)

  await choose(ratios, 'Aspect Ratio value 2', '16:9')
  expect(generate().disabled).toBe(true)
  await choose(table, 'Use Cache in row 1', 'false')
  expect(generate().disabled).toBe(false)
  await user.click(generate())
  await waitFor(() => expect(window.location.pathname).toBe('/jobs/submitted'))
  expect(sent(api).submitted.matrix_axes).toEqual({ mode: 'cartesian', axes: [
    { field: 'aspect_ratio', values: ['1:1', '16:9', null, '1:1'] },
    { fields: ['prompt', 'use_cache'], value_set: [['Bird', false], ['Heron', true]] },
  ] })
})

test('[SP-GEVANNI-166] a varied value left empty keeps the job from being sent or exported until it is filled in', async () => {
  const api = mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.click(screen.getByRole('button', { name: /^Additional Settings/ }))
  // Seed is not set, so the first value waits to be entered.
  await user.click(screen.getByRole('button', { name: 'Vary Seed' }))
  const seeds = screen.getByRole('group', { name: 'Seed values' })
  expect(valueOf(within(seeds).getByRole('spinbutton', { name: 'Seed value 1' }))).toBe('')
  expect(within(seeds).getByText('Enter a value, or remove it.')).toBeTruthy()
  expect(generate().disabled).toBe(true)
  expect((screen.getByRole('button', { name: 'Export form JSON' }) as HTMLButtonElement).disabled).toBe(true)
  await user.type(within(seeds).getByRole('spinbutton', { name: 'Seed value 1' }), '7')
  expect(generate().disabled).toBe(false)
  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  // The job keeps Seed in its parameters, as a matrix's fields must be, at the value the form had for it.
  const { submitted } = sent(api)
  expect(submitted.parameters.seed).toBeNull()
  expect(submitted.matrix_axes).toEqual({ mode: 'cartesian', axes: [{ field: 'seed', values: [7] }] })
})

test('[SP-GEVANNI-166] turning Vary off takes the field out of the matrix and gives it back its single value', async () => {
  const api = mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  await user.click(within(screen.getByRole('group', { name: 'Prompt values' })).getByRole('button', { name: 'Add value' }))
  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  expect(screen.queryByRole('group', { name: 'Prompt values' })).toBeNull()
  expect(valueOf(screen.getByRole('textbox', { name: /^Prompt/ }))).toBe('Bird')
  expect(screen.getByText('1 task')).toBeTruthy()
  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  expect(sent(api).submitted).not.toHaveProperty('matrix_axes')
})

// What Iterations says while the form has a matrix, whose job the service runs once for each combination.
const iterationsNote = 'A job with a matrix makes one task for each combination and does not use Iterations.'

test('[SP-GEVANNI-42] [SP-GEVANNI-166] [SP-GEVANNI-88] while a field varies, Iterations cannot be changed and says why, turning Vary off gives it back as it was, and the job is sent and validated with the iterations the form holds', async () => {
  const api = mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  const iterations = () => screen.getByRole('spinbutton', { name: 'Iterations' }) as HTMLInputElement
  fireEvent.change(iterations(), { target: { value: '3' } })
  expect(screen.getByText('3 tasks')).toBeTruthy()
  expect(screen.queryByText(iterationsNote)).toBeNull()

  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  expect(iterations().disabled).toBe(true)
  expect(iterations().value).toBe('3')
  expect(screen.getByRole('spinbutton', { name: 'Iterations', description: iterationsNote })).toBe(iterations())
  expect(screen.getByText('1 task')).toBeTruthy()

  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  expect(iterations().disabled).toBe(false)
  expect(iterations().value).toBe('3')
  expect(screen.queryByText(iterationsNote)).toBeNull()
  expect(screen.getByText('3 tasks')).toBeTruthy()

  await user.click(screen.getByRole('button', { name: 'Vary Prompt' }))
  const prompts = screen.getByRole('group', { name: 'Prompt values' })
  await user.click(within(prompts).getByRole('button', { name: 'Add value' }))
  const second = within(prompts).getByRole('textbox', { name: 'Prompt value 2' })
  await user.clear(second)
  await user.type(second, 'Heron')
  expect(iterations().disabled).toBe(true)
  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  const job = written({ app_id: imageModel, parameters: { prompt: 'Bird' }, iterations: 3, max_concurrency: 8, matrix_axes: { mode: 'cartesian', axes: [{ field: 'prompt', values: ['Bird', 'Heron'] }] } })
  expect(sent(api)).toEqual({ validated: job, submitted: job })
})

test('[SP-GEVANNI-166] [SP-GEVANNI-89] a varied field of input files takes each value with its own upload, and sends the stored inputs as objects', async () => {
  const second = { ...uploadedInput, digest: `sha256:${'c'.repeat(64)}`, filename: 'second.png' }
  const uploads = [uploadedInput, second]
  const api = mockApi([], (url, init) => url === '/api/uploads' && init?.method === 'POST' ? json({ input: uploads.shift(), size_bytes: 5 }) : undefined)
  const user = userEvent.setup()
  renderAt(editModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.click(screen.getByRole('button', { name: 'Vary Image Urls' }))
  const images = screen.getByRole('group', { name: 'Image Urls values' })
  await user.click(within(images).getByRole('button', { name: 'Add Image Urls value 1' }))
  await user.upload(within(images).getByLabelText('Upload file for Image Urls value 1 1'), new File(['image'], 'reference.png', { type: 'image/png' }))
  await within(images).findByText('reference.png')
  await user.click(within(images).getByRole('button', { name: 'Add value' }))
  await user.upload(within(images).getByLabelText('Replace file for Image Urls value 2 1'), new File(['other'], 'second.png', { type: 'image/png' }))
  await within(images).findByText('second.png')
  expect(screen.getByText('2 tasks')).toBeTruthy()
  await user.click(generate())
  await screen.findByRole('article', { name: / submitted$/ })
  expect(sent(api).submitted.matrix_axes).toEqual({ mode: 'cartesian', axes: [{ field: 'image_urls', values: [[uploadedInput], [second]] }] })
})
