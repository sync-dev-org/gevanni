import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { dottedModel, editModel, imageModel, mockApi, renderAt, speechModel, trial } from './testApi'
import type { Trial } from './types'

afterEach(() => { vi.unstubAllGlobals() })

// A job of a provider and model, accepted at the given time.
function used(id: string, provider: string, model: string, acceptedAt: string): Trial {
  const item = trial(id, 'completed', acceptedAt)
  item.provider = provider
  item.job!.app_id = model
  return item
}
// The history as the service lists it, newest first. openai was used last, then fal, then gemini.
const history = () => [
  used('luna-new', 'openai', 'gpt-6-luna', '2026-11-30T04:00:00Z'),
  used('image-new', 'fal', imageModel, '2026-11-30T03:00:00Z'),
  used('dotted', 'gemini', dottedModel, '2026-11-30T02:00:00Z'),
  used('image-old', 'fal', imageModel, '2026-11-29T01:00:00Z'),
  used('speech', 'fal', speechModel, '2026-11-28T01:00:00Z'),
  used('luna-old', 'openai', 'gpt-6-luna', '2026-11-27T01:00:00Z'),
]
const groups = (list: HTMLElement) => within(list).queryAllByRole('heading', { level: 3 }).map(heading => heading.textContent)
const rows = (list: HTMLElement) => within(list).queryAllByRole('link')
const hrefs = (list: HTMLElement) => rows(list).map(row => row.getAttribute('href'))
const usedAt = (row: HTMLElement) => row.querySelector('time')?.getAttribute('dateTime') ?? null

// Opens the Models screen once it shows the given number of provider groups.
async function openModels(path = '/models', shown = 3) {
  renderAt(path)
  const list = await screen.findByRole('region', { name: 'Models by provider' })
  await waitFor(() => expect(groups(list)).toHaveLength(shown))
  return list
}

test('[SP-GEVANNI-135] the Models screen starts with every provider closed, newest use first, and its rows count each model\'s jobs and last use from the history', async () => {
  mockApi(history())
  const list = await openModels()
  expect(screen.getByRole('heading', { level: 1 }).textContent).toMatch(/^Models/)
  expect(groups(list)).toEqual([expect.stringMatching(/^openai/), expect.stringMatching(/^fal/), expect.stringMatching(/^gemini/)])
  const triggers = within(list).getAllByRole('button')
  expect(triggers.map(trigger => trigger.getAttribute('aria-expanded'))).toEqual(['false', 'false', 'false'])
  expect(rows(list)).toHaveLength(0)

  await userEvent.click(triggers[1])
  await waitFor(() => expect(hrefs(list)).toEqual([`/models/fal/${imageModel}`, `/models/fal/${speechModel}`, `/models/fal/${editModel}`]))
  const [image, speech, edit] = rows(list)
  expect(image.textContent).toContain('2 jobs')
  expect(usedAt(image)).toBe('2026-11-30T03:00:00Z')
  expect(within(image).getByText('fal')).toBeTruthy()
  expect(speech.textContent).toContain('1 job')
  expect(usedAt(speech)).toBe('2026-11-28T01:00:00Z')
  expect(edit.textContent).toContain('0 jobs')
  expect(within(edit).getByText('Not used yet')).toBeTruthy()
  expect(usedAt(edit)).toBeNull()

  await userEvent.click(triggers[0])
  await waitFor(() => expect(hrefs(list)).toContain('/models/openai/gpt-6-luna'))
  const luna = rows(list).find(row => row.getAttribute('href') === '/models/openai/gpt-6-luna')!
  expect(luna.textContent).toContain('2 jobs')
  expect(usedAt(luna)).toBe('2026-11-30T04:00:00Z')
  expect(hrefs(list).indexOf('/models/openai/gpt-6-luna')).toBeLessThan(hrefs(list).indexOf('/models/openai/gpt-6.2-astra'))

  await userEvent.click(image)
  expect(window.location.pathname).toBe(`/models/fal/${imageModel}`)
  expect(await within(await screen.findByRole('form', { name: 'Job editor' })).findByRole('heading', { name: imageModel })).toBeTruthy()
})

test('[SP-GEVANNI-135] searching and the provider chips show only the matching models, in opened groups', async () => {
  mockApi(history())
  const list = await openModels()
  const search = screen.getByRole('searchbox', { name: 'Search models' })
  await userEvent.type(search, 'STT')
  expect(hrefs(list)).toEqual([`/models/fal/${speechModel}`])
  expect(groups(list)).toEqual([expect.stringMatching(/^fal/)])
  expect(window.location.search).toBe('?q=STT')
  await userEvent.clear(search)
  await userEvent.type(search, 'gemini')
  expect(hrefs(list)).toEqual([`/models/gemini/${dottedModel}`, '/models/gemini/gemini-nano-banana-2.1'])
  await userEvent.clear(search)
  await userEvent.type(search, 'fal edit')
  expect(hrefs(list)).toEqual([`/models/fal/${editModel}`])
  await userEvent.clear(search)
  await userEvent.type(search, 'no such model')
  expect(rows(list)).toHaveLength(0)
  expect(within(list).getByText('No models match.')).toBeTruthy()
  // Without words the groups are closed again.
  await userEvent.clear(search)
  expect(groups(list)).toHaveLength(3)
  expect(rows(list)).toHaveLength(0)

  const chips = screen.getByRole('group', { name: 'Filter by provider' })
  expect(within(chips).getAllByRole('button').map(chip => chip.textContent)).toEqual(['fal', 'openai', 'gemini'])
  await userEvent.click(within(chips).getByRole('button', { name: 'openai' }))
  expect(within(chips).getByRole('button', { name: 'openai' }).getAttribute('aria-pressed')).toBe('true')
  expect(groups(list)).toEqual([expect.stringMatching(/^openai/)])
  expect(hrefs(list)).toEqual(['/models/openai/gpt-6-luna', '/models/openai/gpt-6.2-astra'])
  await userEvent.click(within(chips).getByRole('button', { name: 'gemini' }))
  expect(groups(list)).toEqual([expect.stringMatching(/^openai/), expect.stringMatching(/^gemini/)])
  expect(hrefs(list)).toHaveLength(4)
  await userEvent.type(search, 'luna')
  expect(hrefs(list)).toEqual(['/models/openai/gpt-6-luna'])
  await userEvent.click(within(chips).getByRole('button', { name: 'openai' }))
  expect(within(chips).getByRole('button', { name: 'openai' }).getAttribute('aria-pressed')).toBe('false')
  expect(rows(list)).toHaveLength(0)
  expect(within(list).getByText('No models match.')).toBeTruthy()
})

test('[SP-GEVANNI-135] the Models screen opened with words in its URL shows them narrowed, and the browser\'s back returns to them', async () => {
  mockApi(history())
  const list = await openModels('/models?q=kotoba', 1)
  expect((screen.getByRole('searchbox', { name: 'Search models' }) as HTMLInputElement).value).toBe('kotoba')
  expect(hrefs(list)).toEqual([`/models/fal/${speechModel}`])
  await userEvent.click(rows(list)[0])
  expect(window.location.pathname).toBe(`/models/fal/${speechModel}`)
  await act(async () => { window.history.back() })
  await waitFor(() => expect(window.location.pathname).toBe('/models'))
  const back = await screen.findByRole('region', { name: 'Models by provider' })
  await waitFor(() => expect(hrefs(back)).toEqual([`/models/fal/${speechModel}`]))
  expect((screen.getByRole('searchbox', { name: 'Search models' }) as HTMLInputElement).value).toBe('kotoba')
})
