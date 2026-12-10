import { StrictMode } from 'react'
import { act, cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { chooseJobAction, imageModelPath, isJobList, jobMenuItems, json, mockApi, renderAt, trial } from './testApi'
import type { Trial } from './types'

function deferred() {
  let resolve!: (response: Response) => void
  let reject!: (error: Error) => void
  const promise = new Promise<Response>((accept, decline) => { resolve = accept; reject = decline })
  return { promise, resolve, reject }
}

// The job list as the service returns it: each item is the job's record, the same as reading the job by its ID
// (SP-GEVANNI-85), so the history is built from the list alone and a stale list stands for any stale read of a job.
function jobList(records: Trial[]) {
  return json({ jobs: records })
}

function ids() { return screen.queryAllByRole('article').map(row => row.getAttribute('data-trial-id')) }
function row(id: string) { return screen.getAllByRole('article').find(row => row.getAttribute('data-trial-id') === id)! }
function loading() { return (screen.getByRole('button', { name: 'Refresh' }) as HTMLButtonElement).disabled }
function getCount(api: ReturnType<typeof mockApi>, path: string) {
  const same = (url: string) => path === '/api/jobs' ? isJobList(url) : url === path
  return api.mock.calls.filter(([url, init]) => same(String(url)) && (!init?.method || init.method === 'GET')).length
}
function operationCount(api: ReturnType<typeof mockApi>, path: string, method = 'POST') {
  return api.mock.calls.filter(([url, init]) => String(url) === path && init?.method === method).length
}
async function click(name: string, trialId?: string) {
  await act(async () => { fireEvent.click((trialId ? within(row(trialId)) : screen).getByRole('button', { name })) })
}
// Removing a job asks first; the confirmation sends the deletion (SP-GEVANNI-90).
async function removeJob(trialId: string) {
  await chooseJobAction(row(trialId), 'Remove')
  await act(async () => { fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove job' })) })
}
async function tick(ms = 1500) { await act(async () => { await vi.advanceTimersByTimeAsync(ms) }) }
async function answer(gate: ReturnType<typeof deferred>, response: Response) { await act(async () => { gate.resolve(response) }) }
function replace(record: Trial, status: string) { Object.assign(record, trial(record.id, status, record.accepted_at)) }
async function generate() {
  await act(async () => { fireEvent.change(screen.getByRole('textbox', { name: /^Prompt/ }), { target: { value: 'A bird' } }) })
  await click('Generate')
}

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals() })

test('[SP-GEVANNI-85] a late initial list cannot remove an accepted trial or stop its updates', async () => {
  const old = trial('previous')
  const staleList = jobList([old])
  const gate = deferred()
  let held = false
  const records = [old]
  const api = mockApi(records, url => {
    if (!held && isJobList(url)) { held = true; return gate.promise }
    return undefined
  })
  await act(async () => { renderAt(imageModelPath) })
  await generate()
  await answer(gate, staleList)
  expect(ids()).toEqual(['submitted', 'previous'])
  const reads = getCount(api, '/api/jobs')
  await tick()
  expect(getCount(api, '/api/jobs')).toBeGreaterThan(reads)
  expect(operationCount(api, '/api/providers/fal/jobs')).toBe(1)
})

test('[SP-GEVANNI-86] a delayed manual refresh cannot restore a deleted trial', async () => {
  const record = trial('victim')
  const stale = jobList([record])
  const gate = deferred()
  let reads = 0
  const api = mockApi([record], url => isJobList(url) && ++reads === 2 ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath) })
  await click('Refresh')
  await removeJob('victim')
  expect(ids()).toEqual([])
  await answer(gate, stale)
  expect(ids()).toEqual([])
  expect(operationCount(api, '/api/jobs/victim', 'DELETE')).toBe(1)
})

test('[SP-GEVANNI-90] a delayed list with the interrupted trial cannot replace explicitly fetched results', async () => {
  const record = trial('recover', 'interrupted')
  const stale = jobList([record])
  const gate = deferred()
  let reads = 0
  const api = mockApi([record], url => isJobList(url) && ++reads === 2 ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath) })
  await click('Refresh')
  await chooseJobAction(row('recover'), 'Fetch results')
  await answer(gate, stale)
  expect(within(row('recover')).getAllByText('Completed', { exact: true })).toHaveLength(2)
  expect(within(row('recover')).getAllByRole('img')).toHaveLength(1)
  expect(operationCount(api, '/api/jobs/recover/fetch')).toBe(1)
})

