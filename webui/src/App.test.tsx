import { uploadedInput } from './testApi'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from './App'
import { editModel, imageModel, json, mockApi, savedJob, trial } from './testApi'
import nullableParameters from './fixtures/nullable-parameters.json'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

async function choose(label: string | RegExp, option: string | RegExp) {
  await userEvent.click(screen.getByRole('combobox', { name: label }))
  await userEvent.click(await screen.findByRole('option', { name: option }))
}

function blobText(blob: Blob): Promise<string> {
  return new Promise(resolve => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.readAsText(blob) })
}

test('[SP-GEVANNI-88] restored nullable parameters keep nulls and typed values in exported and submitted jobs', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  try {
    const record = trial('saved')
    record.job!.parameters = { prompt: 'Bird', seed: 0, temperature: null, system_instruction: null, use_cache: false, aspect_ratio: '16:9', thinking_level: 'high' }
    const api = mockApi([record], url => url.includes('/schema?') ? json(nullableParameters) : undefined)
    render(<App />)
    await screen.findByRole('textbox', { name: 'Prompt' })
    const row = await screen.findByRole('article')
    await userEvent.click(within(row).getByRole('button', { name: 'form に戻す' }))
    const seed = screen.getByRole('spinbutton', { name: 'Seed' }) as HTMLInputElement
    expect(seed.value).toBe('0')
    expect((screen.getByRole('spinbutton', { name: 'Temperature' }) as HTMLInputElement).value).toBe('')
    expect((screen.getByRole('textbox', { name: 'System Instruction' }) as HTMLInputElement).value).toBe('')
    expect(screen.getByRole('combobox', { name: 'Aspect Ratio' }).textContent).toContain('16:9')
    expect(screen.getByRole('combobox', { name: 'Thinking Level' }).textContent).toContain('high')
    expect(screen.getByRole('checkbox', { name: 'Use Cache' }).getAttribute('aria-checked')).toBe('false')
    const editor = screen.getByRole('form', { name: 'Job editor' })
    await userEvent.click(within(editor).getByRole('button', { name: 'JSON に書き出す' }))
    expect(JSON.parse(await blobText(blobs[0]))).toEqual(record.job)
    await userEvent.clear(seed)
    await choose('Aspect Ratio', '未指定')
    await choose('Thinking Level', '未指定')
    await userEvent.type(screen.getByRole('textbox', { name: 'System Instruction' }), 'Be concise')
    await userEvent.click(screen.getByRole('checkbox', { name: 'Use Cache' }))
    const edited = { ...record.job, parameters: { ...record.job!.parameters, seed: null, aspect_ratio: null, thinking_level: null, system_instruction: 'Be concise', use_cache: true } }
    await userEvent.click(within(editor).getByRole('button', { name: 'JSON に書き出す' }))
    expect(JSON.parse(await blobText(blobs[1]))).toEqual(edited)
    await userEvent.click(within(editor).getByRole('button', { name: '生成する' }))
    await screen.findByText('submitted', { exact: true })
    const validate = api.mock.calls.find(([url]) => String(url).endsWith('/jobs/validate'))!
    const submit = api.mock.calls.find(([url]) => url === '/api/providers/fal/jobs')!
    expect(JSON.parse(String(validate[1]?.body))).toEqual(edited)
    expect(JSON.parse(String(submit[1]?.body))).toEqual(edited)
  } finally { click.mockRestore() }
})

test('[SP-GEVANNI-88] switching provider and model loads their fields and reports server validation beside the field without submitting', async () => {
  const api = mockApi([], (url) => url.endsWith('/jobs/validate') ? json({ error: { type: 'job_validation', issues: [{ location: ['prompt'], message: 'Describe an image before generating.' }] } }, 422) : undefined)
  render(<App />)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  expect(screen.getByRole('combobox', { name: 'Model' }).textContent).toContain(imageModel)
  await userEvent.click(screen.getByRole('button', { name: '生成する' }))
  const message = await screen.findByText('Describe an image before generating.')
  expect(message.closest('.schema-field')?.querySelector('input, textarea')).toBe(screen.getByRole('textbox', { name: /^Prompt/ }))
  expect(api.mock.calls.filter(([url]) => String(url) === '/api/providers/fal/jobs')).toHaveLength(0)
  await choose('Provider', 'openai')
  await screen.findByRole('textbox', { name: /^Input/ })
  expect(screen.queryByRole('textbox', { name: /^Prompt/ })).toBeNull()
  await choose('Model', 'gpt-6-luna')
  await screen.findByRole('button', { name: 'Add Questions' })
  expect(screen.queryByRole('combobox', { name: 'Questions format' })).toBeNull()
})

