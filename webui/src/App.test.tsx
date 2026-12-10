import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { chooseJobAction, editModel, editModelPath, imageModel, imageModelPath, isJobList, jobMenuItems, json, mockApi, renderAt, savedJob, trial, uploadedInput } from './testApi'
import nullableParameters from './fixtures/nullable-parameters.json'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

async function choose(label: string | RegExp, option: string | RegExp) {
  await act(async () => { fireEvent.click(screen.getByRole('combobox', { name: label })) })
  const item = await screen.findByRole('option', { name: option })
  await act(async () => { fireEvent.pointerDown(item, { pointerType: 'mouse' }); fireEvent.click(item) })
}

function blobText(blob: Blob): Promise<string> {
  return new Promise(resolve => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.readAsText(blob) })
}

test('[SP-GEVANNI-88] restored nullable parameters keep nulls and typed values in exported and submitted jobs', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  try {
    const record = trial('saved')
    record.job!.parameters = { prompt: 'Bird', seed: 0, temperature: null, system_instruction: null, use_cache: false, aspect_ratio: '16:9', thinking_level: 'high' }
    const api = mockApi([record], url => url.includes('/schema?') ? json(nullableParameters) : undefined)
    // Open the saved job's editor directly; the reuse link's navigation has its own test below.
    await act(async () => { renderAt('/jobs/saved') })
    expect(window.location.pathname).toBe('/jobs/saved')
    const seed = await screen.findByRole('spinbutton', { name: 'Seed' }) as HTMLInputElement
    await waitFor(() => expect(seed.value).toBe('0'))
    expect(seed.value).toBe('0')
    expect((screen.getByRole('spinbutton', { name: 'Temperature' }) as HTMLInputElement).value).toBe('')
    expect((screen.getByRole('textbox', { name: 'System Instruction' }) as HTMLInputElement).value).toBe('')
    expect(screen.getByRole('combobox', { name: 'Aspect Ratio' }).textContent).toContain('16:9')
    expect(screen.getByRole('combobox', { name: 'Thinking Level' }).textContent).toContain('high')
    expect(screen.getByRole('checkbox', { name: 'Use Cache' }).getAttribute('aria-checked')).toBe('false')
    const editor = screen.getByRole('form', { name: 'Job editor' })
    fireEvent.click(within(editor).getByRole('button', { name: 'Export form JSON' }))
    expect(JSON.parse(await blobText(blobs[0]))).toEqual(record.job)
    fireEvent.change(seed, { target: { value: '' } })
    await choose('Aspect Ratio', 'Not set')
    await choose('Thinking Level', 'Not set')
    // Exercise the real input handlers once per edit; the schema widget tests cover keyboard and pointer interaction.
    fireEvent.change(screen.getByRole('textbox', { name: 'System Instruction' }), { target: { value: 'Be concise' } })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Use Cache' }))
    const edited = { ...record.job, parameters: { ...record.job!.parameters, seed: null, aspect_ratio: null, thinking_level: null, system_instruction: 'Be concise', use_cache: true } }
    fireEvent.click(within(editor).getByRole('button', { name: 'Export form JSON' }))
    expect(JSON.parse(await blobText(blobs[1]))).toEqual(edited)
    fireEvent.click(within(editor).getByRole('button', { name: 'Generate' }))
    await screen.findByRole('article', { name: / submitted$/ })
    const validate = api.mock.calls.find(([url]) => String(url).endsWith('/jobs/validate'))!
    const submit = api.mock.calls.find(([url]) => url === '/api/providers/fal/jobs')!
    expect(JSON.parse(String(validate[1]?.body))).toEqual(edited)
    expect(JSON.parse(String(submit[1]?.body))).toEqual(edited)
  } finally { click.mockRestore() }
})

// Finds a model on the Models screen, reached from the menu, and opens its page.
async function openModel(model: string) {
  const user = userEvent.setup()
  await act(async () => { fireEvent.click(within(screen.getByRole('navigation', { name: 'Menu' })).getByRole('link', { name: 'Models' })) })
  await user.click(await screen.findByRole('searchbox', { name: 'Search models' }))
  await user.paste(model)
  const list = screen.getByRole('region', { name: 'Models by provider' })
  await waitFor(() => expect(within(list).getAllByRole('link')).toHaveLength(1))
  await act(async () => { fireEvent.click(within(list).getByRole('link')) })
}

