import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { imageModel, imageModelPath, json, mockApi, renderAt, trial } from './testApi'
import type { Trial } from './types'

afterEach(() => { vi.unstubAllGlobals() })

const missing = 'The service has no credentials for fal. Set them where the service runs to generate with this model.'
const unknown = 'The WebUI could not read the provider list, so it cannot tell whether the service has credentials for fal.'

// The provider list with each provider's credential state, as the REST API reports it (SP-GEVANNI-137). gemini is left
// out of `credentials`, so the WebUI has not been told that it lacks any.
function providersWith(configured: Record<string, boolean>) {
  return (url: string) => url === '/api/providers'
    ? json({ providers: ['fal', 'openai', 'gemini'], credentials: Object.fromEntries(Object.entries(configured).map(([provider, value]) => [provider, { configured: value }])) })
    : undefined
}
function used(id: string, provider: string, model: string): Trial {
  const item = trial(id)
  item.provider = provider
  item.job!.app_id = model
  return item
}
function sends(api: ReturnType<typeof mockApi>) {
  return api.mock.calls.filter(([url, init]) => /^\/api\/providers\/[^/]+\/jobs(\/validate)?$/.test(String(url)) && init?.method === 'POST').map(([url]) => String(url))
}
async function editor() {
  const form = await screen.findByRole('form', { name: 'Job editor' })
  await within(form).findByRole('textbox', { name: /^(Prompt|Input)/ })
  return form
}
const button = (form: HTMLElement, name: string) => within(form).getByRole('button', { name }) as HTMLButtonElement

test('[SP-GEVANNI-138] the model page and the result page of a provider without credentials cannot send a job and say why', async () => {
  const api = mockApi([used('stored', 'fal', imageModel)], providersWith({ fal: false, openai: true }))
  for (const path of [imageModelPath, '/jobs/stored']) {
    cleanup()
    renderAt(path)
    const form = await editor()
    await waitFor(() => expect(button(form, 'Generate').disabled).toBe(true))
    const reason = within(form).getByText(missing)
    expect(button(form, 'Generate').getAttribute('aria-describedby')).toBe(reason.id)
    expect(button(form, 'Export form JSON').disabled).toBe(false)
    // Pressing Enter in a field submits the form, and that does not send either.
    fireEvent.submit(form)
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(sends(api)).toEqual([])
  }
})

test('[SP-GEVANNI-138] a provider whose credentials are set, or that the REST API does not list as lacking them, still sends jobs', async () => {
  for (const provider of ['openai', 'gemini']) {
    const model = provider === 'openai' ? 'gpt-6.2-astra' : 'gemini-nano-banana-2.1'
    const api = mockApi([], providersWith({ fal: false, openai: true }))
    cleanup()
    renderAt(`/models/${provider}/${model}`)
    const form = await editor()
    await userEvent.type(within(form).getByRole('textbox', { name: /^(Prompt|Input)/ }), 'A bird')
    expect(within(form).queryByText(/has no credentials/)).toBeNull()
    expect(button(form, 'Generate').disabled).toBe(false)
    await userEvent.click(button(form, 'Generate'))
    await waitFor(() => expect(sends(api)).toEqual([`/api/providers/${provider}/jobs/validate`, `/api/providers/${provider}/jobs`]))
  }
})

test('[SP-GEVANNI-138] the result page does not send a job before the provider list arrives', async () => {
  let release!: (response: Response) => void
  const pending = new Promise<Response>(resolve => { release = resolve })
  const api = mockApi([used('stored', 'fal', imageModel)], url => url === '/api/providers' ? pending : undefined)
  renderAt('/jobs/stored')
  const form = await editor()
  expect(button(form, 'Generate').disabled).toBe(true)
  fireEvent.submit(form)
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(sends(api)).toEqual([])
  release(json({ providers: ['fal', 'openai', 'gemini'], credentials: { fal: { configured: true } } }))
  await waitFor(() => expect(button(form, 'Generate').disabled).toBe(false))
  await userEvent.click(button(form, 'Generate'))
  await waitFor(() => expect(sends(api)).toEqual(['/api/providers/fal/jobs/validate', '/api/providers/fal/jobs']))
})

