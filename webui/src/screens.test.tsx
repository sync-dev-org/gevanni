import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from './App'
import { DEFAULT_ITERATIONS } from './jobDefaults'
import { dottedModel, editModel, imageModel, imageModelPath, isJobList, json, mockApi, openJobMenu, renderAt, speechModel, trial, uploadedInput } from './testApi'
import type { Job, Trial } from './types'
import falEdit from './fixtures/fal-edit.json'
import falImage from './fixtures/fal-image.json'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

// A finished job of any provider and model whose single artifact has the given MIME type, or no artifact.
function record(id: string, provider: string, model: string, mime: string | null, status = 'completed', acceptedAt = '2026-11-30T01:02:00Z'): Trial {
  const item = trial(id, status, acceptedAt)
  item.provider = provider
  item.job!.app_id = model
  item.tasks[0].artifacts = mime === null ? [] : [{ number: 1, digest: `sha256:${'b'.repeat(64)}`, mime_type: mime, size_bytes: 9, url: `/api/jobs/${id}/tasks/1/artifacts/1` }]
  return item
}
function path() { return window.location.pathname }
// The model the job editor is set to, as its heading names it.
async function editorFor(model: string) {
  return within(await screen.findByRole('form', { name: 'Job editor' })).findByRole('heading', { name: model })
}
// The form shows every field with its schema default, so a parameter the job left out is sent as that default (SP-GEVANNI-98).
function withDefaults(job: Job, schema: { properties: object }): Job {
  const parameters = { ...job.parameters }
  for (const [key, field] of Object.entries(schema.properties) as [string, { default?: unknown }][]) if (!(key in parameters) && 'default' in field) parameters[key] = field.default
  return { ...job, parameters }
}
function listRequests(api: ReturnType<typeof mockApi>) { return api.mock.calls.map(([url]) => String(url)).filter(isJobList) }
// The reads of one job's record, such as `GET /api/jobs/<job ID>`.
function jobReads(api: ReturnType<typeof mockApi>) {
  return api.mock.calls.filter(([url, init]) => /^\/api\/jobs\/[^/?]+$/.test(String(url)) && (init?.method ?? 'GET') === 'GET').map(([url]) => String(url))
}

test('[SP-GEVANNI-128] the top page opened directly offers model search, and a thumbnail for every job across models, without the provider index', async () => {
  const api = mockApi([
    record('picture', 'fal', imageModel, 'image/png'),
    record('voice', 'gemini', 'gemini-3.8-flash-tts', 'audio/wav'),
    record('words', 'fal', speechModel, 'application/json'),
    record('clip', 'fal', 'fal-ai/veo3.1', 'video/mp4'),
    record('pending', 'openai', 'gpt-6-luna', null, 'running'),
  ])
  renderAt('/')
  expect(await screen.findByRole('searchbox', { name: 'Search models' })).toBeTruthy()
  expect(screen.queryByRole('navigation', { name: 'Models by provider' })).toBeNull()
  expect(screen.queryByRole('region', { name: 'Models by provider' })).toBeNull()

  const history = screen.getByRole('region', { name: /^History/ })
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(5))
  const tiles = within(history).getAllByRole('link')
  expect(tiles.map(tile => tile.getAttribute('href'))).toEqual(['/jobs/picture', '/jobs/voice', '/jobs/words', '/jobs/clip', '/jobs/pending'])
  // The tile loads the service's reduced image, not the artifact itself (SP-GEVANNI-141).
  expect(tiles[0].querySelector('img')?.getAttribute('src')).toBe('/api/jobs/picture/tasks/1/artifacts/1/thumbnail')
  expect(tiles[0].textContent).toContain(imageModel)
  expect(tiles[1].querySelector('img')).toBeNull()
  expect(within(tiles[1]).getByText('Audio')).toBeTruthy()
  // A tile shows a job's state only while the job is not completed.
  expect(within(tiles[1]).queryByText('Completed')).toBeNull()
  expect(within(tiles[2]).getByText('JSON')).toBeTruthy()
  // A video's tile shows the service's reduced image of the video (SP-GEVANNI-141).
  expect(tiles[3].querySelector('img')?.getAttribute('src')).toBe('/api/jobs/clip/tasks/1/artifacts/1/thumbnail')
  expect(within(tiles[4]).getByText('Processing')).toBeTruthy()
  expect(within(tiles[4]).queryByText(/^(Image|Video|Audio|JSON)$/)).toBeNull()
  expect(listRequests(api)).toContain('/api/jobs')
  expect(listRequests(api).every(url => url === '/api/jobs')).toBe(true)
})