test('[SP-GEVANNI-88] choosing a provider\'s model from the Models screen loads its fields and reports server validation beside the field without submitting', async () => {
  const api = mockApi([], (url) => url.endsWith('/jobs/validate') ? json({ error: { type: 'job_validation', issues: [{ location: ['prompt'], message: 'Describe an image before generating.' }] } }, 422) : undefined)
  renderAt('/')
  await openModel(imageModel)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  const message = await screen.findByText('Describe an image before generating.')
  expect(message.closest('.schema-field')?.querySelector('input, textarea')).toBe(screen.getByRole('textbox', { name: /^Prompt/ }))
  expect(api.mock.calls.filter(([url]) => String(url) === '/api/providers/fal/jobs')).toHaveLength(0)
  await openModel('gpt-6.2-astra')
  await screen.findByRole('textbox', { name: /^Input/ })
  expect(screen.queryByRole('textbox', { name: /^Prompt/ })).toBeNull()
  await openModel('gpt-6-luna')
  await userEvent.click(await screen.findByRole('button', { name: /^Additional Settings/ }))
  await screen.findByRole('button', { name: 'Add Questions' })
  expect(screen.queryByRole('combobox', { name: 'Questions format' })).toBeNull()
})

test('[SP-GEVANNI-165] a validation failure the form cannot place beside a field names a matrix cell’s field the way the job JSON writes it', async () => {
  const unnamed = 'The job could not be checked against the model.'
  const api = mockApi([], url => url.endsWith('/jobs/validate') ? json({ error: { type: 'job_validation', issues: [
    { location: ['cells', 1, 'num_images'], message: 'Input should be less than or equal to 6' },
    { location: null, message: unnamed },
  ] } }, 422) : undefined)
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'A bird')
  await user.click(screen.getByRole('button', { name: /^Additional Settings/ }))
  await user.click(screen.getByRole('button', { name: 'Vary Num Images' }))
  const counts = screen.getByRole('group', { name: 'Num Images values' })
  await user.click(within(counts).getByRole('button', { name: 'Add value' }))
  await user.clear(within(counts).getByRole('spinbutton', { name: 'Num Images value 2' }))
  await user.type(within(counts).getByRole('spinbutton', { name: 'Num Images value 2' }), '8')
  await user.click(screen.getByRole('button', { name: 'Generate' }))
  const unplaced = (await screen.findByText(unnamed)).closest<HTMLElement>('[role="alert"]')!
  expect([...unplaced.querySelectorAll('p')].map(line => line.textContent)).toEqual([
    'cells[1].num_images: Input should be less than or equal to 6',
    unnamed,
  ])
  expect(JSON.parse(String(api.mock.calls.find(([url]) => String(url).endsWith('/jobs/validate'))?.[1]?.body)).matrix_axes.axes[0].values).toEqual([1, 8])
})

test('[SP-GEVANNI-90] a validated generation is submitted once and appears at the top with its settings', async () => {
  const records = [trial('previous')]
  const api = mockApi(records)
  renderAt(imageModelPath)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  await userEvent.type(screen.getByRole('textbox', { name: /^Prompt/ }), 'A bird')
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await screen.findByRole('article', { name: / submitted$/ })
  const validateIndex = api.mock.calls.findIndex(([url]) => String(url).endsWith('/jobs/validate'))
  const submitIndex = api.mock.calls.findIndex(([url]) => String(url) === '/api/providers/fal/jobs')
  expect(validateIndex).toBeLessThan(submitIndex)
  expect(JSON.parse(String(api.mock.calls[submitIndex][1]?.body)).parameters.prompt).toBe('A bird')
  expect(screen.getAllByRole('article').map(item => item.getAttribute('data-trial-id'))).toEqual(['submitted', 'previous'])
})

