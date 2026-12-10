import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { imageModel, json, mockApi, renderAt, trial } from './testApi'
import type { Artifact, Failure, Task, Trial } from './types'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

function output(id: string, task: number, number: number, mime: string): Artifact {
  return { number, digest: `sha256:${String(number % 10).repeat(64)}`, mime_type: mime, size_bytes: 9, url: `/api/jobs/${id}/tasks/${task}/artifacts/${number}` }
}
// A task of a job, finished with the given artifacts, or failed with the given failure record.
function task(number: number, artifacts: Artifact[], error: Failure | null = null): Task {
  return { number, label: null, status: error ? 'failed' : 'completed', error, artifacts, provider_result: null }
}
function job(id: string, status: string, tasks: Task[], parameters: Record<string, unknown> = { prompt: 'A kingfisher' }): Trial {
  const item = trial(id, status)
  item.job!.parameters = parameters
  item.tasks = tasks
  return item
}
const original = (artifact: string) => `/api/jobs/${artifact}`
const reduced = (artifact: string) => `/api/jobs/${artifact}/thumbnail`

// The history's tiles, in the order of the records, once all of them are shown.
async function tilesOf(count: number) {
  const history = await screen.findByRole('region', { name: /^History/ })
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(count))
  return { history, tiles: within(history).getAllByRole('link') }
}
// Every URL an element in the area loads or links to.
function urls(area: HTMLElement) {
  return [...area.querySelectorAll('[src], [srcset], [href]')].flatMap(element => ['src', 'srcset', 'href'].map(name => element.getAttribute(name)).filter(Boolean))
}
const sources = (tile: HTMLElement) => [...tile.querySelectorAll('img')].map(image => image.getAttribute('src'))

test('[SP-GEVANNI-141] a video job’s tile asks the service for the reduced image of the video, never the video itself, and names the kind when no reduced image returns', async () => {
  const api = mockApi([job('clip', 'completed', [task(1, [output('clip', 1, 1, 'video/mp4')])])])
  renderAt('/')
  const { history, tiles: [clip] } = await tilesOf(1)
  expect(sources(clip)).toEqual([reduced('clip/tasks/1/artifacts/1')])
  expect(urls(history)).not.toContain(original('clip/tasks/1/artifacts/1'))
  expect(api.mock.calls.map(([url]) => String(url))).not.toContain(original('clip/tasks/1/artifacts/1'))
  expect(clip.querySelector('video')).toBeNull()

  fireEvent.error(clip.querySelector('img')!)
  await waitFor(() => expect(clip.querySelector('img')).toBeNull())
  expect(within(clip).getByText('Video')).toBeTruthy()
})

test('[SP-GEVANNI-128] a job with several artifacts shows the reduced images of up to four of them in a grid, images and videos first, and the number of its artifacts', async () => {
  mockApi([
    job('takes', 'completed', [1, 2, 3, 4, 5, 6].map(number => task(number, [output('takes', number, 1, 'image/png')]))),
    job('mixed', 'completed', [task(1, [output('mixed', 1, 1, 'application/json'), output('mixed', 1, 2, 'video/mp4'), output('mixed', 1, 3, 'image/webp')])]),
    job('single', 'completed', [task(1, [output('single', 1, 1, 'image/png')])]),
  ])
  renderAt('/')
  const { tiles: [takes, mixed, single] } = await tilesOf(3)
  expect(sources(takes)).toEqual([1, 2, 3, 4].map(number => reduced(`takes/tasks/${number}/artifacts/1`)))
  expect(within(takes).getByText('6 outputs')).toBeTruthy()
  expect(sources(mixed)).toEqual([reduced('mixed/tasks/1/artifacts/2'), reduced('mixed/tasks/1/artifacts/3')])
  expect(within(mixed).getByText('3 outputs')).toBeTruthy()
  // One artifact needs no count.
  expect(sources(single)).toHaveLength(1)
  expect(within(single).queryByText(/outputs?$/)).toBeNull()
})

