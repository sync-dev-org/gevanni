import { act, cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { setDisplayLanguage } from '.'
import playground from './locales/en/playground.json'
import { editModel, imageModel, json, mockApi, openJobMenu, renderAt, speechModel, trial } from '../testApi'
import { missingKeys, PSEUDO, showLanguage, showPseudoLanguage } from '../testI18n'
import type { Artifact, Failure, Trial } from '../types'
import falEdit from '../fixtures/fal-edit.json'
import falImage from '../fixtures/fal-image.json'
import openaiDecisions from '../fixtures/openai-decisions.json'
import openaiText from '../fixtures/openai-text.json'
import indexHtml from '../../index.html?raw'

afterEach(() => { vi.unstubAllGlobals() })

const providers = ['fal', 'openai', 'gemini']
const models = [imageModel, editModel, speechModel, 'gpt-6.2-astra', 'gpt-6-luna', 'gemini-nano-banana-2.1', 'gemini-3.1-flash-image']
const jsonOutput = '{"answer":"A bird"}'
// A schema field description, which the form shows as the provider wrote it.
const describedText = { ...openaiText, properties: { input: { ...openaiText.properties.input, description: 'Text the model reads.' } } }

function output(id: string, number: number, mime: string, filename: string): Artifact {
  return { number, digest: `sha256:${String(number).repeat(64)}`, mime_type: mime, size_bytes: 9, filename, url: `/api/jobs/${id}/tasks/1/artifacts/${number}` }
}
// A job of the given model whose task holds the given artifacts; noon UTC keeps the date the same in most time zones.
function record(id: string, model: string, artifacts: Artifact[], status = 'completed'): Trial {
  const item = trial(id, status, '2026-11-30T12:00:00Z')
  item.job!.app_id = model
  item.tasks[0].artifacts = artifacts
  return item
}
// Jobs that between them reach every state the three screens show.
function records(): Trial[] {
  const newest = record('newest', imageModel, [output('newest', 1, 'image/png', 'heron.png'), output('newest', 2, 'application/json', 'answer.json')])
  newest.job!.parameters = { ...newest.job!.parameters, prompt: 'A heron' }
  newest.tasks[0].label = { seed: 7 }
  newest.tasks[0].artifacts.push({ number: 3, receipt: { destination: 's3://bucket/heron.png', metadata: { etag: 'abc123' } } })
  newest.tasks[0].cancellation = { result: { status: 'completed' }, error: null }
  newest.tasks[0].helper_warnings = [{ message: 'Thumbnail skipped' }]
  const stopped = record('stopped', imageModel, [], 'interrupted')
  stopped.tasks[0].status = 'interrupted'
  stopped.tasks[0].error = { type: 'provider_error', message: 'Quota exceeded' }
  return [
    newest,
    stopped,
    record('voice', 'gemini-3.8-flash-tts', [output('voice', 1, 'audio/wav', 'voice.wav')]),
    record('clip', 'fal-ai/veo3.1', [output('clip', 1, 'video/mp4', 'clip.mp4')]),
    record('words', speechModel, [output('words', 1, 'application/json', 'words.json')]),
    record('blank', 'gpt-6-luna', []),
    record('pending', 'gpt-6.2-astra', [], 'running'),
    record('oldest', imageModel, [output('oldest', 1, 'image/png', 'kingfisher.png')]),
  ]
}
// A job whose tasks failed in each way the REST API records (SP-GEVANNI-39, 74), so that every name of a failure's
// fields shows (SP-GEVANNI-90).
function failing(): Trial {
  const item = record('failing', imageModel, [], 'failed')
  const failedTask = (number: number, error: Failure) => ({ ...structuredClone(item.tasks[0]), number, status: 'failed', provider_result: null, error })
  item.tasks = [
    failedTask(1, { type: 'accepted_interaction', message: 'An accepted interaction could not be processed', status: 'in_progress', request_id: 'interactions/omni-7f3a', cause: { type: 'api_error', status_code: 503, code: 'UNAVAILABLE', message: 'The model is overloaded.', request_id: 'req-42', retryable: true, retry_after: 30 } }),
    failedTask(2, { type: 'transport_error', kind: 'timeout', message: 'API request failed (timeout: read timed out)' }),
    failedTask(3, { type: 'job_validation', issues: [{ location: ['parameters', 'prompt'], message: 'Field required' }] }),
  ]
  item.tasks[0].cancellation = { result: null, error: { type: 'operation_not_supported', operation: 'cancel', message: 'The cancel operation is unavailable for this generation' } }
  item.tasks[1].cancellation = { result: null, error: { type: 'api_error', status_code: 409, code: null, message: 'The interaction already finished', request_id: null, retryable: false, retry_after: null } }
  return item
}
// The service's settings (SP-GEVANNI-139), with the pseudo language saved so that reading them keeps it on screen.
type StoreSource = 'option' | 'settings' | 'default'
const settings = (source: StoreSource, saved: string | null) => ({ language: PSEUDO, store_dir: { saved, active: '/srv/gevanni/store', source } })
const savedStores = ['/Volumes/media/digestore']

// `lacking` names providers the REST API reports without credentials (SP-GEVANNI-137). Without `saved`, the service has
// no settings API.
function serve(items = records(), lacking: string[] = [], saved?: ReturnType<typeof settings>) {
  return mockApi(items, url => {
    if (/\/artifacts\/\d+$/.test(url)) return new Response(jsonOutput, { headers: { 'Content-Type': 'application/json' } })
    if (url.includes('/schema?') && url.endsWith('model=gpt-6.2-astra')) return json(describedText)
    if (url === '/api/providers' && lacking.length) return json({ providers, credentials: Object.fromEntries(providers.map(provider => [provider, { configured: !lacking.includes(provider) }])) })
    if (url === '/api/settings' && saved) return json(saved)
  })
}

// The names and values the screens show as they are: providers, models, schemas and the jobs' own records.
function dataTexts(): Set<string> {
  const found = new Set<string>(['gevanni', 'Playground', jsonOutput])
  const add = (value: unknown) => {
    if (value === null || value === undefined) return
    if (typeof value !== 'object') { found.add(String(value)); return }
    found.add(JSON.stringify(value))
    found.add(JSON.stringify(value, null, 2))
    for (const [key, item] of Object.entries(value)) { if (!Array.isArray(value)) found.add(key); add(item) }
  }
  for (const item of [providers, falImage, falEdit, openaiDecisions, describedText, records(), failing(), settings('default', null), savedStores]) add(item)
  // A store location shows as its folder names, each with its slash, so that the path breaks only after a slash.
  for (const path of [settings('default', null).store_dir.active, ...savedStores]) for (const piece of path.split(/(?<=\/)/)) found.add(piece)
  // A validation issue's location, which a failure shows as the job JSON names the field. These locations hold no list
  // position, so joining them by dots gives the same name.
  for (const task of failing().tasks) for (const issue of task.error?.issues ?? []) found.add(issue.location?.join('.') ?? '')
  for (const model of models.concat(records().map(item => item.job!.app_id))) {
    found.add(model)
    const slash = model.indexOf('/')
    if (slash > 0) { found.add(model.slice(0, slash + 1)); found.add(model.slice(slash + 1)) }
  }
  return found
}

// Text a component wrote itself: neither from a ⟦dictionary⟧ entry nor a name or value from the data. Dates are left to
// the date tests below, and a language's name in its own language, marked with its `lang`, to the Settings tests. A
// progress line tells its value by `aria-valuetext`; the text within it is Base UI's own.
function writtenByComponents() {
  const data = dataTexts()
  const texts: string[] = []
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let node = walker.nextNode(); node; node = walker.nextNode()) if (!node.parentElement?.closest('time, body [lang], [role=progressbar]')) texts.push(node.textContent ?? '')
  for (const element of document.body.querySelectorAll('[aria-label], [aria-valuetext], [placeholder], [title], [alt]')) {
    for (const name of ['aria-label', 'aria-valuetext', 'placeholder', 'title', 'alt']) texts.push(element.getAttribute(name) ?? '')
  }
  texts.push(document.title)
  return [...new Set(texts)].filter(text => {
    // A dictionary entry can hold another, as a page's title holds the screen's name.
    let rest = text
    while (/⟦[^⟦⟧]*⟧/.test(rest)) rest = rest.replace(/⟦[^⟦⟧]*⟧/g, ' ')
    rest = rest.trim()
    return /\p{L}/u.test(rest) && !data.has(rest) && !rest.split(/\s+/).every(part => data.has(part) || !/\p{L}/u.test(part))
  })
}