test('[SP-GEVANNI-89] generation waits for the selected input upload and sends the descriptor object', async () => {
  let finish!: (response: Response) => void
  const api = mockApi([], url => url === '/api/uploads' ? new Promise<Response>(resolve => { finish = resolve }) : undefined)
  renderAt(editModelPath)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  await userEvent.click(await screen.findByRole('button', { name: 'Add Image Urls' }))
  await userEvent.upload(await screen.findByLabelText(/^Upload file for /), new File(['image'], 'reference.png', { type: 'image/png' }))
  expect((screen.getByRole('button', { name: 'Generate' }) as HTMLButtonElement).disabled).toBe(true)
  await act(async () => { finish(json({ input: uploadedInput, size_bytes: 5 }, 201)) })
  await waitFor(() => expect((screen.getByRole('button', { name: 'Generate' }) as HTMLButtonElement).disabled).toBe(false))
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await screen.findByRole('article', { name: / submitted$/ })
  expect(JSON.parse(String(api.mock.calls.find(([url]) => url === '/api/providers/fal/jobs')?.[1]?.body)).parameters.image_urls).toEqual([uploadedInput])
})

test('[SP-GEVANNI-128] returning a trial\'s settings to the form opens its result page with those settings in the form', async () => {
  mockApi([trial('newest'), trial('oldest', 'interrupted', null)])
  renderAt(imageModelPath)
  const rows = await screen.findAllByRole('article')
  expect(rows.map(item => item.getAttribute('data-trial-id'))).toEqual(['newest', 'oldest'])
  await userEvent.click(within(rows[0]).getByRole('button', { name: 'Reuse settings' }))
  expect(window.location.pathname).toBe('/jobs/newest')
  await waitFor(() => expect((screen.getByRole('textbox', { name: /^Prompt/ }) as HTMLInputElement).value).toBe(savedJob.parameters.prompt))
  expect((screen.getByRole('spinbutton', { name: 'Iterations' }) as HTMLInputElement).value).toBe(String(savedJob.iterations))
  expect(screen.getAllByRole('article').map(item => item.getAttribute('data-trial-id'))).toEqual(['newest'])
})

test('[SP-GEVANNI-90] cancel and delete update the model\'s history through the API', async () => {
  const records = [trial('newest'), trial('oldest', 'interrupted', null)]
  const api = mockApi(records)
  renderAt(imageModelPath)
  const rows = await screen.findAllByRole('article')
  expect(rows.map(item => item.getAttribute('data-trial-id'))).toEqual(['newest', 'oldest'])
  await chooseJobAction(rows[1], 'Cancel')
  expect(await within(rows[1]).findAllByText('Cancelled', { exact: true })).toHaveLength(2)
  expect(api.mock.calls.some(([url, init]) => url === '/api/jobs/oldest/cancel' && init?.method === 'POST')).toBe(true)
  await chooseJobAction(rows[1], 'Remove')
  await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Remove job' }))
  await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(1))
  expect(api.mock.calls.some(([url, init]) => url === '/api/jobs/oldest' && init?.method === 'DELETE')).toBe(true)
})

test('[SP-GEVANNI-90] status polling stops on interruption and explicit fetch recovers the trial', async () => {
  vi.useFakeTimers()
  let polls = 0
  const record = trial('active', 'running')
  mockApi([record], (url, init) => {
    if (isJobList(url) && !init?.method) {
      polls++
      return json({ jobs: [{ ...record, status: record.status === 'completed' ? 'completed' : polls === 1 ? 'running' : 'interrupted' }] })
    }
    return undefined
  })
  await act(async () => { renderAt(imageModelPath) })
  expect(polls).toBe(1)
  await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
  // The job and its task, last recorded as processing, both read Interrupted.
  expect(screen.getAllByText('Interrupted', { exact: true })).toHaveLength(2)
  expect(polls).toBe(2)
  await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
  expect(polls).toBe(2)
  await chooseJobAction(screen.getByRole('article'), 'Fetch results')
  expect(screen.getAllByText('Completed', { exact: true })).toHaveLength(2)
  expect(screen.getByRole('img').getAttribute('src')).toBe('/api/jobs/active/tasks/1/artifacts/1')
})

test('[SP-GEVANNI-90] a refused deletion keeps the trial and shows the API error', async () => {
  // The list shows the job failed, but the service has started it again since: it refuses to delete a running job.
  mockApi([trial('busy', 'failed')], (url, init) => url === '/api/jobs/busy' && init?.method === 'DELETE' ? json({ error: { type: 'http_error', message: 'Job is running; its record cannot be deleted' } }, 409) : undefined)
  renderAt(imageModelPath)
  await chooseJobAction(await screen.findByRole('article'), 'Remove')
  await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Remove job' }))
  await screen.findByText('Job is running; its record cannot be deleted')
  expect(screen.getAllByRole('article')).toHaveLength(1)
})