test('[SP-GEVANNI-90] a validated generation is submitted once and appears at the top with its settings', async () => {
  const records = [trial('previous')]
  const api = mockApi(records)
  render(<App />)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  await userEvent.type(screen.getByRole('textbox', { name: /^Prompt/ }), 'A bird')
  await userEvent.click(screen.getByRole('button', { name: '生成する' }))
  await screen.findByText('submitted', { exact: true })
  const validateIndex = api.mock.calls.findIndex(([url]) => String(url).endsWith('/jobs/validate'))
  const submitIndex = api.mock.calls.findIndex(([url]) => String(url) === '/api/providers/fal/jobs')
  expect(validateIndex).toBeLessThan(submitIndex)
  expect(JSON.parse(String(api.mock.calls[submitIndex][1]?.body)).parameters.prompt).toBe('A bird')
  expect(screen.getAllByRole('article').map(item => item.getAttribute('data-trial-id'))).toEqual(['submitted', 'previous'])
})

test('[SP-GEVANNI-89] generation waits for the selected input upload and sends the descriptor object', async () => {
  let finish!: (response: Response) => void
  const api = mockApi([], url => url === '/api/uploads' ? new Promise<Response>(resolve => { finish = resolve }) : undefined)
  render(<App />)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  await choose('Model', editModel)
  await userEvent.click(await screen.findByRole('button', { name: 'Add Image Urls' }))
  await userEvent.upload(await screen.findByLabelText(/^Upload file for /), new File(['image'], 'reference.png', { type: 'image/png' }))
  expect((screen.getByRole('button', { name: '生成する' }) as HTMLButtonElement).disabled).toBe(true)
  await act(async () => { finish(json({ input: uploadedInput, size_bytes: 5 }, 201)) })
  await waitFor(() => expect((screen.getByRole('button', { name: '生成する' }) as HTMLButtonElement).disabled).toBe(false))
  await userEvent.click(screen.getByRole('button', { name: '生成する' }))
  await screen.findByText('submitted', { exact: true })
  expect(JSON.parse(String(api.mock.calls.find(([url]) => url === '/api/providers/fal/jobs')?.[1]?.body)).parameters.image_urls).toEqual([uploadedInput])
})

test('[SP-GEVANNI-90] trial settings return to the form and cancel and delete update the history through the API', async () => {
  const records = [trial('newest'), trial('oldest', 'interrupted', null)]
  const api = mockApi(records)
  render(<App />)
  const rows = await screen.findAllByRole('article')
  expect(rows.map(item => item.getAttribute('data-trial-id'))).toEqual(['newest', 'oldest'])
  await within(rows[0]).findByRole('button', { name: 'form に戻す' })
  await userEvent.click(within(rows[0]).getByRole('button', { name: 'form に戻す' }))
  await waitFor(() => expect((screen.getByRole('textbox', { name: /^Prompt/ }) as HTMLInputElement).value).toBe(savedJob.parameters.prompt))
  expect((screen.getByRole('spinbutton', { name: '生成の回数' }) as HTMLInputElement).value).toBe(String(savedJob.iterations))
  await userEvent.click(within(rows[1]).getByRole('button', { name: '取り消す' }))
  expect(await within(rows[1]).findAllByText('取り消し済み', { exact: true })).toHaveLength(2)
  expect(api.mock.calls.some(([url, init]) => url === '/api/jobs/oldest/cancel' && init?.method === 'POST')).toBe(true)
  await userEvent.click(within(rows[1]).getByRole('button', { name: '一覧から消す' }))
  await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(1))
  expect(api.mock.calls.some(([url, init]) => url === '/api/jobs/oldest' && init?.method === 'DELETE')).toBe(true)
})