test('[SP-GEVANNI-128] the top page lists at most eight recently used models, latest use first, each opening its model page', async () => {
  const at = (hour: number) => `2026-11-30T${String(hour).padStart(2, '0')}:00:00Z`
  const api = mockApi([
    record('a', 'fal', imageModel, 'image/png', 'completed', at(10)),
    record('b', 'openai', 'gpt-6-luna', null, 'completed', at(9)),
    record('c', 'gemini', dottedModel, 'image/png', 'completed', at(8)),
    record('d', 'fal', speechModel, 'application/json', 'completed', at(7)),
    record('e', 'gemini', 'gemini-3.8-flash-tts', 'audio/wav', 'completed', at(6)),
    record('f', 'fal', 'fal-ai/veo3.1', 'video/mp4', 'completed', at(5)),
    record('g', 'openai', 'gpt-6.2-astra', null, 'completed', at(4)),
    record('h', 'fal', editModel, 'image/png', 'completed', at(3)),
    // An older job of a model used later counts towards that model, not as a ninth one.
    record('i', 'openai', 'gpt-6-luna', null, 'completed', at(2)),
    record('j', 'gemini', 'gemini-nano-banana-2.1', 'image/png', 'completed', at(1)),
  ])
  renderAt('/')
  const recent = await screen.findByRole('region', { name: 'Recently used' })
  await waitFor(() => expect(within(recent).getAllByRole('link')).toHaveLength(8))
  const items = within(recent).getAllByRole('link')
  expect(items.map(item => item.getAttribute('href'))).toEqual([
    `/models/fal/${imageModel}`, '/models/openai/gpt-6-luna', `/models/gemini/${dottedModel}`, `/models/fal/${speechModel}`,
    '/models/gemini/gemini-3.8-flash-tts', '/models/fal/fal-ai/veo3.1', '/models/openai/gpt-6.2-astra', `/models/fal/${editModel}`,
  ])
  expect(items[1].textContent).toContain('gpt-6-luna')
  expect(items[1].textContent).toContain('openai')
  expect(items[1].querySelector('time')?.getAttribute('dateTime')).toBe(at(9))
  await userEvent.click(items[3])
  expect(path()).toBe(`/models/fal/${speechModel}`)
  expect(await editorFor(speechModel)).toBeTruthy()
  await waitFor(() => expect(api.mock.calls.some(([url]) => String(url) === `/api/providers/fal/schema?model=${encodeURIComponent(speechModel)}`)).toBe(true))
})

test('[SP-GEVANNI-128] the top page search opens the Models screen narrowed by the words typed', async () => {
  mockApi([])
  renderAt('/')
  const recent = await screen.findByRole('region', { name: 'Recently used' })
  expect(await within(recent).findByText('No models used yet')).toBeTruthy()
  await userEvent.type(screen.getByRole('searchbox', { name: 'Search models' }), 'kotoba{Enter}')
  expect(path()).toBe('/models')
  expect(window.location.search).toBe('?q=kotoba')
  const models = await screen.findByRole('region', { name: 'Models by provider' })
  expect((screen.getByRole('searchbox', { name: 'Search models' }) as HTMLInputElement).value).toBe('kotoba')
  await waitFor(() => expect(within(models).getAllByRole('link').map(link => link.getAttribute('href'))).toEqual([`/models/fal/${speechModel}`]))
})