test('[SP-GEVANNI-90] polling waits for a manual read, then keeps the completed results without polling again', async () => {
  const record = trial('slow', 'running')
  const stale = jobList([record])
  const gate = deferred()
  let reads = 0
  const api = mockApi([record], url => isJobList(url) && ++reads === 2 ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath) })
  await click('Refresh')
  replace(record, 'completed')
  await tick(6000)
  expect(getCount(api, '/api/jobs')).toBe(2)
  expect(loading()).toBe(true)
  await answer(gate, stale)
  await tick()
  expect(within(row('slow')).getAllByText('Completed', { exact: true })).toHaveLength(2)
  expect(within(row('slow')).getAllByRole('img')).toHaveLength(1)
  const doneReads = getCount(api, '/api/jobs')
  await tick(10000)
  expect(getCount(api, '/api/jobs')).toBe(doneReads)
})

test('[SP-GEVANNI-90] a late cancel response cannot overwrite results obtained by a later refresh', async () => {
  const record = trial('cancel-late', 'running')
  const stale = json(record)
  const gate = deferred()
  const api = mockApi([record], url => url === '/api/jobs/cancel-late/cancel' ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath) })
  await chooseJobAction(row('cancel-late'), 'Cancel')
  replace(record, 'completed')
  await click('Refresh')
  expect(within(row('cancel-late')).getAllByRole('img')).toHaveLength(1)
  await answer(gate, stale)
  expect(within(row('cancel-late')).getAllByText('Completed', { exact: true })).toHaveLength(2)
  expect(within(row('cancel-late')).getAllByRole('img')).toHaveLength(1)
  expect(operationCount(api, '/api/jobs/cancel-late/cancel')).toBe(1)
})

test('[SP-GEVANNI-90] a cancelled trial stays cancelled when an earlier poll finishes', async () => {
  const record = trial('cancelled', 'running')
  const stale = jobList([record])
  const gate = deferred()
  let reads = 0
  const api = mockApi([record], url => isJobList(url) && ++reads === 2 ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath) })
  await tick()
  await chooseJobAction(row('cancelled'), 'Cancel')
  await answer(gate, stale)
  expect(within(row('cancelled')).getAllByText('Cancelled', { exact: true })).toHaveLength(2)
  const doneReads = getCount(api, '/api/jobs')
  await tick(10000)
  expect(getCount(api, '/api/jobs')).toBe(doneReads)
})

test.each(['success', 'failure'] as const)('[SP-GEVANNI-90] an obsolete list %s cannot change the current loading or error', async outcome => {
  const record = trial('previous')
  const staleList = jobList([record])
  const old = deferred()
  const current = deferred()
  const records = [record]
  let lists = 0
  mockApi(records, url => {
    if (isJobList(url)) {
      lists++
      if (lists === 1) return old.promise
      if (lists === 2) return current.promise
    }
    return undefined
  })
  await act(async () => { renderAt(imageModelPath) })
  await generate()
  await act(async () => {
    if (outcome === 'failure') old.reject(new Error('obsolete request failed'))
    else old.resolve(staleList)
  })
  expect(loading()).toBe(true)
  expect(screen.queryByRole('alert')).toBeNull()
  await answer(current, jobList(records))
  expect(ids()).toEqual(['submitted', 'previous'])
  expect(loading()).toBe(false)
  expect(screen.queryByRole('alert')).toBeNull()
})

