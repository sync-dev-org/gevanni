import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { imageModelPath, json, mockApi, renderAt, trial } from './testApi'

afterEach(() => { vi.unstubAllGlobals() })

const deletes = (api: ReturnType<typeof mockApi>) => api.mock.calls.filter(([, init]) => init?.method === 'DELETE').map(([url]) => String(url))
const refusal = 'Job is running; its record cannot be deleted'

async function openTopPage(count: number) {
  renderAt('/')
  const history = await screen.findByRole('region', { name: /^History/ })
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(count))
  return history
}

test('[SP-GEVANNI-159] the top page removes the chosen jobs after confirming their number, with one deletion per job', async () => {
  const api = mockApi([trial('first'), trial('second'), trial('third')])
  const history = await openTopPage(3)
  // Until selection starts, the history looks as it did: no checkboxes.
  expect(within(history).queryAllByRole('checkbox')).toHaveLength(0)
  await userEvent.click(within(history).getByRole('button', { name: 'Select' }))
  await userEvent.click(within(history).getByRole('checkbox', { name: /job first$/ }))
  await userEvent.click(within(history).getByRole('checkbox', { name: /job third$/ }))
  expect(within(history).getByText('2 selected')).toBeTruthy()
  await userEvent.click(within(history).getByRole('button', { name: 'Remove selected' }))
  const question = await screen.findByRole('alertdialog', { name: 'Remove 2 jobs?' })
  expect(within(question).getByText(/leave the history/)).toBeTruthy()
  await userEvent.click(within(question).getByRole('button', { name: 'Remove 2 jobs' }))
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(1))
  expect(within(history).getByRole('link').getAttribute('href')).toBe('/jobs/second')
  expect(deletes(api).sort()).toEqual(['/api/jobs/first', '/api/jobs/third'])
  // Selection ends once every chosen job is gone.
  expect(within(history).queryAllByRole('checkbox')).toHaveLength(0)
})

test('[SP-GEVANNI-159] keeping the jobs in the confirmation sends no deletion and keeps the selection', async () => {
  const api = mockApi([trial('first'), trial('second')])
  const history = await openTopPage(2)
  await userEvent.click(within(history).getByRole('button', { name: 'Select' }))
  await userEvent.click(within(history).getByRole('checkbox', { name: /job second$/ }))
  await userEvent.click(within(history).getByRole('button', { name: 'Remove selected' }))
  await userEvent.click(within(await screen.findByRole('alertdialog', { name: 'Remove 1 job?' })).getByRole('button', { name: 'Keep' }))
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
  expect(deletes(api)).toEqual([])
  expect(within(history).getAllByRole('link')).toHaveLength(2)
  expect((within(history).getByRole('checkbox', { name: /job second$/ }) as HTMLInputElement).checked).toBe(true)
  // Done leaves selection without removing anything.
  await userEvent.click(within(history).getByRole('button', { name: 'Done' }))
  expect(within(history).queryAllByRole('checkbox')).toHaveLength(0)
  expect(deletes(api)).toEqual([])
})

test('[SP-GEVANNI-159] when the service refuses some deletions, the model page names each refused job and its reason, and the removed jobs leave the history', async () => {
  const api = mockApi([trial('done'), trial('live', 'running'), trial('old')], (url, init) =>
    url === '/api/jobs/live' && init?.method === 'DELETE' ? json({ error: { type: 'http_error', message: refusal } }, 409) : undefined)
  renderAt(imageModelPath)
  const history = await screen.findByRole('main', { name: /^History/ })
  await waitFor(() => expect(within(history).getAllByRole('article')).toHaveLength(3))
  expect(within(history).queryAllByRole('checkbox')).toHaveLength(0)
  await userEvent.click(within(history).getByRole('button', { name: 'Select' }))
  for (const id of ['done', 'live', 'old']) await userEvent.click(within(history).getByRole('checkbox', { name: new RegExp(`job ${id}$`) }))
  await userEvent.click(within(history).getByRole('button', { name: 'Remove selected' }))
  await userEvent.click(within(await screen.findByRole('alertdialog', { name: 'Remove 3 jobs?' })).getByRole('button', { name: 'Remove 3 jobs' }))
  await waitFor(() => expect(within(history).getAllByRole('article').map(row => row.getAttribute('data-trial-id'))).toEqual(['live']))
  expect(deletes(api).sort()).toEqual(['/api/jobs/done', '/api/jobs/live', '/api/jobs/old'])
  const alert = screen.getByRole('alert')
  expect(alert.textContent).toContain('1 job could not be removed')
  expect(alert.textContent).toContain('live')
  expect(alert.textContent).toContain(refusal)
  // The refused job stays chosen, so it can be removed again once it finishes.
  expect((within(history).getByRole('checkbox', { name: /job live$/ }) as HTMLInputElement).checked).toBe(true)
  expect(within(history).getByText('1 selected')).toBeTruthy()
})