test('[SP-GEVANNI-128] a model URL opened directly, with slashes or dots in the ID, shows that model\'s form and only its history', async () => {
  const records = [record('speech', 'fal', speechModel, 'application/json'), record('image', 'fal', imageModel, 'image/png'), record('dotted', 'gemini', dottedModel, 'image/png')]
  let api = mockApi(records)
  renderAt(`/models/fal/${speechModel}`)
  expect(await editorFor(speechModel)).toBeTruthy()
  await waitFor(() => expect(screen.getAllByRole('article').map(item => item.getAttribute('data-trial-id'))).toEqual(['speech']))
  expect(listRequests(api)).toContain(`/api/jobs?provider=fal&model=${encodeURIComponent(speechModel)}`)
  expect(listRequests(api)).not.toContain('/api/jobs')
  expect(within(await openJobMenu(screen.getByRole('article'))).getByRole('menuitem', { name: 'Open result' }).getAttribute('href')).toBe('/jobs/speech')
  expect(screen.getByRole('link', { name: 'gevanni Playground home' }).getAttribute('href')).toBe('/')

  cleanup()
  api = mockApi(records)
  renderAt(`/models/gemini/${dottedModel}`)
  expect(await editorFor(dottedModel)).toBeTruthy()
  await waitFor(() => expect(screen.getAllByRole('article').map(item => item.getAttribute('data-trial-id'))).toEqual(['dotted']))
  await waitFor(() => expect(api.mock.calls.some(([url]) => String(url) === `/api/providers/gemini/schema?model=${dottedModel}`)).toBe(true))
})

test('[SP-GEVANNI-128] a history thumbnail opens the job\'s result page and the browser\'s back returns to the top page', async () => {
  mockApi([record('picture', 'fal', imageModel, 'image/png')])
  renderAt('/')
  const history = await screen.findByRole('region', { name: /^History/ })
  await userEvent.click(await within(history).findByRole('link'))
  expect(path()).toBe('/jobs/picture')
  expect((await screen.findAllByRole('article')).map(item => item.getAttribute('data-trial-id'))).toEqual(['picture'])
  // On a narrow screen a result page opened from the history shows the result before the form.
  expect(screen.getAllByRole('button', { pressed: true }).map(button => button.textContent)).toEqual(['Result'])
  await waitFor(() => expect((screen.getByRole('textbox', { name: /^Prompt/ }) as HTMLInputElement).value).toBe('A kingfisher'))
  await act(async () => { window.history.back() })
  await waitFor(() => expect(path()).toBe('/'))
  const recent = await screen.findByRole('region', { name: 'Recently used' })
  await userEvent.click((await within(recent).findAllByRole('link'))[0])
  expect(path()).toBe(imageModelPath)
  await act(async () => { window.history.back() })
  await waitFor(() => expect(path()).toBe('/'))
  expect(await screen.findByRole('searchbox', { name: 'Search models' })).toBeTruthy()
})