test('[SP-GEVANNI-132] the menu and top page show the English dictionary text', async () => {
  serve()
  await act(async () => { renderAt('/') })
  expect(await screen.findByRole('searchbox', { name: playground.models.search })).toBeTruthy()
  const menu = screen.getByRole('navigation', { name: playground.menu.label })
  expect(within(menu).getAllByRole('link').map(link => link.textContent)).toEqual([playground.menu.home, playground.menu.models, playground.menu.settings])
  expect(screen.getByRole('heading', { level: 1 }).textContent).toMatch(new RegExp(`^${playground.home.history}`))
  const history = screen.getByRole('region', { name: new RegExp(`^${playground.home.history}`) })
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(8))
  expect(within(history).getByText(playground.kind.audio)).toBeTruthy()
  expect(within(history.querySelector<HTMLElement>('a[href="/jobs/blank"]')!).getByText(playground.tiles.noOutput)).toBeTruthy()
  expect(within(history).getByText('2 outputs')).toBeTruthy()
  // A tile shows a job's state only while the job is not completed (SP-GEVANNI-128).
  expect(within(history).queryByText(playground.status.completed)).toBeNull()
  expect(within(history).getByText(playground.status.interrupted)).toBeTruthy()
  expect(screen.getByRole('button', { name: playground.actions.refresh })).toBeTruthy()
  expect(document.title).toBe('Home | gevanni Playground')
  expect(document.documentElement.lang).toBe('en')
  const recent = screen.getByRole('region', { name: playground.home.recent })
  await waitFor(() => expect(within(recent).getAllByRole('link')).toHaveLength(6))
  expect(within(recent).getAllByText('3 jobs')).toHaveLength(1)
})