test('[SP-GEVANNI-92] form and trial JSON exports contain exactly the job mapping used for generation', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const api = mockApi([trial('saved')])
  renderAt(imageModelPath)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  await userEvent.type(screen.getByRole('textbox', { name: /^Prompt/ }), 'A bird')
  const editor = screen.getByRole('form', { name: 'Job editor' })
  await userEvent.click(within(editor).getByRole('button', { name: 'Export form JSON' }))
  await userEvent.click(within(editor).getByRole('button', { name: 'Generate' }))
  await screen.findByRole('article', { name: / submitted$/ })
  const submitted = JSON.parse(String(api.mock.calls.find(([url]) => url === '/api/providers/fal/jobs')?.[1]?.body))
  expect(JSON.parse(await blobText(blobs[0]))).toEqual(submitted)
  const saved = screen.getAllByRole('article').find(row => row.getAttribute('data-trial-id') === 'saved')!
  await userEvent.click(within(saved).getByRole('button', { name: 'Export job JSON' }))
  expect(JSON.parse(await blobText(blobs[1]))).toEqual(savedJob)
  expect(click).toHaveBeenCalledTimes(2)
  click.mockRestore()
})

test('[SP-GEVANNI-89] restoring a stored input and editing the prompt preserves its object in form and trial exports', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  try {
    const record = trial('stored')
    record.job!.app_id = editModel
    record.job!.parameters = { prompt: 'Bird', image_urls: [uploadedInput] }
    mockApi([record])
    renderAt(editModelPath)
    await userEvent.click(within(await screen.findByRole('article')).getByRole('button', { name: 'Reuse settings' }))
    await waitFor(() => expect((screen.getByRole('textbox', { name: /^Prompt/ }) as HTMLInputElement).value).toBe('Bird'))
    await userEvent.type(screen.getByRole('textbox', { name: /^Prompt/ }), '!')
    const editor = screen.getByRole('form', { name: 'Job editor' })
    await userEvent.click(within(editor).getByRole('button', { name: 'Export form JSON' }))
    await userEvent.click(within(screen.getByRole('article')).getByRole('button', { name: 'Export job JSON' }))
    expect(JSON.parse(await blobText(blobs[0])).parameters).toMatchObject({ prompt: 'Bird!', image_urls: [uploadedInput] })
    expect(JSON.parse(await blobText(blobs[1])).parameters).toEqual(record.job!.parameters)
  } finally { click.mockRestore() }
})

test('[SP-GEVANNI-90] on narrow screens, returning settings to the form shows the result page\'s editor and an accepted generation shows its result', async () => {
  mockApi([trial('saved')])
  renderAt(imageModelPath)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  const pressed = () => screen.getAllByRole('button', { pressed: true }).map(button => button.textContent)
  // The result page has loaded once it shows the new job; until then it shows a loading screen without the switch.
  const resultOf = (id: string) => waitFor(() => expect(screen.getByRole('article').getAttribute('data-trial-id')).toBe(id))
  expect(pressed()).toEqual(['New job'])
  await userEvent.click(screen.getByRole('button', { name: /^History/ }))
  expect(pressed()).toEqual([expect.stringMatching(/^History/)])
  await userEvent.click(within(await screen.findByRole('article')).getByRole('button', { name: 'Reuse settings' }))
  await screen.findByRole('textbox', { name: /^Prompt/ })
  expect(pressed()).toEqual(['New job'])
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await waitFor(() => expect(window.location.pathname).toBe('/jobs/submitted'))
  await resultOf('submitted')
  expect(pressed()).toEqual(['Result'])
  await userEvent.click(screen.getByRole('button', { name: 'New job' }))
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await waitFor(() => expect(window.location.pathname).toBe('/jobs/submitted-2'))
  await resultOf('submitted-2')
  expect(pressed()).toEqual(['Result'])
})