test('[SP-GEVANNI-128] the result page form holds the job\'s model, parameters, input, runs and matrix, and sending it unchanged creates a new job and leaves the original', async () => {
  const stored = record('stored', 'fal', editModel, 'image/png')
  stored.job = { app_id: editModel, parameters: { prompt: 'Bird', image_urls: [uploadedInput] }, iterations: 3, max_concurrency: 2, matrix_axes: { mode: 'cartesian', axes: [{ field: 'prompt', values: ['Bird', 'Heron'] }] } }
  const original = structuredClone(stored.job)
  const api = mockApi([stored])
  renderAt('/jobs/stored')
  expect(await editorFor(editModel)).toBeTruthy()
  // The job varies Prompt, so the form shows Prompt's values in its place (SP-GEVANNI-166).
  const prompts = await screen.findByRole('group', { name: 'Prompt values' })
  expect(within(screen.getByRole('group', { name: 'Image Urls 1' })).getByText(uploadedInput.filename)).toBeTruthy()
  expect((screen.getByRole('spinbutton', { name: 'Iterations' }) as HTMLInputElement).value).toBe('3')
  expect((screen.getByRole('spinbutton', { name: 'Max concurrency' }) as HTMLInputElement).value).toBe('2')
  expect(screen.getByRole('button', { name: 'Vary Prompt' }).getAttribute('aria-pressed')).toBe('true')
  expect(within(prompts).getAllByRole('textbox').map(field => (field as HTMLTextAreaElement).value)).toEqual(['Bird', 'Heron'])
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await waitFor(() => expect(path()).toBe('/jobs/submitted'))
  const validate = api.mock.calls.find(([url]) => String(url) === '/api/providers/fal/jobs/validate')!
  const submit = api.mock.calls.find(([url, init]) => String(url) === '/api/providers/fal/jobs' && init?.method === 'POST')!
  expect(JSON.parse(String(validate[1]?.body))).toEqual(withDefaults(original, falEdit))
  expect(JSON.parse(String(submit[1]?.body))).toEqual(withDefaults(original, falEdit))
  expect(stored.job).toEqual(original)
  expect(api.mock.calls.filter(([url, init]) => String(url).startsWith('/api/jobs/stored') && init?.method)).toHaveLength(0)
  // The URL moves when the service accepts the job, and the earlier job's entry can stay on screen until the result page
  // has rendered the new one, so the list is waited for until it holds only the new job.
  await waitFor(() => expect(screen.getAllByRole('article').map(item => item.getAttribute('data-trial-id'))).toEqual(['submitted']))
})

test('[SP-GEVANNI-128] a value adjusted in the result page form is sent as a new job of the same model', async () => {
  const stored = record('stored', 'fal', imageModel, 'image/png')
  const api = mockApi([stored])
  renderAt('/jobs/stored')
  const prompt = await screen.findByRole('textbox', { name: /^Prompt/ })
  await waitFor(() => expect((prompt as HTMLInputElement).value).toBe('A kingfisher'))
  await userEvent.type(prompt, ' at dawn')
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await waitFor(() => expect(path()).toBe('/jobs/submitted'))
  const submit = api.mock.calls.find(([url, init]) => String(url) === '/api/providers/fal/jobs' && init?.method === 'POST')!
  expect(JSON.parse(String(submit[1]?.body))).toEqual(withDefaults({ ...stored.job!, parameters: { ...stored.job!.parameters, prompt: 'A kingfisher at dawn' } }, falImage))
})

test.each([
  ['/models/nowhere/some-model', 'There is no provider “nowhere”.'],
  [`/models/fal/${imageModel}-v9`, `fal has no model “${imageModel}-v9”.`],
  ['/jobs/missing', 'There is no record of job “missing”.'],
  ['/elsewhere', 'This page does not exist.'],
])('[SP-GEVANNI-128] %s says that it does not exist and links to the top page', async (url, message) => {
  mockApi([trial('present')])
  renderAt(url)
  expect(await screen.findByText(message)).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Back to Home' }).getAttribute('href')).toBe('/')
  expect(screen.queryByRole('form', { name: 'Job editor' })).toBeNull()
})

test('[SP-GEVANNI-128] reopening a model URL in a new App shows the same model', async () => {
  mockApi([])
  window.history.replaceState(null, '', `/models/fal/${editModel}`)
  const { unmount } = render(<App />)
  expect(await editorFor(editModel)).toBeTruthy()
  unmount()
  render(<App />)
  expect(await editorFor(editModel)).toBeTruthy()
  expect(path()).toBe(`/models/fal/${editModel}`)
})

test('[SP-GEVANNI-128] the top page shows the thumbnails of 20 jobs from one read of the job list, without reading each job', async () => {
  const records = Array.from({ length: 20 }, (_, index) => record(`job-${index + 1}`, 'fal', imageModel, 'image/png'))
  const api = mockApi(records)
  renderAt('/')
  const history = await screen.findByRole('region', { name: /^History/ })
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(20))
  expect(within(history).getAllByRole('link').map(tile => tile.querySelector('img')?.getAttribute('src'))).toEqual(records.map(item => `/api/jobs/${item.id}/tasks/1/artifacts/1/thumbnail`))
  expect(listRequests(api)).toEqual(['/api/jobs'])
  expect(jobReads(api)).toEqual([])
})

