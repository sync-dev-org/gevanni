import { act, cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { TrialHistory } from './TrialHistory'
import { trial } from './testApi'
import type { Trial } from './types'

afterEach(() => { vi.useRealTimers() })

// When the service began generating a processing task: its attempt's `started_at` (SP-GEVANNI-90).
const started = '2026-11-30T01:02:00Z'
// A job in the given state, with one task in each given task state as the service last recorded it.
function job(status: string, ...states: string[]): Trial {
  const item = trial('active', status)
  item.tasks = states.map((status, index) => ({
    number: index + 1, label: null, status, error: null, artifacts: [], provider_result: null,
    attempts: status === 'waiting' || status === 'not_submitted' ? [] : [{ started_at: started }],
  }))
  return item
}
// A job the service is working on, with at most `limit` tasks at a time and one task in each given state.
function running(limit: number, ...states: string[]): Trial {
  const item = job('running', ...states)
  item.job!.max_concurrency = limit
  return item
}
function show(item: Trial) {
  render(<MemoryRouter><TrialHistory trials={[item]} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
}
const task = (number: number) => screen.getByRole('region', { name: `Task ${number}` })

test('[SP-GEVANNI-90] a processing task shows how long it has been generating, over a progress bar that claims no amount', async () => {
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] })
  vi.setSystemTime(Date.parse(started) + 65_000)
  show(running(1, 'in_progress', 'waiting'))
  const bar = within(task(1)).getByRole('progressbar')
  expect(bar.hasAttribute('aria-valuenow')).toBe(false)
  expect(bar.getAttribute('aria-valuetext')).toBe('Generating for 1 min 5 s')
  expect(within(task(1)).getByText('1 min 5 s')).toBeTruthy()
  await act(async () => { vi.advanceTimersByTime(1000) })
  expect(within(task(1)).getByText('1 min 6 s')).toBeTruthy()
  expect(within(task(2)).queryByRole('progressbar')).toBeNull()
  expect(within(task(2)).queryByText(/\d+ s$/)).toBeNull()
})

test('[SP-GEVANNI-90] a waiting task says why it waits: this job already runs its limit of tasks at a time, or the service has not started it', () => {
  show(running(1, 'in_progress', 'waiting'))
  expect(within(task(2)).getByText('Waits for a free slot: this job runs 1 task at a time.')).toBeTruthy()
  expect(within(task(1)).queryByText(/^Waits/)).toBeNull()
  cleanup()
  show(running(3, 'in_progress', 'waiting'))
  expect(within(task(2)).getByText('Waits for the service to start it.')).toBeTruthy()
})

test('[SP-GEVANNI-90] processing, waiting and never-sent tasks carry three different status tones, a processing task the tone of its processing job', () => {
  show(running(1, 'in_progress', 'waiting', 'not_submitted'))
  const tone = (number: number, label: string) => within(task(number)).getByText(label).getAttribute('data-tone')
  const tones = [tone(1, 'Processing'), tone(2, 'Waiting'), tone(3, 'Not submitted')]
  expect(new Set(tones).size).toBe(3)
  const job = screen.getAllByText('Processing').find(element => element.classList.contains('ui-status'))!
  expect(job.classList.contains(`ui-status-${tones[0]}`)).toBe(true)
})

// The state each task shows beside its number.
const taskStatus = (number: number) => task(number).querySelector('.task-status')!

test('[SP-GEVANNI-90] once the service no longer processes an interrupted job, its tasks last recorded as processing or waiting read Interrupted in the interrupted job’s tone', () => {
  show(job('interrupted', 'running', 'in_progress', 'waiting', 'completed'))
  const badge = screen.getAllByText('Interrupted').find(element => element.classList.contains('ui-status'))!
  for (const number of [1, 2, 3]) {
    expect(taskStatus(number).textContent).toBe('Interrupted')
    expect(badge.classList.contains(`ui-status-${taskStatus(number).getAttribute('data-tone')}`)).toBe(true)
  }
  expect(taskStatus(4).textContent).toBe('Completed')
  expect(screen.queryByText('Processing')).toBeNull()
  expect(screen.queryByText('Waiting')).toBeNull()
  expect(screen.queryByRole('progressbar')).toBeNull()
})

test('[SP-GEVANNI-90] a task left processing in a partly failed job the service no longer processes reads Interrupted', () => {
  show(job('partial_failure', 'completed', 'failed', 'in_progress'))
  expect(taskStatus(3).textContent).toBe('Interrupted')
  expect(taskStatus(2).textContent).toBe('Failed')
})

test('[SP-GEVANNI-90] while the service processes a job, its processing and waiting tasks keep reading Processing and Waiting', () => {
  show(running(3, 'running', 'in_progress', 'waiting'))
  expect([1, 2, 3].map(number => taskStatus(number).textContent)).toEqual(['Processing', 'Processing', 'Waiting'])
})