test('[SP-GEVANNI-132] the model page shows the English dictionary text', async () => {
  serve()
  await act(async () => { renderAt(`/models/fal/${imageModel}`) })
  const editor = await screen.findByRole('form', { name: playground.editor.label })
  expect(within(editor).getByRole('spinbutton', { name: playground.editor.iterations })).toBeTruthy()
  expect(within(editor).getByRole('button', { name: playground.actions.generate })).toBeTruthy()
  const newest = (await screen.findAllByRole('article')).find(item => item.getAttribute('data-trial-id') === 'newest')!
  expect(within(newest).getByText('1 change from this model’s previous job')).toBeTruthy()
  expect(within(newest).getByText('Cancellation: Completed')).toBeTruthy()
  expect(document.title).toBe(`${imageModel} | gevanni Playground`)
})

test('[SP-GEVANNI-132] the job result page shows the English dictionary text', async () => {
  serve()
  await act(async () => { renderAt('/jobs/newest') })
  expect(await screen.findByRole('heading', { name: playground.job.result })).toBeTruthy()
  expect(screen.getByRole('link', { name: playground.job.modelHistory })).toBeTruthy()
  expect(screen.getByText(playground.job.source)).toBeTruthy()
  expect(document.title).toBe(`${imageModel} result | gevanni Playground`)
})

test('[SP-GEVANNI-132] the Models screen shows the English dictionary text', async () => {
  serve()
  await act(async () => { renderAt('/models') })
  expect(await screen.findByRole('heading', { level: 1, name: new RegExp(`^${playground.models.title}`) })).toBeTruthy()
  expect(screen.getByRole('group', { name: playground.models.providers })).toBeTruthy()
  expect(screen.getByRole('region', { name: playground.models.groups })).toBeTruthy()
  expect(document.title).toBe('Models | gevanni Playground')
})