test('[SP-GEVANNI-90] while a job is processing, the top page updates its tile by reading the job list again, without reading each job', async () => {
  vi.useFakeTimers()
  const active = record('active', 'fal', imageModel, null, 'running')
  const api = mockApi([active, record('done', 'fal', imageModel, 'image/png')])
  await act(async () => { renderAt('/') })
  const tile = () => within(screen.getByRole('region', { name: /^History/ })).getAllByRole('link')[0]
  expect(within(tile()).getByText('Processing')).toBeTruthy()
  Object.assign(active, record('active', 'fal', imageModel, 'image/png'))
  await act(async () => { await vi.advanceTimersByTimeAsync(1500) })
  expect(within(tile()).queryByText('Processing')).toBeNull()
  expect(tile().querySelector('img')?.getAttribute('src')).toBe('/api/jobs/active/tasks/1/artifacts/1/thumbnail')
  // A finished history is not read again.
  await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
  expect(listRequests(api)).toEqual(['/api/jobs', '/api/jobs'])
  expect(jobReads(api)).toEqual([])
})

test('[SP-GEVANNI-128] while the history is still loading, the top page shows no count and no empty-history guidance', async () => {
  let release!: (response: Response) => void
  mockApi([], url => isJobList(url) ? new Promise<Response>(resolve => { release = resolve }) : undefined)
  renderAt('/')
  const heading = await screen.findByRole('heading', { level: 1, name: /^History/ })
  expect(heading.textContent).toBe('History')
  expect(within(screen.getByRole('button', { name: /^History/ })).queryByText(/^\d+$/)).toBeNull()
  expect(screen.queryByText('Choose a model, set its parameters and generate. Results appear here.')).toBeNull()
  expect(screen.getAllByRole('status').some(status => status.textContent === 'Loading history…')).toBe(true)
  await act(async () => { release(json({ jobs: [] })) })
  expect(await screen.findByText('Choose a model, set its parameters and generate. Results appear here.')).toBeTruthy()
  expect(screen.getByRole('heading', { level: 1, name: /^History/ }).textContent).toBe('History 0')
  expect(within(screen.getByRole('button', { name: /^History/ })).getByText('0')).toBeTruthy()
})

test.each([
  { description: 'empty', jobs: [] as Trial[] },
  { description: 'populated', jobs: [trial('first'), trial('second')] },
])('[SP-GEVANNI-128] the model page waits for its $description history before showing counts in the heading and view switch', async ({ jobs }) => {
  let release!: (response: Response) => void
  const api = mockApi([], url => isJobList(url) ? new Promise<Response>(resolve => { release = resolve }) : undefined)
  renderAt(imageModelPath)
  const heading = await screen.findByRole('heading', { level: 1, name: /^History/ })
  const historySwitch = screen.getByRole('button', { name: /^History/ })
  expect(within(heading).queryByText(/^\d+$/)).toBeNull()
  expect(within(historySwitch).queryByText(/^\d+$/)).toBeNull()

  await act(async () => { release(json({ jobs })) })
  expect(within(heading).getByText(String(jobs.length))).toBeTruthy()
  expect(within(historySwitch).getByText(String(jobs.length))).toBeTruthy()

  // A known nonzero count stays visible while refreshing the list, then follows the new list.
  if (jobs.length > 0) {
    await userEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(listRequests(api)).toHaveLength(2)
    expect(within(heading).getByText(String(jobs.length))).toBeTruthy()
    expect(within(historySwitch).getByText(String(jobs.length))).toBeTruthy()
    await act(async () => { release(json({ jobs: jobs.slice(0, 1) })) })
    expect(within(heading).getByText('1')).toBeTruthy()
    expect(within(historySwitch).getByText('1')).toBeTruthy()
  }
})