test('[SP-GEVANNI-128] a tile names the kind of audio and JSON artifacts, and a finished job without artifacts says it has no output', async () => {
  mockApi([
    job('voice', 'completed', [task(1, [output('voice', 1, 1, 'audio/wav')]), task(2, [output('voice', 2, 1, 'audio/wav')])]),
    job('words', 'completed', [task(1, [output('words', 1, 1, 'application/json')])]),
    job('nothing', 'completed', [task(1, [])]),
  ])
  renderAt('/')
  const { tiles: [voice, words, nothing] } = await tilesOf(3)
  expect(sources(voice)).toEqual([])
  expect(within(voice).getByText('Audio')).toBeTruthy()
  expect(within(voice).getByText('2 outputs')).toBeTruthy()
  expect(sources(words)).toEqual([])
  expect(within(words).getByText('JSON')).toBeTruthy()
  expect(within(nothing).getByText('No output')).toBeTruthy()
})

test('[SP-GEVANNI-128] a tile shows the first two lines of the job’s prompt, with the model’s name and the time the job was accepted', async () => {
  mockApi([job('lines', 'completed', [task(1, [output('lines', 1, 1, 'image/png')])], { prompt: 'A heron at dawn\nmist over the reeds\nshot on 35 mm film' })])
  renderAt('/')
  const { tiles: [lines] } = await tilesOf(1)
  expect(lines.textContent).toContain('A heron at dawn')
  expect(lines.textContent).toContain('mist over the reeds')
  expect(lines.textContent).not.toContain('shot on 35 mm film')
  expect(lines.textContent).toContain(imageModel)
  expect(lines.querySelector('time')?.getAttribute('dateTime')).toBe('2026-11-30T01:02:00Z')
})

test('[SP-GEVANNI-128] for a model without a prompt field, a tile shows the first text field the model’s schema writes over several lines', async () => {
  const song = 'mureka/v8/generate/song'
  const schema = {
    type: 'object',
    properties: {
      voice: { type: 'string', title: 'Voice', ui: { important: true } },
      lyrics: { anyOf: [{ type: 'string' }, { type: 'null' }], title: 'Lyrics', ui: { field: 'textarea' } },
      style: { type: 'string', title: 'Style', ui: { field: 'textarea' } },
    },
  }
  const record = job('song', 'completed', [task(1, [output('song', 1, 1, 'audio/mpeg')])], { voice: 'Kore', lyrics: 'Paper boats\non the rain\nall night long', style: 'Warm and slow' })
  record.job!.app_id = song
  mockApi([record], url => url === `/api/providers/fal/schema?model=${encodeURIComponent(song)}` ? json(schema) : undefined)
  renderAt('/')
  const { tiles: [tile] } = await tilesOf(1)
  await waitFor(() => expect(tile.textContent).toContain('Paper boats'))
  expect(tile.textContent).toContain('on the rain')
  expect(tile.textContent).not.toContain('all night long')
  expect(tile.textContent).not.toContain('Kore')
  expect(tile.textContent).not.toContain('Warm and slow')
})

test('[SP-GEVANNI-128] a tile shows the job’s state only when the job is not completed', async () => {
  mockApi([
    job('done', 'completed', [task(1, [output('done', 1, 1, 'image/png')])]),
    job('part', 'partial_failure', [task(1, [output('part', 1, 1, 'image/png')]), task(2, [], { type: 'generation_error', message: 'No image came back.' })]),
    job('broken', 'failed', [task(1, [], { type: 'generation_error', message: 'No image came back.' })]),
    job('stopped', 'interrupted', [{ ...task(1, []), status: 'in_progress' }]),
    job('active', 'running', [{ ...task(1, []), status: 'in_progress' }]),
  ])
  renderAt('/')
  const { tiles: [done, part, broken, stopped, active] } = await tilesOf(5)
  expect(within(done).queryByText('Completed')).toBeNull()
  expect(within(part).getByText('Partly failed')).toBeTruthy()
  expect(within(broken).getByText('Failed')).toBeTruthy()
  expect(within(stopped).getByText('Interrupted')).toBeTruthy()
  expect(within(active).getByText('Processing')).toBeTruthy()
})

