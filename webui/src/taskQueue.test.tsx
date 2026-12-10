import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { ArtifactView } from './ArtifactView'
import { imageModelPath, mockApi, renderAt, trial } from './testApi'

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

test('[SP-GEVANNI-91] artifacts play and download using their recorded task URL', async () => {
  const api = vi.fn(async () => new Response('bytes', { headers: { 'Content-Type': 'audio/wav' } }))
  vi.stubGlobal('fetch', api)
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL() { return 'blob:download' }
    static revokeObjectURL() {}
  })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const { container } = render(<ArtifactView artifact={{ number: 2, digest: `sha256:${'a'.repeat(64)}`, size_bytes: 5, mime_type: 'audio/wav', url: '/api/jobs/j/tasks/1/artifacts/2', extension_hint: null }} />)
  expect(container.querySelector('audio')?.getAttribute('src')).toBe('/api/jobs/j/tasks/1/artifacts/2')
  await userEvent.click(screen.getByRole('button', { name: /Download/ }))
  expect(api).toHaveBeenCalledWith('/api/jobs/j/tasks/1/artifacts/2', expect.anything())
})

test('[SP-GEVANNI-88] the job editor offers execution controls without folder settings', async () => {
  mockApi([])
  renderAt(imageModelPath)
  await screen.findByRole('textbox', { name: 'Prompt' })
  expect(screen.queryByRole('textbox', { name: /destination|folder/i })).toBeNull()
  expect(screen.queryByRole('textbox', { name: /^name$/i })).toBeNull()
  expect(screen.getByRole('spinbutton', { name: 'Iterations' })).toBeTruthy()
})

test('[SP-GEVANNI-90] unfinished jobs expose retry for the same job', async () => {
  const api = mockApi([trial('unfinished', 'failed')])
  renderAt(imageModelPath)
  await screen.findByRole('article')
  await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(api.mock.calls.some(([url, init]) => url === '/api/jobs/unfinished/retry' && init?.method === 'POST')).toBe(true)
})

test('[SP-GEVANNI-88] matrix edits preserve typed axes and reject invalid JSON before submission', async () => {
  const api = mockApi([])
  const { fireEvent } = await import('@testing-library/react')
  renderAt(imageModelPath)
  const prompt = await screen.findByRole('textbox', { name: 'Prompt' })
  fireEvent.change(prompt, { target: { value: 'Bird' } })
  const field = screen.getByRole('textbox', { name: 'Matrix axes (JSON)' })
  fireEvent.change(field, { target: { value: '{' } })
  expect((screen.getByRole('button', { name: 'Generate' }) as HTMLButtonElement).disabled).toBe(true)
  const axes = { mode: 'cartesian', axes: [{ field: 'prompt', values: ['One', 'Two', null] }] }
  fireEvent.change(field, { target: { value: JSON.stringify(axes) } })
  await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
  await screen.findByRole('article', { name: / submitted$/ })
  const sent = api.mock.calls.find(([url]) => url === '/api/providers/fal/jobs')
  expect(JSON.parse(String(sent?.[1]?.body)).matrix_axes).toEqual(axes)
})