test('[SP-GEVANNI-90] operations on different trials can finish in reverse order without restoring deleted data', async () => {
  const a = trial('delete-a'), b = trial('fetch-b', 'interrupted')
  const staleList = jobList([a, b])
  const remove = deferred(), fetchResult = deferred(), list = deferred()
  const records = [a, b]
  let reads = 0
  const api = mockApi(records, (url, init) => {
    if (url === '/api/jobs/delete-a' && init?.method === 'DELETE') return remove.promise
    if (url === '/api/jobs/fetch-b/fetch') return fetchResult.promise
    if (isJobList(url) && ++reads === 2) return list.promise
    return undefined
  })
  await act(async () => { renderAt(imageModelPath) })
  await removeJob('delete-a')
  await chooseJobAction(row('fetch-b'), 'Fetch results')
  replace(b, 'completed')
  await answer(fetchResult, json(b))
  records.splice(0, 1)
  await answer(remove, new Response(null, { status: 204 }))
  await answer(list, staleList)
  expect(ids()).toEqual(['fetch-b'])
  expect(within(row('fetch-b')).getAllByRole('img')).toHaveLength(1)
  expect(operationCount(api, '/api/jobs/delete-a', 'DELETE')).toBe(1)
  expect(operationCount(api, '/api/jobs/fetch-b/fetch')).toBe(1)
})

test.each(['delete-409', 'cancel-network'] as const)('[SP-GEVANNI-90] %s keeps history and its error while running trials continue updating', async failure => {
  // A running job offers no Remove: the refused deletion is of a job the list shows failed, which the service has
  // started again since, while another job keeps running.
  const record = trial('keep', failure === 'delete-409' ? 'failed' : 'running')
  const message = failure === 'delete-409' ? 'Job is running; its record cannot be deleted' : 'Cancellation connection lost'
  const api = mockApi(failure === 'delete-409' ? [record, trial('live', 'running')] : [record], (url, init) => {
    if (failure === 'delete-409' && url === '/api/jobs/keep' && init?.method === 'DELETE') return json({ error: { type: 'http_error', message } }, 409)
    if (failure === 'cancel-network' && url === '/api/jobs/keep/cancel') return Promise.reject(new Error(message))
    return undefined
  })
  await act(async () => { renderAt(imageModelPath) })
  if (failure === 'delete-409') await removeJob('keep')
  else await chooseJobAction(row('keep'), 'Cancel')
  expect(ids()).toEqual(failure === 'delete-409' ? ['keep', 'live'] : ['keep'])
  expect(screen.getByRole('alert').textContent).toBe(message)
  replace(record, 'completed')
  await tick()
  expect(within(row('keep')).getAllByRole('img')).toHaveLength(1)
  expect(screen.getByRole('alert').textContent).toBe(message)
  expect(operationCount(api, failure === 'delete-409' ? '/api/jobs/keep' : '/api/jobs/keep/cancel', failure === 'delete-409' ? 'DELETE' : 'POST')).toBe(1)
})

test('[SP-GEVANNI-90] a failed refresh retains the displayed settings and artifacts', async () => {
  const record = trial('retained')
  let fail = false
  mockApi([record], url => fail && isJobList(url) ? json({ error: { type: 'http_error', message: 'Refresh failed' } }, 503) : undefined)
  await act(async () => { renderAt(imageModelPath) })
  fail = true
  await click('Refresh')
  expect(ids()).toEqual(['retained'])
  expect(within(row('retained')).getAllByRole('img')).toHaveLength(1)
  expect((within(row('retained')).getByRole('button', { name: 'Reuse settings' }) as HTMLButtonElement).disabled).toBe(false)
  expect(screen.getByRole('alert').textContent).toBe('Refresh failed')
  expect(loading()).toBe(false)
})

test('[SP-GEVANNI-90] a poll slower than its interval finishes before any further poll starts', async () => {
  const record = trial('slow-poll', 'running')
  const gate = deferred()
  let reads = 0
  const api = mockApi([record], url => isJobList(url) && ++reads === 2 ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath) })
  await tick()
  await tick(6000)
  expect(getCount(api, '/api/jobs')).toBe(2)
  replace(record, 'completed')
  await answer(gate, jobList([record]))
  expect(within(row('slow-poll')).getAllByRole('img')).toHaveLength(1)
  const readsAfterCompletion = getCount(api, '/api/jobs')
  await tick(10000)
  expect(getCount(api, '/api/jobs')).toBe(readsAfterCompletion)
})

