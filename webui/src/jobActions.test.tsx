import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { RJSFSchema } from '@rjsf/utils'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { TrialEntry, TrialHistory } from './TrialHistory'
import { chooseJobAction, imageModel, imageModelPath, jobMenuItems, mockApi, openJobMenu, renderAt, trial } from './testApi'
import type { Task, Trial } from './types'

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

// A job whose tasks ended in `states`, one task each. A completed task holds an image; a failed one, its failure.
function jobOf(id: string, status: string, states: string[]): Trial {
  const item = trial(id, status)
  const image = trial(id).tasks[0]
  item.tasks = states.map((state, index): Task => ({
    ...image, number: index + 1, status: state,
    artifacts: state === 'completed' ? [{ ...image.artifacts[0], url: `/api/jobs/${id}/tasks/${index + 1}/artifacts/1` }] : [],
    error: state === 'failed' ? { type: 'api_error', message: 'Refused' } : null,
  }))
  return item
}

// The model page's history of one job, as it lists each job with the way to its result page.
function showInHistory(item: Trial, schema?: RJSFSchema) {
  render(<MemoryRouter><TrialHistory trials={[item]} schema={schema} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
  return screen.getByRole('article')
}

test('[SP-GEVANNI-90] a job’s slate shows Reuse settings and Export job JSON, and holds its other operations in the job menu', () => {
  const job = showInHistory(jobOf('partly', 'partial_failure', ['completed', 'failed', 'completed']))
  expect(within(job).getByRole('button', { name: 'Reuse settings' })).toBeTruthy()
  expect(within(job).getByRole('button', { name: 'Export job JSON' })).toBeTruthy()
  expect(within(job).queryByRole('link', { name: 'Open result' })).toBeNull()
  for (const name of [/^Retry/, 'Cancel', 'Remove', 'Fetch results']) expect(within(job).queryByRole('button', { name })).toBeNull()
})

test.each([
  ['completed', ['completed'], ['Open result', 'Remove']],
  ['partial_failure', ['completed', 'failed', 'completed'], ['Open result', 'Retry unfinished tasks (1)', 'Remove']],
  ['failed', ['failed', 'failed'], ['Open result', 'Retry unfinished tasks (2)', 'Remove']],
  ['cancelled', ['completed', 'cancelled', 'cancelled'], ['Open result', 'Retry unfinished tasks (2)', 'Remove']],
  ['running', ['completed', 'in_progress', 'waiting'], ['Open result', 'Cancel']],
  ['interrupted', ['completed', 'in_progress'], ['Open result', 'Fetch results', 'Retry unfinished tasks (1)', 'Cancel', 'Remove']],
])('[SP-GEVANNI-90] the menu of a %s job offers only the operations its state allows, and Retry unfinished tasks counts the unfinished tasks it sends again', async (status, states, offered) => {
  const job = showInHistory(jobOf('job', status, states))
  expect(await jobMenuItems(job)).toEqual(offered)
})

test('[SP-GEVANNI-128] on a job’s result page the job menu leaves out Open result, the page it is on', async () => {
  render(<MemoryRouter><TrialEntry trial={jobOf('here', 'partial_failure', ['completed', 'failed'])} busy={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
  expect(await jobMenuItems(screen.getByRole('article'))).toEqual(['Retry unfinished tasks (1)', 'Remove'])
})

test('[SP-GEVANNI-90] the job menu’s button says it opens a menu, and the menu opens under the button with their right edges in line', async () => {
  const job = showInHistory(trial('placed'))
  const button = within(job).getByRole('button', { name: 'Open job menu' })
  expect(button.getAttribute('aria-haspopup')).toBe('menu')
  const menu = await openJobMenu(job)
  expect(button.getAttribute('aria-expanded')).toBe('true')
  expect(menu.getAttribute('data-side')).toBe('bottom')
  expect(menu.getAttribute('data-align')).toBe('end')
})

test('[SP-GEVANNI-90] the job menu’s button sits beside the slate’s heading, ahead of the line under it and of the two operations', () => {
  const job = showInHistory(trial('beside'))
  const button = within(job).getByRole('button', { name: 'Open job menu' })
  const follows = (earlier: Element, later: Element) => Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING)
  expect(follows(within(job).getByRole('heading', { level: 3 }), button)).toBe(true)
  expect(follows(button, within(job).getByText('fal'))).toBe(true)
  expect(follows(button, within(job).getByRole('button', { name: 'Reuse settings' }))).toBe(true)
})

test('[SP-GEVANNI-90] with no room under its button, the job menu opens above it', async () => {
  vi.stubGlobal('innerHeight', 800)
  vi.stubGlobal('innerWidth', 1440)
  for (const [name, value] of [['clientHeight', 800], ['clientWidth', 1440]] as const) {
    vi.spyOn(document.documentElement, name, 'get').mockReturnValue(value)
  }
  const job = showInHistory(trial('low'))
  const button = within(job).getByRole('button', { name: 'Open job menu' })
  // The button sits at the foot of the window, and the menu is 200 px tall.
  vi.spyOn(button, 'getBoundingClientRect').mockReturnValue(DOMRect.fromRect({ x: 600, y: 760, width: 32, height: 32 }))
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (this: HTMLElement) { return this.getAttribute('role') === 'menu' ? 200 : 0 })
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) { return this.getAttribute('role') === 'menu' ? 200 : 0 })
  const menu = await openJobMenu(job)
  await waitFor(() => expect(menu.getAttribute('data-side')).toBe('top'))
  expect(menu.getAttribute('data-align')).toBe('end')
})