// The provider accepted the generation, then reading its state failed with an HTTP error.
const acceptedThenRejected: Failure = {
  type: 'accepted_interaction', message: 'An accepted interaction could not be processed', status: 'in_progress',
  cause: { type: 'api_error', status_code: 503, message: 'The model is overloaded. Please try again later.' },
}
test('[SP-GEVANNI-128] a tile of a job with a failure shows the first sentence of the reason the failure gives', async () => {
  mockApi([
    job('blocked', 'failed', [task(1, [], { type: 'api_error', status_code: 400, message: 'The prompt was blocked by the safety filter (category: dangerous content). Rephrase the prompt and send it again.' })]),
    job('part', 'partial_failure', [task(1, [output('part', 1, 1, 'image/png')]), task(2, [], acceptedThenRejected), task(3, [], { type: 'generation_error', message: 'No image came back.' })]),
    job('bare', 'failed', [task(1, [], { type: 'api_error', status_code: 500 })]),
    job('invalid', 'failed', [task(1, [], { type: 'job_validation', issues: [{ location: ['parameters', 'image_urls'], message: 'Field required. Add one image.' }] })]),
  ])
  renderAt('/')
  const { tiles: [blocked, part, bare, invalid] } = await tilesOf(4)
  expect(blocked.textContent).toContain('The prompt was blocked by the safety filter (category: dangerous content).')
  expect(blocked.textContent).not.toContain('Rephrase')
  // The failure that caused the failure after acceptance is the reason; the first failed task gives it.
  expect(part.textContent).toContain('The model is overloaded.')
  expect(part.textContent).not.toContain('Please try again later')
  expect(part.textContent).not.toContain('An accepted interaction could not be processed')
  expect(part.textContent).not.toContain('No image came back')
  // A failure without a message of its own is named by its kind.
  expect(bare.textContent).toContain('The provider’s API returned an error')
  expect(invalid.textContent).toContain('Field required.')
  expect(invalid.textContent).not.toContain('Add one image')
})

// The attempts of a task, begun at the given times.
const attempts = (...starts: (string | null)[]) => starts.map(started_at => ({ started_at }))
// The history's tile at `index`, read again each time.
const tile = (index: number) => within(screen.getByRole('region', { name: /^History/ })).getAllByRole('link')[index]

test('[SP-GEVANNI-128] a processing job’s tile counts how long it has run, each second, from the earliest start among the latest attempts of the tasks the service is generating, as the result page counts their time, over a progress line, and a finished job’s tile shows neither', async () => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-11-30T01:04:10Z'))
  // The job was accepted at 01:02:00. Task 2 began its latest attempt at 01:03:20, after an earlier one, and task 3 at
  // 01:03:00. The completed task 1 and the waiting task 4, which a retry left with an earlier attempt, are not generating.
  mockApi([
    job('active', 'running', [
      { ...task(1, [output('active', 1, 1, 'image/png')]), attempts: attempts('2026-11-30T01:02:01Z') },
      { ...task(2, []), status: 'in_progress', attempts: attempts('2026-11-30T01:02:05Z', '2026-11-30T01:03:20Z') },
      { ...task(3, []), status: 'running', attempts: attempts('2026-11-30T01:03:00Z') },
      { ...task(4, []), status: 'waiting', attempts: attempts('2026-11-30T01:02:30Z') },
    ]),
    job('done', 'completed', [task(1, [output('done', 1, 1, 'image/png')])]),
  ])
  await act(async () => { renderAt('/') })
  expect(tile(0).textContent).toContain('1 min 10 s')
  expect(within(tile(0)).getByRole('progressbar').getAttribute('aria-valuetext')).toBe('Generating for 1 min 10 s')
  await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
  expect(tile(0).textContent).toContain('1 min 11 s')
  expect(within(tile(1)).queryByRole('progressbar')).toBeNull()
  expect(tile(1).textContent).not.toMatch(/\d+ (s|min|h)\b/)
  // The job's result page counts task 3, the task generating longest, from the same time.
  cleanup()
  await act(async () => { renderAt('/jobs/active') })
  expect(within(screen.getByRole('region', { name: 'Task 3' })).getByText('1 min 11 s')).toBeTruthy()
})

test('[SP-GEVANNI-128] a processing job’s tile shows no elapsed time while none of the tasks the service is generating has begun an attempt, and still shows its progress line', async () => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-11-30T01:04:10Z'))
  // Accepted at 01:02:00. The generating tasks have no attempt, or one without a start; only the waiting task has one.
  mockApi([job('starting', 'running', [
    { ...task(1, []), status: 'in_progress' },
    { ...task(2, []), status: 'in_progress', attempts: attempts(null) },
    { ...task(3, []), status: 'waiting', attempts: attempts('2026-11-30T01:02:30Z') },
  ])])
  await act(async () => { renderAt('/') })
  expect(tile(0).textContent).not.toMatch(/\d+ (s|min|h)\b/)
  expect(within(tile(0)).getByRole('progressbar').getAttribute('aria-valuetext')).toBe('Generating')
})
