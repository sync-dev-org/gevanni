import { act, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { imageModelPath, mockApi, renderAt, trial } from './testApi'
import type { Failure, Trial } from './types'

afterEach(() => { vi.unstubAllGlobals() })

// A job whose only task failed with the given failure record, as the REST API returns it (SP-GEVANNI-66, 74).
function failed(id: string, error: Failure): Trial {
  const item = trial(id, 'failed')
  item.tasks[0].status = 'failed'
  item.tasks[0].error = error
  item.tasks[0].provider_result = null
  return item
}

// The provider accepted the generation, then reading its state failed with an HTTP error (`error_payload` of an
// `AcceptedInteractionError` around an `APIError`).
const acceptedThenRejected: Failure = {
  type: 'accepted_interaction',
  message: 'An accepted interaction could not be processed',
  status: 'in_progress',
  request_id: 'interactions/omni-7f3a',
  cause: {
    type: 'api_error',
    status_code: 503,
    code: 'UNAVAILABLE',
    message: 'The model is overloaded. Please try again later.',
    request_id: 'req-42',
    retryable: true,
    retry_after: 30,
  },
}

// Each label the failure shows with the value written beside it.
function facts(scope: HTMLElement) {
  return [...scope.querySelectorAll('dt')].map(term => [term.textContent, term.nextElementSibling?.textContent])
}
async function taskOf(path: string) {
  await act(async () => { renderAt(path) })
  return screen.findByRole('region', { name: 'Task 1' })
}

test.each([['the job result page', '/jobs/omni'], ['the model page history', imageModelPath]])(
  '[SP-GEVANNI-90] %s shows a failure after acceptance with its last known state and the provider’s HTTP status, code and message',
  async (_screen, path) => {
    mockApi([failed('omni', acceptedThenRejected)])
    const task = await taskOf(path)
    expect(await within(task).findByText('An accepted interaction could not be processed')).toBeTruthy()
    expect(facts(task)).toEqual(expect.arrayContaining([['Last known status', 'Processing'], ['Request ID', 'interactions/omni-7f3a']]))
    const cause = within(task).getByRole('group', { name: 'Cause' })
    expect(within(cause).getByText('The provider’s API returned an error')).toBeTruthy()
    expect(facts(cause)).toEqual([
      ['HTTP status', '503'],
      ['Error code', 'UNAVAILABLE'],
      ['Provider message', 'The model is overloaded. Please try again later.'],
      ['Request ID', 'req-42'],
      ['Retryable', 'Yes'],
      ['Retry after', '30 s'],
    ])
  },
)

test('[SP-GEVANNI-90] a connection failure shows its kind and message', async () => {
  mockApi([failed('offline', { type: 'transport_error', kind: 'timeout', message: 'API request failed (timeout: read timed out)' })])
  const task = await taskOf('/jobs/offline')
  expect(within(task).getByText('API request failed (timeout: read timed out)')).toBeTruthy()
  expect(facts(task)).toEqual([['Kind', 'timeout']])
})

test('[SP-GEVANNI-90] a failed cancellation shows the provider’s HTTP status and message with the same details', async () => {
  const item = failed('stuck', { type: 'generation_error', message: 'The provider stopped the generation' })
  item.tasks[0].cancellation = { result: null, error: { type: 'api_error', status_code: 409, code: null, message: 'The interaction already finished', request_id: null, retryable: false, retry_after: null } }
  mockApi([item])
  const task = await taskOf('/jobs/stuck')
  expect(within(task).getByText('The provider stopped the generation')).toBeTruthy()
  expect(facts(task)).toEqual([['HTTP status', '409'], ['Provider message', 'The interaction already finished'], ['Retryable', 'No']])
})

test('[SP-GEVANNI-90] a job validation failure lists each issue with its location as before', async () => {
  mockApi([failed('invalid', { type: 'job_validation', issues: [{ location: ['parameters', 'prompt'], message: 'Field required' }, { location: ['iterations'], message: 'Input should be greater than 0' }] })])
  const task = await taskOf('/jobs/invalid')
  expect(within(task).getByText('parameters.prompt: Field required')).toBeTruthy()
  expect(within(task).getByText('iterations: Input should be greater than 0')).toBeTruthy()
})

// The text of each line the failure shows.
function lines(scope: HTMLElement) {
  return [...scope.querySelectorAll('p')].map(line => line.textContent)
}

test('[SP-GEVANNI-165] a job validation issue that names no field shows only its message', async () => {
  const message = 'The model takes at most 4 reference inputs. Remove inputs from reference_image_urls or reference_video_urls.'
  mockApi([failed('unplaced', { type: 'job_validation', issues: [{ location: null, message }] })])
  const task = await taskOf('/jobs/unplaced')
  expect(lines(task)).toEqual(['The job is not valid', message])
})

test('[SP-GEVANNI-165] a job validation issue names a list item’s field the way the job JSON writes it', async () => {
  mockApi([failed('items', { type: 'job_validation', issues: [
    { location: ['reference_image_urls', 1], message: 'reference_image_urls[1] is not a URL or an existing file.' },
    { location: ['elements', 0, 'frontal_image_url'], message: 'frontal_image_url or reference_image_urls is required. Write a value in one of them.' },
    { location: ['cells', 2, 'image_size'], message: "Input should be '1K', '2K' or '4K'" },
  ] })])
  const task = await taskOf('/jobs/items')
  expect(lines(task)).toEqual(expect.arrayContaining([
    'reference_image_urls[1]: reference_image_urls[1] is not a URL or an existing file.',
    'elements[0].frontal_image_url: frontal_image_url or reference_image_urls is required. Write a value in one of them.',
    "cells[2].image_size: Input should be '1K', '2K' or '4K'",
  ]))
})