test.each([
  ['/models/nowhere/some-model', '/models'],
  [`/models/fal/${imageModel}-v9`, '/models?provider=fal'],
  ['/jobs/missing', '/models'],
  ['/elsewhere', '/models'],
])('[SP-GEVANNI-128] %s also links to the Models screen', async (url, models) => {
  mockApi([trial('present')])
  renderAt(url)
  expect((await screen.findByRole('link', { name: 'Browse models' })).getAttribute('href')).toBe(models)
})

// Issue #56: a screen of one level names itself once, in its heading.
test.each([
  ['/', /^History/],
  ['/models', /^Models/],
  ['/settings', /^Settings$/],
])('[SP-GEVANNI-128] %s, a screen of one level, shows its heading without a breadcrumb that repeats the screen\'s name', async (url, heading) => {
  mockApi([])
  renderAt(url)
  expect(await screen.findByRole('heading', { level: 1, name: heading })).toBeTruthy()
  expect(screen.queryByRole('navigation', { name: 'Current location' })).toBeNull()
})

test('[SP-GEVANNI-128] a model page and a result page keep the breadcrumb of their provider, model and job', async () => {
  mockApi([record('picture', 'fal', imageModel, 'image/png')])
  renderAt(imageModelPath)
  await editorFor(imageModel)
  expect(within(screen.getByRole('navigation', { name: 'Current location' })).getAllByRole('listitem').map(item => item.textContent)).toEqual(['fal', imageModel])
  cleanup()
  renderAt('/jobs/picture')
  await screen.findByRole('article')
  expect(within(screen.getByRole('navigation', { name: 'Current location' })).getAllByRole('listitem').map(item => item.textContent)).toEqual(['fal', imageModel, 'Job picture'])
})

// Whether `later` comes after `earlier` in the page, as a reader meets them.
function follows(earlier: Element, later: Element) {
  return Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING)
}
// The bar at the top of the screen: the page's first banner, before the inspector's own header.
const bar = () => screen.getAllByRole('banner')[0]
// The text a narrow screen's bar shows, without its breadcrumb, which a narrow screen hides, and its view switch.
function barName() {
  const name = bar().cloneNode(true) as HTMLElement
  for (const nav of name.querySelectorAll('nav')) nav.remove()
  return name.textContent
}

test('[SP-GEVANNI-128] on a narrow screen the top page opens on its history', async () => {
  vi.stubGlobal('innerWidth', 390)
  mockApi([record('picture', 'fal', imageModel, 'image/png')])
  renderAt('/')
  await screen.findByRole('region', { name: /^History/ })
  expect(screen.getAllByRole('button', { pressed: true }).map(button => button.textContent)).toEqual([expect.stringMatching(/^History/)])
})

test.each([
  ['/', 'Home'],
  ['/models', 'Models'],
  ['/settings', 'Settings'],
  [imageModelPath, imageModel],
  ['/jobs/picture', imageModel],
  ['/no-such-screen', 'Not found'],
  ['/models/gemini/no-such-model', 'Not found'],
  ['/jobs/no-such-job', 'Not found'],
])('[SP-GEVANNI-135] on a narrow screen the bar names %s as “%s” in place of the brand', async (url, name) => {
  vi.stubGlobal('innerWidth', 390)
  mockApi([record('picture', 'fal', imageModel, 'image/png')])
  renderAt(url)
  await waitFor(() => expect(barName()).toBe(name))
  expect(within(bar()).queryByRole('link', { name: 'gevanni Playground home' })).toBeNull()
})

test('[SP-GEVANNI-135] on a narrow screen the bar names a result page by its short job ID while the job loads', async () => {
  vi.stubGlobal('innerWidth', 390)
  const id = '1c7b1c6be04f416f8cd1c4f3ef66c7f9'
  // The service has not answered the read of the job yet.
  mockApi([], url => url === `/api/jobs/${id}` ? new Promise<Response>(() => {}) : undefined)
  renderAt(`/jobs/${id}`)
  expect(await screen.findByText('Loading job…')).toBeTruthy()
  expect(barName()).toBe('Job 1c7b1c6b')
})