test('[SP-GEVANNI-88] clearing an optional image list omits it from both validation and submission', async () => {
  const schema = { type: 'object', required: ['prompt', 'required_list'], properties: {
    prompt: { type: 'string', title: 'Prompt' },
    images: { type: 'array', title: 'Images', minItems: 1, items: { type: 'object', properties: { image_url: { type: 'string', title: 'Image Url' } }, required: ['image_url'] } },
    required_list: { type: 'array', title: 'Required List', items: { type: 'string' } },
    default_list: { type: 'array', title: 'Default List', default: ['keep'], items: { type: 'string' } },
  } }
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const api = mockApi([], url => url.includes('/schema?') ? json(schema) : undefined)
  renderAt(imageModelPath)
  const prompt = await screen.findByRole('textbox', { name: /^Prompt/ })
  await userEvent.type(prompt, 'A bird')
  await userEvent.click(screen.getByRole('button', { name: /^Additional Settings/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Add Images' }))
  const images = screen.getByRole('group', { name: 'Images' })
  await userEvent.click(within(images).getByRole('button', { name: 'Remove item 1' }))
  await userEvent.click(screen.getByRole('button', { name: 'Export form JSON' }))
  const exported = JSON.parse(await blobText(blobs[0]))
  click.mockRestore()
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await screen.findByRole('article', { name: / submitted$/ })
  const sent = api.mock.calls.filter(([url, init]) => String(url).includes('/jobs') && init?.method === 'POST')
  expect(sent.map(([url]) => String(url))).toEqual(['/api/providers/fal/jobs/validate', '/api/providers/fal/jobs'])
  for (const [, init] of sent) {
    expect(JSON.parse(String(init?.body))).toEqual(exported)
    const parameters = JSON.parse(String(init?.body)).parameters
    expect(parameters.prompt).toBe('A bird')
    expect(parameters).not.toHaveProperty('images')
    expect(parameters.required_list).toEqual([])
    expect(parameters.default_list).toEqual(['keep'])
  }
})

test('[SP-GEVANNI-90] only a job that is processing or interrupted offers Cancel', async () => {
  mockApi([trial('done'), trial('broken', 'failed'), trial('part', 'partial_failure'), trial('stopped', 'cancelled'), trial('live', 'running'), trial('cut', 'interrupted')])
  renderAt(imageModelPath)
  await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(6))
  const offered: string[] = []
  for (const id of ['done', 'broken', 'part', 'stopped', 'live', 'cut']) {
    if ((await jobMenuItems(screen.getAllByRole('article').find(row => row.getAttribute('data-trial-id') === id)!)).includes('Cancel')) offered.push(id)
  }
  expect(offered).toEqual(['live', 'cut'])
})

test('[SP-GEVANNI-90] Remove asks before deleting a job, and keeping it sends nothing', async () => {
  const api = mockApi([trial('newest'), trial('oldest')])
  renderAt(imageModelPath)
  await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(2))
  const deletes = () => api.mock.calls.filter(([, init]) => init?.method === 'DELETE').map(([url]) => String(url))
  const oldest = () => screen.getAllByRole('article').find(row => row.getAttribute('data-trial-id') === 'oldest')!

  await chooseJobAction(oldest(), 'Remove')
  const question = await screen.findByRole('alertdialog', { name: 'Remove this job?' })
  expect(deletes()).toEqual([])
  await userEvent.click(within(question).getByRole('button', { name: 'Keep' }))
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
  expect(screen.getAllByRole('article')).toHaveLength(2)
  expect(deletes()).toEqual([])

  await chooseJobAction(oldest(), 'Remove')
  await userEvent.click(within(await screen.findByRole('alertdialog', { name: 'Remove this job?' })).getByRole('button', { name: 'Remove job' }))
  await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(1))
  expect(deletes()).toEqual(['/api/jobs/oldest'])
})

test('[SP-GEVANNI-92] the result page names its two exports by what each one writes', async () => {
  mockApi([trial('saved')])
  renderAt('/jobs/saved')
  const editor = await screen.findByRole('form', { name: 'Job editor' })
  expect(within(editor).getByRole('button', { name: 'Export form JSON' })).toBeTruthy()
  expect(within(screen.getByRole('article')).getByRole('button', { name: 'Export job JSON' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Export JSON' })).toBeNull()
})