test('[SP-GEVANNI-132] Settings shows the English dictionary text', async () => {
  serve()
  await act(async () => { renderAt('/settings') })
  expect(await screen.findByRole('heading', { level: 1, name: playground.settingsScreen.title })).toBeTruthy()
  expect(document.title).toBe('Settings | gevanni Playground')
})

test('[SP-GEVANNI-132] a language whose dictionary lacks a key shows that key in English and its own dates', async () => {
  serve()
  renderAt('/')
  const history = await screen.findByRole('region', { name: /^History/ })
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(8))
  expect(history.querySelector('time')?.textContent).toContain('Nov 30, 2026')

  await showLanguage('de', { playground: { actions: { refresh: 'Aktualisieren' } } })
  expect(screen.getByRole('button', { name: 'Aktualisieren' })).toBeTruthy()
  expect(screen.getByRole('region', { name: /^History/ })).toBeTruthy()
  expect(screen.getByRole('searchbox', { name: 'Search models' })).toBeTruthy()
  expect(history.querySelector('time')?.textContent).toContain('30. Nov. 2026')
  expect(document.documentElement.lang).toBe('de')

  // A display language that was never chosen is English.
  await act(async () => { await setDisplayLanguage(null) })
  expect(await screen.findByRole('button', { name: 'Refresh' })).toBeTruthy()
  expect(history.querySelector('time')?.textContent).toContain('Nov 30, 2026')
  expect(document.documentElement.lang).toBe('en')
})

// Each page has its own timeout budget; the keys it requests do not depend on previously opened pages.
test.each(['/', '/models', '/models?q=fal', '/settings', `/models/fal/${imageModel}`, `/models/fal/${editModel}`, '/models/openai/gpt-6-luna', '/jobs/newest', '/jobs/stopped', '/models/nowhere/x', '/jobs/missing', '/elsewhere'])(
  '[SP-GEVANNI-132] %s asks the dictionaries only for keys the English dictionary has', async path => {
    serve()
    await act(async () => { renderAt(path) })
    if (path === '/') await waitFor(() => expect(screen.getAllByRole('link', { name: /./ }).length).toBeGreaterThan(8))
    await waitFor(() => expect(screen.queryAllByRole('status').filter(item => /…$/.test(item.textContent ?? ''))).toHaveLength(0))
    expect(missingKeys).toEqual([])
  },
)

