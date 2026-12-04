import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { modelPath } from './routes'
import { isJobList, json, mockApi, renderAt, speechModel } from './testApi'

afterEach(() => { vi.unstubAllGlobals() })

test.each([
  speechModel,
  'vendor/literal%2Fslash',
  'vendor/100%/literal%25',
])('[SP-GEVANNI-128] opening the modelPath URL for %s keeps the original model ID in its form and requests', async model => {
  const api = mockApi([], url => url === '/api/providers/fal/models' ? json({ models: [model] }) : undefined)
  renderAt(modelPath('fal', model))

  const editor = await screen.findByRole('form', { name: 'Job editor' })
  expect(within(editor).getByRole('heading', { name: model })).toBeTruthy()
  // The form asks for the model's schema from an effect after it first renders, so wait for that request.
  const requests = () => api.mock.calls.map(([url]) => String(url))
  await waitFor(() => expect(requests()).toContain(`/api/providers/fal/schema?model=${encodeURIComponent(model)}`))
  expect(requests().filter(isJobList)).toEqual([`/api/jobs?provider=fal&model=${encodeURIComponent(model)}`])
  expect(window.location.pathname).toBe(modelPath('fal', model))
})