test('[SP-GEVANNI-138] when the provider list cannot be read, the result page says why it cannot send a job and reads the list again on request', async () => {
  let fail = true
  const api = mockApi([used('stored', 'fal', imageModel)], url => url === '/api/providers' && fail ? json({ error: { type: 'http_error', message: 'Service unavailable' } }, 503) : undefined)
  renderAt('/jobs/stored')
  const form = await editor()
  const reason = await within(form).findByText(unknown)
  expect(button(form, 'Generate').disabled).toBe(true)
  expect(button(form, 'Generate').getAttribute('aria-describedby')).toBe(reason.id)
  expect(button(form, 'Export form JSON').disabled).toBe(false)
  fireEvent.submit(form)
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(sends(api)).toEqual([])

  fail = false
  await userEvent.click(button(form, 'Reload provider list'))
  await waitFor(() => expect(button(form, 'Generate').disabled).toBe(false))
  expect(within(form).queryByText(unknown)).toBeNull()
  expect(api.mock.calls.filter(([url]) => String(url) === '/api/providers')).toHaveLength(2)
  await userEvent.click(button(form, 'Generate'))
  await waitFor(() => expect(sends(api)).toEqual(['/api/providers/fal/jobs/validate', '/api/providers/fal/jobs']))
})

test('[SP-GEVANNI-138] the model page does not send a job before the provider list arrives', async () => {
  let release!: (response: Response) => void
  const pending = new Promise<Response>(resolve => { release = resolve })
  const api = mockApi([], url => url === '/api/providers' ? pending : undefined)
  renderAt(imageModelPath)
  expect(await screen.findByRole('status')).toBeTruthy()
  expect(screen.queryByRole('form', { name: 'Job editor' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Generate' })).toBeNull()
  release(json({ providers: ['fal', 'openai', 'gemini'], credentials: { fal: { configured: true } } }))
  const form = await editor()
  await userEvent.type(within(form).getByRole('textbox', { name: /^Prompt/ }), 'A bird')
  await userEvent.click(button(form, 'Generate'))
  await waitFor(() => expect(sends(api)).toEqual(['/api/providers/fal/jobs/validate', '/api/providers/fal/jobs']))
})

test('[SP-GEVANNI-138] when the provider list cannot be read, the model page says why it cannot send a job, reads the list again on request, and then sends from its form', async () => {
  let fail = true
  const api = mockApi([], url => url === '/api/providers' && fail ? json({ error: { type: 'http_error', message: 'Service unavailable' } }, 503) : undefined)
  renderAt(imageModelPath)
  expect(await screen.findByText(unknown)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Generate' })).toBeNull()
  expect(sends(api)).toEqual([])

  fail = false
  await userEvent.click(screen.getByRole('button', { name: 'Reload provider list' }))
  const form = await editor()
  expect(screen.queryByText(unknown)).toBeNull()
  expect(api.mock.calls.filter(([url]) => String(url) === '/api/providers')).toHaveLength(2)
  await userEvent.type(within(form).getByRole('textbox', { name: /^Prompt/ }), 'A bird')
  expect(button(form, 'Generate').disabled).toBe(false)
  await userEvent.click(button(form, 'Generate'))
  await waitFor(() => expect(sends(api)).toEqual(['/api/providers/fal/jobs/validate', '/api/providers/fal/jobs']))
})

test('[SP-GEVANNI-138] the top page\'s recently used models and the Models screen mark the models of a provider without credentials', async () => {
  mockApi([used('image', 'fal', imageModel), used('luna', 'openai', 'gpt-6-luna'), used('banana', 'gemini', 'gemini-nano-banana-2.1')], providersWith({ fal: false, openai: true }))
  renderAt('/')
  const recent = await screen.findByRole('region', { name: 'Recently used' })
  await waitFor(() => expect(within(recent).getAllByRole('link')).toHaveLength(3))
  const item = (href: string) => within(recent).getAllByRole('link').find(link => link.getAttribute('href') === href)!
  await waitFor(() => expect(within(item(imageModelPath)).getByText('No credentials')).toBeTruthy())
  expect(within(item('/models/openai/gpt-6-luna')).queryByText('No credentials')).toBeNull()
  expect(within(item('/models/gemini/gemini-nano-banana-2.1')).queryByText('No credentials')).toBeNull()

  await userEvent.click(within(screen.getByRole('navigation', { name: 'Menu' })).getByRole('link', { name: 'Models' }))
  const list = await screen.findByRole('region', { name: 'Models by provider' })
  await waitFor(() => expect(within(list).getAllByRole('heading', { level: 3 })).toHaveLength(3))
  const group = (provider: string) => within(list).getAllByRole('heading', { level: 3 }).find(heading => heading.textContent?.startsWith(provider))!
  expect(within(group('fal')).getByText('No credentials')).toBeTruthy()
  expect(within(group('openai')).queryByText('No credentials')).toBeNull()
  expect(within(group('gemini')).queryByText('No credentials')).toBeNull()
  for (const provider of ['fal', 'openai', 'gemini']) await userEvent.click(within(group(provider)).getByRole('button'))
  const rows = within(list).getAllByRole('link')
  expect(rows.filter(row => within(row).queryByText('No credentials')).map(row => row.getAttribute('href'))).toEqual(rows.map(row => row.getAttribute('href')).filter(href => href!.startsWith('/models/fal/')))
  expect(rows.filter(row => row.getAttribute('href')!.startsWith('/models/fal/'))).toHaveLength(3)
})

test('[SP-GEVANNI-138] the reason a model page cannot send comes before the form\'s fields', async () => {
  mockApi([used('stored', 'fal', imageModel)], providersWith({ fal: false, openai: true }))
  for (const path of [imageModelPath, '/jobs/stored']) {
    cleanup()
    renderAt(path)
    const form = await editor()
    const reason = await within(form).findByText(missing)
    const prompt = within(form).getByRole('textbox', { name: /^Prompt/ })
    expect(Boolean(reason.compareDocumentPosition(prompt) & Node.DOCUMENT_POSITION_FOLLOWING), path).toBe(true)
  }
})

test('[SP-GEVANNI-138] a provider without credentials is marked once on its Models group and quietly on each model, as on the recently used models', async () => {
  mockApi([used('image', 'fal', imageModel), used('luna', 'openai', 'gpt-6-luna')], providersWith({ fal: false, openai: true }))
  renderAt('/')
  const recent = await screen.findByRole('region', { name: 'Recently used' })
  await waitFor(() => expect(within(recent).getAllByRole('link')).toHaveLength(2))
  const falItem = within(recent).getAllByRole('link').find(link => link.getAttribute('href') === imageModelPath)!
  await waitFor(() => expect(within(falItem).getByText('No credentials')).toBeTruthy())
  // A status badge on every row repeats the same fact; the row keeps it as text for assistive technology and a mark.
  expect(falItem.querySelector('.ui-status')).toBeNull()

  await userEvent.click(within(screen.getByRole('navigation', { name: 'Menu' })).getByRole('link', { name: 'Models' }))
  const list = await screen.findByRole('region', { name: 'Models by provider' })
  const fal = await waitFor(() => within(list).getAllByRole('heading', { level: 3 }).find(heading => heading.textContent?.startsWith('fal'))!)
  expect(within(fal).getByText('No credentials')).toBeTruthy()
  await userEvent.click(within(fal).getByRole('button'))
  const rows = within(list).getAllByRole('link').filter(row => row.getAttribute('href')!.startsWith('/models/fal/'))
  expect(rows).toHaveLength(3)
  for (const row of rows) {
    expect(within(row).getByText('No credentials')).toBeTruthy()
    expect(row.querySelector('.ui-status')).toBeNull()
  }
})