// Each case opens a screen in a state that shows text the others do not.
const screens: [string, () => Promise<void>][] = [
  ['the top page with every kind of job and a provider without credentials', async () => {
    serve(records(), ['fal']); await act(async () => { renderAt('/') })
    await waitFor(() => expect(within(screen.getByRole('region', { name: /History/ })).getAllByRole('link')).toHaveLength(8))
    await waitFor(() => expect(within(screen.getByRole('region', { name: '⟦Recently used⟧' })).getAllByRole('link')).toHaveLength(6))
    await waitFor(() => expect(screen.getAllByText('⟦No credentials⟧')).toHaveLength(6))
  }],
  ['the top page before any job', async () => {
    serve([]); renderAt('/')
    await screen.findByText('⟦No generations yet⟧')
    await screen.findByText('⟦No models used yet⟧')
  }],
  ['the Models screen with every provider open, and one without credentials', async () => {
    serve(records(), ['fal']); renderAt('/models')
    const list = await screen.findByRole('region', { name: '⟦Models by provider⟧' })
    await waitFor(() => expect(within(list).getAllByRole('heading', { level: 3 })).toHaveLength(3))
    for (const trigger of within(list).getAllByRole('button')) await userEvent.click(trigger)
    await waitFor(() => expect(within(list).getAllByRole('link')).toHaveLength(models.length))
    expect(screen.getAllByText('⟦No credentials⟧')).toHaveLength(4)
    expect(within(screen.getByRole('group', { name: '⟦Filter by provider⟧' })).getAllByRole('button')).toHaveLength(3)
  }],
  ['the Models screen with a search that finds nothing', async () => {
    serve(); renderAt('/models')
    await userEvent.type(await screen.findByRole('searchbox'), 'nothing-matches')
    await screen.findByText('⟦No models match.⟧')
  }],
  ['a model page of a provider without credentials', async () => {
    serve(records(), ['fal']); renderAt(`/models/fal/${imageModel}`)
    await screen.findByLabelText('Prompt')
    await screen.findByText('⟦The service has no credentials for fal. Set them where the service runs to generate with this model.⟧')
  }],
  ['a model page with its history and form', async () => {
    serve(); renderAt(`/models/fal/${imageModel}`)
    await screen.findByLabelText('Prompt')
    await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(3))
    await screen.findByText(jsonOutput)
  }],
  ['a model page whose form takes uploaded files', async () => {
    serve(); renderAt(`/models/fal/${editModel}`)
    await screen.findByLabelText('Prompt')
    await screen.findByText('⟦No generations yet⟧')
  }],
  ['a model page whose form has unions, arrays and a field description', async () => {
    serve(); renderAt('/models/openai/gpt-6-luna')
    await screen.findByLabelText('Input')
    cleanup(); renderAt('/models/openai/gpt-6.2-astra')
    await screen.findByText('Text the model reads.')
  }],
  ['a job result page with its settings put back', async () => {
    serve(); renderAt('/jobs/newest')
    await screen.findByLabelText('Prompt')
    await userEvent.click(screen.getByRole('button', { name: '⟦Reuse settings⟧' }))
    await screen.findByText('⟦Loaded the job’s settings into the form.⟧')
  }],
  ['a model page whose form varies fields as a list, a multiple choice and a table, with values still to enter', async () => {
    serve(); renderAt(`/models/fal/${imageModel}`)
    await screen.findByLabelText('Prompt')
    await userEvent.click(screen.getByRole('button', { name: '⟦Vary Prompt⟧' }))
    await userEvent.click(screen.getByRole('button', { name: '⟦Add job’s value⟧' }))
    await userEvent.click(screen.getByRole('button', { name: /^⟦Additional Settings⟧/ }))
    await userEvent.click(screen.getByRole('button', { name: '⟦Vary Seed⟧' }))
    await screen.findByText('⟦Enter a value, or remove it.⟧')
    await userEvent.click(screen.getByRole('button', { name: '⟦Vary Output Format⟧' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'png' }))
    await screen.findByText('⟦Choose a value, or turn Vary off.⟧')
    await userEvent.click(screen.getByRole('button', { name: '⟦Vary Negative Prompt⟧' }))
    await userEvent.click(screen.getByRole('button', { name: '⟦Remove Negative Prompt value 1⟧' }))
    await screen.findByText('⟦Add a value, or turn Vary off.⟧')
    await userEvent.click(screen.getByRole('button', { name: '⟦Vary Num Images⟧' }))
    const counts = screen.getByRole('group', { name: '⟦Num Images values⟧' })
    await act(async () => { within(counts).getByRole('button', { name: '⟦Group with…⟧' }).click() })
    await act(async () => { screen.getByRole('menuitem', { name: 'Prompt' }).click() })
    await screen.findByRole('table', { name: '⟦Prompt⟦, ⟧Num Images values⟧' })
    await screen.findByText('⟦Varied with Prompt in the table above.⟧')
  }],
  ['an interrupted job', async () => {
    serve(); renderAt('/jobs/stopped')
    await screen.findByText('Quota exceeded')
  }],
  ['an interrupted job with its menu open, offering every operation its state allows', async () => {
    serve(); renderAt('/jobs/stopped')
    await screen.findByText('Quota exceeded')
    const menu = await openJobMenu(screen.getByRole('article'), { button: '⟦Open job menu⟧', menu: '⟦Job actions⟧' })
    expect(within(menu).getAllByRole('menuitem')).toHaveLength(4)
  }],
  ['a job whose tasks and cancellations failed', async () => {
    serve([failing()]); renderAt('/jobs/failing')
    await screen.findByRole('group', { name: '⟦Cause⟧' })
    await screen.findByText('⟦The job is not valid⟧')
    await screen.findByText('⟦30 s⟧')
  }],
  ['Settings with a saved store location that waits for the service to start again', async () => {
    serve(records(), [], settings('default', savedStores[0])); renderAt('/settings')
    await screen.findByRole('combobox', { name: '⟦Display language⟧' })
    await screen.findByText('⟦The service will use the saved location the next time it starts. Until then it keeps using the location in use.⟧')
    await screen.findByText('⟦The default: store under the service root⟧')
    await userEvent.click(screen.getByRole('combobox', { name: '⟦Display language⟧' }))
    await screen.findByRole('option', { name: '⟦Not set (English)⟧' })
  }],
  ['Settings when gev serve chose the store location', async () => {
    serve(records(), [], settings('option', savedStores[0])); renderAt('/settings')
    await screen.findByText('⟦The --store-dir option of gev serve⟧')
    await screen.findByText(/^⟦A saved location does not take effect/)
  }],
  ['Settings with the location saved in Settings in use', async () => {
    serve(records(), [], settings('settings', '/srv/gevanni/store')); renderAt('/settings')
    await screen.findByText('⟦The location saved in Settings⟧')
  }],
  ['Settings of a service without the settings API', async () => {
    serve(); renderAt('/settings')
    await screen.findByRole('heading', { name: '⟦Could not read the settings⟧' })
  }],
  ['pages for things that do not exist', async () => {
    serve(); renderAt('/models/nowhere/x')
    await screen.findByText('⟦There is no provider “nowhere”.⟧')
    cleanup(); renderAt(`/models/fal/${imageModel}-v9`)
    await screen.findByText(`⟦fal has no model “${imageModel}-v9”.⟧`)
    cleanup(); renderAt('/jobs/missing')
    await screen.findByText('⟦There is no record of job “missing”.⟧')
  }],
]