test('[SP-GEVANNI-90] status polling stops on interruption and explicit fetch recovers the trial', async () => {
  vi.useFakeTimers()
  let polls = 0
  const record = trial('active', 'running')
  mockApi([record], (url, init) => {
    if (url === '/api/jobs/active' && !init?.method) {
      polls++
      return json({ ...record, status: record.status === 'completed' ? 'completed' : polls === 1 ? 'running' : 'interrupted' })
    }
    return undefined
  })
  await act(async () => { render(<App />) })
  expect(polls).toBe(1)
  await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
  expect(screen.getByText('中断', { exact: true })).toBeTruthy()
  expect(polls).toBe(2)
  await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
  expect(polls).toBe(2)
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: '生成を取得' })) })
  expect(screen.getAllByText('完了', { exact: true })).toHaveLength(2)
  expect(screen.getByRole('img').getAttribute('src')).toBe('/api/jobs/active/tasks/1/artifacts/1')
})

test('[SP-GEVANNI-90] a refused deletion keeps the trial and shows the API error', async () => {
  mockApi([trial('busy', 'running')], (url, init) => url === '/api/jobs/busy' && init?.method === 'DELETE' ? json({ error: { type: 'http_error', message: 'Job is running; its record cannot be deleted' } }, 409) : undefined)
  render(<App />)
  await screen.findByRole('article')
  await userEvent.click(screen.getByRole('button', { name: '一覧から消す' }))
  await screen.findByText('Job is running; its record cannot be deleted')
  expect(screen.getAllByRole('article')).toHaveLength(1)
})

test('[SP-GEVANNI-92] form and trial JSON exports contain exactly the job mapping used for generation', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const api = mockApi([trial('saved')])
  render(<App />)
  await screen.findByRole('textbox', { name: /^Prompt/ })
  await userEvent.type(screen.getByRole('textbox', { name: /^Prompt/ }), 'A bird')
  const editor = screen.getByRole('form', { name: 'Job editor' })
  await userEvent.click(within(editor).getByRole('button', { name: 'JSON に書き出す' }))
  await userEvent.click(within(editor).getByRole('button', { name: '生成する' }))
  await screen.findByText('submitted', { exact: true })
  const submitted = JSON.parse(String(api.mock.calls.find(([url]) => url === '/api/providers/fal/jobs')?.[1]?.body))
  expect(JSON.parse(await blobText(blobs[0]))).toEqual(submitted)
  const saved = screen.getAllByRole('article').find(row => row.getAttribute('data-trial-id') === 'saved')!
  await userEvent.click(within(saved).getByRole('button', { name: 'JSON に書き出す' }))
  expect(JSON.parse(await blobText(blobs[1]))).toEqual(savedJob)
  expect(click).toHaveBeenCalledTimes(2)
  click.mockRestore()
})

test('[SP-GEVANNI-89] restoring a stored input and editing the prompt preserves its object in form and trial exports', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:job' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  try {
    const record = trial('stored')
    record.job!.app_id = editModel
    record.job!.parameters = { prompt: 'Bird', image_urls: [uploadedInput] }
    mockApi([record])
    render(<App />)
    const row = await screen.findByRole('article')
    await userEvent.click(within(row).getByRole('button', { name: 'form に戻す' }))
    await waitFor(() => expect((screen.getByRole('textbox', { name: /^Prompt/ }) as HTMLInputElement).value).toBe('Bird'))
    await userEvent.type(screen.getByRole('textbox', { name: /^Prompt/ }), '!')
    const editor = screen.getByRole('form', { name: 'Job editor' })
    await userEvent.click(within(editor).getByRole('button', { name: 'JSON に書き出す' }))
    await userEvent.click(within(row).getByRole('button', { name: 'JSON に書き出す' }))
    expect(JSON.parse(await blobText(blobs[0])).parameters).toMatchObject({ prompt: 'Bird!', image_urls: [uploadedInput] })
    expect(JSON.parse(await blobText(blobs[1])).parameters).toEqual(record.job!.parameters)
  } finally { click.mockRestore() }
})