test('[SP-GEVANNI-128] on a narrow screen the result page heads the job with its prompt before its results, and Sent settings adds the prompt when it is opened', async () => {
  vi.stubGlobal('innerWidth', 390)
  mockApi([record('picture', 'fal', imageModel, 'image/png')])
  renderAt('/jobs/picture')
  const entry = await screen.findByRole('article')
  const settings = within(entry).getByRole('button', { name: /^Sent settings/ })
  expect(settings.getAttribute('aria-expanded')).toBe('false')
  const shown = () => within(entry).queryAllByText('A kingfisher').filter(element => !element.closest('[hidden]'))
  expect(shown()).toHaveLength(1)
  expect(follows(shown()[0], within(entry).getByRole('region', { name: 'Task 1' }))).toBe(true)
  expect(shown()[0]).toBe(within(entry).getByRole('heading', { level: 3 }))
  await userEvent.click(settings)
  await waitFor(() => expect(shown()).toHaveLength(2))
  expect(shown()[1].closest('dl')).toBeTruthy()
})

test('[SP-GEVANNI-88] a job that does not say how many tasks it runs at a time is shown, edited and waited for with the service’s default of 8, and a new job starts at 8', async () => {
  // A processing job without `max_concurrency`: eight tasks generating and a ninth waiting for a free slot.
  const item = trial('defaults', 'running')
  delete item.job!.max_concurrency
  item.tasks = Array.from({ length: 9 }, (_, index) => ({ number: index + 1, label: null, status: index < 8 ? 'in_progress' : 'waiting', error: null, artifacts: [], provider_result: null, attempts: index < 8 ? [{ started_at: '2026-11-30T01:02:00Z' }] : [] }))
  mockApi([item])
  renderAt('/jobs/defaults')
  const entry = await screen.findByRole('article')
  expect(within(within(entry).getByRole('region', { name: 'Task 9' })).getByText('Waits for a free slot: this job runs 8 tasks at a time.')).toBeTruthy()
  expect(within(entry).getByText('Max concurrency').nextElementSibling?.textContent).toBe('8')
  await waitFor(() => expect((screen.getByRole('spinbutton', { name: 'Max concurrency' }) as HTMLInputElement).value).toBe('8'))
  cleanup()
  renderAt(imageModelPath)
  await editorFor(imageModel)
  expect((screen.getByRole('spinbutton', { name: 'Max concurrency' }) as HTMLInputElement).value).toBe('8')
})

test('[SP-GEVANNI-88] a job that does not say how many times it runs is shown and edited with the service’s default of one iteration, and a new job starts at it, all three read from the one default the WebUI holds', async () => {
  expect(DEFAULT_ITERATIONS).toBe(1)
  const item = trial('once')
  delete item.job!.iterations
  mockApi([item])
  renderAt('/jobs/once')
  const entry = await screen.findByRole('article')
  expect(within(entry).getByText('Iterations').nextElementSibling?.textContent).toBe(String(DEFAULT_ITERATIONS))
  await waitFor(() => expect((screen.getByRole('spinbutton', { name: 'Iterations' }) as HTMLInputElement).value).toBe(String(DEFAULT_ITERATIONS)))
  cleanup()
  renderAt(imageModelPath)
  await editorFor(imageModel)
  expect((screen.getByRole('spinbutton', { name: 'Iterations' }) as HTMLInputElement).value).toBe(String(DEFAULT_ITERATIONS))
})

test('[SP-GEVANNI-128] the result page shows the job ID cut to the breadcrumb’s eight characters, with the whole ID in its title', async () => {
  const id = '1c7b1c6be04f416f8cd1c4f3ef66c7f9'
  mockApi([record(id, 'fal', imageModel, 'image/png')])
  renderAt(`/jobs/${id}`)
  const entry = await screen.findByRole('article')
  expect(within(entry).queryByText(id)).toBeNull()
  expect(within(entry).getByText('Job 1c7b1c6b').getAttribute('title')).toBe(id)
  expect(within(screen.getByRole('navigation', { name: 'Current location' })).getByText('Job 1c7b1c6b').getAttribute('title')).toBe(id)
})