test.each(screens)('[SP-GEVANNI-132] %s takes every word from the dictionaries and shows names and values as they are', async (_name, open) => {
  await showPseudoLanguage()
  await open()
  expect(writtenByComponents()).toEqual([])
  expect(document.title).toContain('⟦')
})

test('[SP-GEVANNI-132] model IDs, provider names, schema field names and job values stay untranslated', async () => {
  await showPseudoLanguage()
  serve(); renderAt('/jobs/newest')
  const prompt = await screen.findByLabelText('Prompt')
  expect((prompt as HTMLTextAreaElement).value).toBe('A heron')
  const entry = screen.getByRole('article')
  expect(within(entry).getByRole('heading', { name: 'A heron' })).toBeTruthy()
  expect(within(entry).getByText(imageModel)).toBeTruthy()
  expect(within(entry).getByText('fal')).toBeTruthy()
  // A task's matrix value is named by the parameter's schema title, as Sent settings names it (SP-GEVANNI-90).
  expect(within(entry).getByText('Seed: 7')).toBeTruthy()
  expect(screen.getByRole('heading', { level: 2, name: imageModel })).toBeTruthy()
})

// Japanese is the language the screens were first written in; any left in the source bypasses the dictionaries.
const sources = import.meta.glob<string>(['../**/*.{ts,tsx,css}', '!../**/*.test.{ts,tsx}', '!../test*.{ts,tsx}'], { eager: true, query: '?raw', import: 'default' })
const japanese = /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}　-〿！-｠]/u

test('[SP-GEVANNI-132] the WebUI source and its page hold no Japanese text', () => {
  expect(Object.keys(sources)).toContain('../JobEditor.tsx')
  const lines = Object.entries({ ...sources, '../../index.html': indexHtml }).flatMap(([path, text]) =>
    text.split('\n').flatMap((line, index) => japanese.test(line) ? [`${path}:${index + 1}: ${line.trim()}`] : []))
  expect(lines).toEqual([])
  expect(indexHtml).toMatch(/<html lang="en">/)
})