test.each([
  ['Keep', (question: HTMLElement) => userEvent.click(within(question).getByRole('button', { name: 'Keep' }))],
  ['Escape', () => userEvent.keyboard('{Escape}')],
])('[SP-GEVANNI-90] closing the Remove question with %s returns focus to the “…” button of the job’s menu', async (_way, close) => {
  render(<MemoryRouter><TrialHistory trials={[trial('first'), trial('second')]} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
  const second = screen.getAllByRole('article')[1]
  await chooseJobAction(second, 'Remove')
  const question = await screen.findByRole('alertdialog', { name: 'Remove this job?' })
  await close(question)
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
  // Focus is back on the button that opened the menu, not left on the page's body or moved to another job's button.
  await waitFor(() => expect(document.activeElement).toBe(within(second).getByRole('button', { name: 'Open job menu' })))
})

test('[SP-GEVANNI-90] Open result in the job menu opens the job’s result page', async () => {
  mockApi([trial('picked')])
  renderAt(imageModelPath)
  await chooseJobAction(await screen.findByRole('article'), 'Open result')
  await waitFor(() => expect(window.location.pathname).toBe('/jobs/picked'))
})

// An image model's parameters: the prompt is the text the form writes over several lines.
const imageSchema = { type: 'object', properties: { prompt: { type: 'string', title: 'Prompt', ui: { field: 'textarea' } }, seed: { type: 'integer', title: 'Seed' } } } as RJSFSchema
// A song model's parameters, without a prompt: its lyrics are the first text the form writes over several lines.
const songSchema = { type: 'object', properties: {
  voice: { type: 'string', title: 'Voice' },
  lyrics: { type: 'string', title: 'Lyrics', ui: { field: 'textarea' } },
  style: { type: 'string', title: 'Style', ui: { field: 'textarea' } },
} } as RJSFSchema

// The slate's heading, and the element that names the model in the slate.
function slate(job: HTMLElement) {
  const heading = within(job).getByRole('heading', { level: 3 })
  const names = within(job).getAllByText(imageModel).filter(element => !element.closest('[hidden]'))
  return { heading: heading.textContent, names }
}

test('[SP-GEVANNI-128] a job’s slate is headed by the first line of its prompt, and names the model only in the small line under it', () => {
  const item = trial('lighthouse')
  item.job!.parameters = { prompt: '\n  Lighthouse on a basalt cliff at dusk  \nlong exposure', seed: 7 }
  const { heading, names } = slate(showInHistory(item, imageSchema))
  expect(heading).toBe('Lighthouse on a basalt cliff at dusk')
  expect(names).toHaveLength(1)
  expect(names[0].closest('h1, h2, h3, h4, h5, h6')).toBeNull()
  expect(names[0].compareDocumentPosition(screen.getByRole('heading', { level: 3 })) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy()
})

test('[SP-GEVANNI-128] the slate of a model without a prompt is headed by the first line of the first text its schema writes over several lines', () => {
  const song = trial('song')
  song.job!.parameters = { voice: 'Kore', lyrics: 'Verse one\nVerse two', style: 'Warm and slow' }
  expect(slate(showInHistory(song, songSchema)).heading).toBe('Verse one')
})

test('[SP-GEVANNI-128] a job that sent no prompt text is headed by its model’s name, which the line under it does not repeat', () => {
  const item = trial('silent')
  item.job!.parameters = { prompt: '  ', seed: 7 }
  const { heading, names } = slate(showInHistory(item, imageSchema))
  expect(heading).toBe(imageModel)
  expect(names).toHaveLength(1)
})
