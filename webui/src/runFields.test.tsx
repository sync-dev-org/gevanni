import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { imageModel, imageModelPath, mockApi, renderAt } from './testApi'

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

// The Run section's two number fields, by the name the form shows and the job field each writes.
const fields = [
  { label: 'Iterations', key: 'iterations' },
  { label: 'Max concurrency', key: 'max_concurrency' },
]

const field = (label: string) => screen.getByRole('spinbutton', { name: label }) as HTMLInputElement
// The body of the form's request to the REST API's validation, and of its submission.
function sent(api: ReturnType<typeof mockApi>) {
  const body = (call: unknown[] | undefined) => JSON.parse(String((call?.[1] as RequestInit | undefined)?.body))
  return {
    validated: body(api.mock.calls.find(([url]) => String(url).endsWith('/jobs/validate'))),
    submitted: body(api.mock.calls.find(([url, init]) => String(url) === '/api/providers/fal/jobs' && init?.method === 'POST')),
  }
}
// The job files the form's Export form JSON writes, in the order it writes them.
function exported() {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  return async () => Promise.all(blobs.map(async blob => JSON.parse(await blob.text())))
}

test.each(fields)('[SP-GEVANNI-88] [SP-GEVANNI-42] emptying $label leaves the field empty instead of putting 0 in it, and the number typed next becomes its value', async ({ label, key }) => {
  const api = mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.clear(field(label))
  expect(field(label).value).toBe('')
  await user.type(field(label), '3')
  expect(field(label).value).toBe('3')
  await user.click(screen.getByRole('button', { name: 'Generate' }))
  await screen.findByRole('article', { name: / submitted$/ })
  expect(sent(api).submitted[key]).toBe(3)
})

test.each(fields)('[SP-GEVANNI-88] [SP-GEVANNI-42] [SP-GEVANNI-92] a job with $label left empty is validated, sent and exported without it, so the service uses its default', async ({ label, key }) => {
  const files = exported()
  const api = mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.clear(field(label))
  const editor = screen.getByRole('form', { name: 'Job editor' })
  await user.click(within(editor).getByRole('button', { name: 'Export form JSON' }))
  await user.click(within(editor).getByRole('button', { name: 'Generate' }))
  await screen.findByRole('article', { name: / submitted$/ })
  const { validated, submitted } = sent(api)
  const [file] = await files()
  for (const job of [validated, submitted, file]) {
    expect(job.app_id).toBe(imageModel)
    expect(job).not.toHaveProperty(key)
  }
  expect(file).toEqual(submitted)
})

test('[SP-GEVANNI-166] [SP-GEVANNI-42] with Iterations left empty, the count beside Generate is of the one task the service’s default makes', async () => {
  mockApi([])
  const user = userEvent.setup()
  renderAt(imageModelPath)
  await user.type(await screen.findByRole('textbox', { name: /^Prompt/ }), 'Bird')
  await user.clear(field('Iterations'))
  expect(screen.getByText('1 task')).toBeTruthy()
})