test('[SP-GEVANNI-90] busy controls prevent sending the same trial operation twice', async () => {
  const record = trial('once', 'running')
  const gate = deferred()
  const api = mockApi([record], url => url === '/api/jobs/once/cancel' ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath) })
  await chooseJobAction(row('once'), 'Cancel')
  // While the cancellation is under way, the job's menu cannot be opened to send it again.
  const menu = within(row('once')).getByRole('button', { name: 'Open job menu' }) as HTMLButtonElement
  expect(menu.disabled).toBe(true)
  await act(async () => { fireEvent.click(menu) })
  expect(screen.queryByRole('menu')).toBeNull()
  expect(operationCount(api, '/api/jobs/once/cancel')).toBe(1)
  replace(record, 'cancelled')
  await answer(gate, json(record))
  // The cancelled job has nothing left to cancel; its other operations are no longer busy.
  expect(await jobMenuItems(row('once'))).toEqual(['Open result', 'Retry unfinished tasks (1)', 'Remove'])
})

test('[SP-GEVANNI-90] unmount stops a delayed list without starting further requests', async () => {
  const record = trial('unmounted', 'running')
  const gate = deferred()
  const api = mockApi([record], url => isJobList(url) ? gate.promise : undefined)
  let unmount!: () => void
  await act(async () => { unmount = renderAt(imageModelPath).unmount })
  unmount()
  const reads = api.mock.calls.length
  await answer(gate, jobList([record]))
  await tick(10000)
  expect(api.mock.calls).toHaveLength(reads)
  expect(screen.queryByRole('article')).toBeNull()
})

test('[SP-GEVANNI-90] an operation finishing after unmount does not restart history requests', async () => {
  const record = trial('unmounted-action', 'running')
  const gate = deferred()
  const api = mockApi([record], url => url === '/api/jobs/unmounted-action/cancel' ? gate.promise : undefined)
  let unmount!: () => void
  await act(async () => { unmount = renderAt(imageModelPath).unmount })
  await chooseJobAction(row('unmounted-action'), 'Cancel')
  unmount()
  const reads = api.mock.calls.length
  await answer(gate, json(trial('unmounted-action', 'cancelled')))
  await tick(10000)
  expect(api.mock.calls).toHaveLength(reads)
})

test('[SP-GEVANNI-90] a submission accepted after unmount does not restart history requests', async () => {
  const gate = deferred()
  const api = mockApi([], url => url === '/api/providers/fal/jobs' ? gate.promise : undefined)
  let unmount!: () => void
  await act(async () => { unmount = renderAt(imageModelPath).unmount })
  await generate()
  unmount()
  const reads = api.mock.calls.length
  await answer(gate, json({ id: 'accepted-after-unmount', status_url: '/api/jobs/accepted-after-unmount' }, 202))
  expect(api.mock.calls).toHaveLength(reads)
})

test('[SP-GEVANNI-90] StrictMode cleanup prevents its earlier initial response from overwriting the current history', async () => {
  const obsolete = trial('obsolete'), current = trial('current')
  const gate = deferred()
  let lists = 0
  mockApi([current], url => isJobList(url) && ++lists === 1 ? gate.promise : undefined)
  await act(async () => { renderAt(imageModelPath, app => <StrictMode>{app}</StrictMode>) })
  expect(ids()).toEqual(['current'])
  await answer(gate, jobList([obsolete]))
  expect(ids()).toEqual(['current'])
  expect(screen.queryByRole('alert')).toBeNull()
})

test('[SP-GEVANNI-90] a running trial resumes polling across service downtime and shows recovered artifacts without reloading', async () => {
  const record = trial('restarted', 'running')
  let offline = false
  const api = mockApi([record], url => offline && url.startsWith('/api/jobs') ? Promise.reject(new Error('Service unavailable')) : undefined)
  await act(async () => { renderAt(imageModelPath) })
  offline = true
  await tick()
  expect(screen.getByRole('alert').textContent).toBe('Service unavailable')
  await tick()
  const failedReads = getCount(api, '/api/jobs')
  offline = false
  replace(record, 'completed')
  await tick()
  expect(getCount(api, '/api/jobs')).toBeGreaterThan(failedReads)
  expect(within(row('restarted')).getAllByRole('img')).toHaveLength(1)
  expect(within(row('restarted')).getAllByText('Completed', { exact: true })).toHaveLength(2)
})
