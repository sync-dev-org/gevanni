import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { setDisplayLanguage } from './i18n'
import { json, mockApi, renderAt, trial } from './testApi'
import { addLanguage } from './testI18n'

afterEach(() => { vi.unstubAllGlobals() })

type StoreSource = 'option' | 'settings' | 'default'
type Settings = { language: string | null; store_dir: { saved: string | null; active: string; source: StoreSource } }
const store = (source: StoreSource, active: string, saved: string | null = null): Settings => ({ language: null, store_dir: { saved, active, source } })

// The service's settings as the REST API keeps them (SP-GEVANNI-139): a PUT saves only the keys it sends, answers with
// the same shape as a GET, and never changes the location in use. `reject` answers a PUT in place of saving it.
function settingsService(initial: Settings, reject?: (body: Record<string, unknown>) => Response | undefined) {
  const state = structuredClone(initial)
  const puts: Record<string, unknown>[] = []
  const api = mockApi([trial('saved')], (url, init) => {
    if (url !== '/api/settings') return undefined
    if (init?.method !== 'PUT') return json(state)
    const body = JSON.parse(String(init.body)) as Record<string, unknown>
    puts.push(body)
    const rejected = reject?.(body)
    if (rejected) return rejected
    if ('language' in body) state.language = body.language as string | null
    if ('store_dir' in body) state.store_dir.saved = body.store_dir as string | null
    return json(state)
  })
  return { api, state, puts }
}

function menu() { return screen.getByRole('navigation', { name: 'Menu' }) }
async function storeSection() { return screen.findByRole('region', { name: 'Store location' }) }
// The value the store location's list shows for a name, such as "In use".
function fact(section: HTMLElement, name: string) {
  const term = [...section.querySelectorAll('dt')].find(item => item.textContent === name)
  return term?.nextElementSibling?.textContent ?? null
}
const optionNames = async () => (await screen.findAllByRole('option')).map(option => option.textContent?.replace('✓', ''))
async function saveLocation(section: HTMLElement, location: string) {
  const field = within(section).getByRole('textbox', { name: 'New location' })
  await userEvent.clear(field)
  await userEvent.type(field, location)
  await userEvent.click(within(section).getByRole('button', { name: 'Save location' }))
}

const later = /takes effect the next time the service starts/
const copy = /cannot be shown until you copy them into the new store/
const pendingSaved = 'The service will use the saved location the next time it starts. Until then it keeps using the location in use.'
const pendingDefault = 'The service will use the default location the next time it starts. Until then it keeps using the location in use.'

// A German dictionary that has only some keys; the others show in English (SP-GEVANNI-132).
const german = { playground: { menu: { home: 'Startseite', models: 'Modelle', settings: 'Einstellungen' }, settingsScreen: { title: 'Einstellungen', language: 'Anzeigesprache' } } }

test('[SP-GEVANNI-140] a display language chosen in Settings is saved, shows every screen in its dictionary from then on, and shows them again when the WebUI is opened again', async () => {
  addLanguage('de', german)
  const service = settingsService(store('default', '/srv/gevanni/store'))
  await act(async () => { renderAt('/settings') })
  const language = await screen.findByRole('combobox', { name: 'Display language' })
  expect(language.textContent).toContain('Not set (English)')
  await userEvent.click(language)
  // The languages the WebUI has dictionaries for, each in its own name, after the choice of none.
  expect(await optionNames()).toEqual(['Not set (English)', 'Deutsch', 'English'])
  await userEvent.click(screen.getByRole('option', { name: 'Deutsch' }))

  expect(await screen.findByRole('combobox', { name: 'Anzeigesprache' })).toBeTruthy()
  expect(service.puts).toEqual([{ language: 'de' }])
  expect(service.state.language).toBe('de')
  expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Einstellungen')
  expect(within(menu()).getAllByRole('link').map(link => link.textContent)).toEqual(['Startseite', 'Modelle', 'Einstellungen'])
  expect(document.documentElement.lang).toBe('de')
  await act(async () => { fireEvent.click(within(menu()).getByRole('link', { name: 'Startseite' })) })
  expect(await screen.findByRole('region', { name: /^History/ })).toBeTruthy()
  expect(within(menu()).getByRole('link', { name: 'Modelle' })).toBeTruthy()

  // Opening the WebUI again starts from English and shows the saved language once the service answers.
  cleanup()
  await act(async () => { await setDisplayLanguage(null) })
  await act(async () => { renderAt('/') })
  expect(await screen.findByRole('link', { name: 'Startseite' })).toBeTruthy()
  expect(document.documentElement.lang).toBe('de')

  // Choosing none saves none, and the screens are in English again.
  await act(async () => { fireEvent.click(within(menu()).getByRole('link', { name: 'Einstellungen' })) })
  await userEvent.click(await screen.findByRole('combobox', { name: 'Anzeigesprache' }))
  await userEvent.click(await screen.findByRole('option', { name: 'Not set (English)' }))
  expect(await screen.findByRole('combobox', { name: 'Display language' })).toBeTruthy()
  expect(service.puts).toEqual([{ language: 'de' }, { language: null }])
  expect(within(menu()).getAllByRole('link').map(link => link.textContent)).toEqual(['Home', 'Models', 'Settings'])
  expect(document.documentElement.lang).toBe('en')
})

// Whether a select marks the value it shows as unset, which its stylesheet draws in an empty field's placeholder color,
// as the form's selects mark their Not set.
const markedUnset = (select: HTMLElement) => select.hasAttribute('data-unset')

test('[SP-GEVANNI-140] the display language marks its Not set (English) as unset, as the form marks its Not set, and a chosen language is not marked', async () => {
  const service = settingsService(store('default', '/srv/gevanni/store'))
  renderAt('/settings')
  const language = await screen.findByRole('combobox', { name: 'Display language' })
  expect(language.textContent).toContain('Not set (English)')
  expect(markedUnset(language)).toBe(true)

  await userEvent.click(language)
  await userEvent.click(await screen.findByRole('option', { name: 'English' }))
  await waitFor(() => expect(service.state.language).toBe('en'))
  const chosen = await screen.findByRole('combobox', { name: 'Display language' })
  await waitFor(() => expect(chosen.textContent).toContain('English'))
  expect(chosen.textContent).not.toContain('Not set')
  expect(markedUnset(chosen)).toBe(false)

  await userEvent.click(chosen)
  await userEvent.click(await screen.findByRole('option', { name: 'Not set (English)' }))
  await waitFor(() => expect(service.state.language).toBeNull())
  const cleared = await screen.findByRole('combobox', { name: 'Display language' })
  await waitFor(() => expect(cleared.textContent).toContain('Not set (English)'))
  expect(markedUnset(cleared)).toBe(true)
})

test('[SP-GEVANNI-140] a saved display language without a dictionary shows the screens in English and stays chosen in Settings', async () => {
  settingsService({ ...store('default', '/srv/gevanni/store'), language: 'fr' })
  renderAt('/settings')
  const language = await screen.findByRole('combobox', { name: 'Display language' })
  await waitFor(() => expect(language.textContent).toContain('français'))
  expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Settings')
  expect(document.documentElement.lang).toBe('en')
})

test('[SP-GEVANNI-140] the store location shows the location in use and how it was chosen apart from the saved one, and a saved location waits for the next start of the service', async () => {
  const service = settingsService(store('default', '/srv/gevanni/store'))
  renderAt('/settings')
  const section = await storeSection()
  await waitFor(() => expect(fact(section, 'In use')).toBe('/srv/gevanni/store'))
  expect(fact(section, 'Chosen by')).toBe('The default: store under the service root')
  expect(fact(section, 'Saved')).toBe('Not set')
  expect(within(section).getByText(later)).toBeTruthy()
  expect(within(section).getByText(copy)).toBeTruthy()
  expect(within(section).queryByRole('status')).toBeNull()
  expect((within(section).getByRole('button', { name: 'Clear saved location' }) as HTMLButtonElement).disabled).toBe(true)

  await saveLocation(section, '/Volumes/media/digestore')
  await waitFor(() => expect(fact(section, 'Saved')).toBe('/Volumes/media/digestore'))
  expect(service.puts).toEqual([{ store_dir: '/Volumes/media/digestore' }])
  expect(fact(section, 'In use')).toBe('/srv/gevanni/store')
  expect(within(section).getByRole('status').textContent).toBe(pendingSaved)

  await userEvent.click(within(section).getByRole('button', { name: 'Clear saved location' }))
  await waitFor(() => expect(fact(section, 'Saved')).toBe('Not set'))
  expect(service.puts).toEqual([{ store_dir: '/Volumes/media/digestore' }, { store_dir: null }])
  expect(within(section).queryByRole('status')).toBeNull()
})

test('[SP-GEVANNI-140] a location saved in Settings and in use shows no wait until another location is saved or the saved one is cleared', async () => {
  settingsService(store('settings', '/data/store', '/data/store'))
  renderAt('/settings')
  const section = await storeSection()
  await waitFor(() => expect(fact(section, 'Chosen by')).toBe('The location saved in Settings'))
  expect(fact(section, 'In use')).toBe('/data/store')
  expect(fact(section, 'Saved')).toBe('/data/store')
  expect(within(section).queryByRole('status')).toBeNull()

  await saveLocation(section, '/data/other')
  await waitFor(() => expect(fact(section, 'Saved')).toBe('/data/other'))
  expect(fact(section, 'In use')).toBe('/data/store')
  expect(within(section).getByRole('status').textContent).toBe(pendingSaved)

  await userEvent.click(within(section).getByRole('button', { name: 'Clear saved location' }))
  await waitFor(() => expect(fact(section, 'Saved')).toBe('Not set'))
  expect(within(section).getByRole('status').textContent).toBe(pendingDefault)
})

test('[SP-GEVANNI-140] Settings shows the store the service uses when the screen opens, after the service started again with the saved location', async () => {
  const service = settingsService(store('default', '/srv/gevanni/store', '/data/next'))
  renderAt('/settings')
  await waitFor(async () => expect(fact(await storeSection(), 'In use')).toBe('/srv/gevanni/store'))
  await userEvent.click(within(menu()).getByRole('link', { name: 'Home' }))
  await screen.findByRole('region', { name: /^History/ })

  // The service starts again while the WebUI stays open, and uses the saved location.
  service.state.store_dir = { saved: '/data/next', active: '/data/next', source: 'settings' }
  await userEvent.click(within(menu()).getByRole('link', { name: 'Settings' }))
  await waitFor(async () => expect(fact(await storeSection(), 'In use')).toBe('/data/next'))
  const section = await storeSection()
  expect(fact(section, 'Chosen by')).toBe('The location saved in Settings')
  expect(within(section).queryByRole('status')).toBeNull()
})

test('[SP-GEVANNI-140] when gev serve was given the store location, Settings says a saved location does not take effect', async () => {
  settingsService(store('option', '/mnt/cli-store', '/data/store'))
  renderAt('/settings')
  const section = await storeSection()
  await waitFor(() => expect(fact(section, 'Chosen by')).toBe('The --store-dir option of gev serve'))
  expect(fact(section, 'In use')).toBe('/mnt/cli-store')
  expect(fact(section, 'Saved')).toBe('/data/store')
  expect(within(section).getByText(/does not take effect while gev serve is started with --store-dir/)).toBeTruthy()
  expect(within(section).queryByRole('status')).toBeNull()
})

test('[SP-GEVANNI-140] a store location the service rejects shows the reason at the field and leaves the saved location as it was', async () => {
  const reason = 'Store location must be an absolute path'
  const service = settingsService(store('default', '/srv/gevanni/store'), body => typeof body.store_dir === 'string' && !body.store_dir.startsWith('/')
    ? json({ error: { type: 'request_validation', issues: [{ location: ['body', 'store_dir'], message: reason }] } }, 422)
    : undefined)
  renderAt('/settings')
  const section = await storeSection()
  await waitFor(() => expect(fact(section, 'In use')).toBe('/srv/gevanni/store'))
  await saveLocation(section, 'relative/store')

  const field = within(section).getByRole('textbox', { name: 'New location' })
  await waitFor(() => expect(field.getAttribute('aria-invalid')).toBe('true'))
  expect(document.getElementById(field.getAttribute('aria-describedby')!)?.textContent).toBe(reason)
  expect(service.puts).toEqual([{ store_dir: 'relative/store' }])
  expect(service.state.store_dir.saved).toBeNull()
  expect(fact(section, 'Saved')).toBe('Not set')
  expect((field as HTMLInputElement).value).toBe('relative/store')

  // Saving an absolute path afterwards clears the reason.
  await saveLocation(section, '/srv/other')
  await waitFor(() => expect(fact(section, 'Saved')).toBe('/srv/other'))
  expect(field.getAttribute('aria-invalid')).toBeNull()
  expect(within(section).queryByText(reason)).toBeNull()
})

test('[SP-GEVANNI-140] with a service that has no settings API, Settings says it cannot read them and the other screens stay in English', async () => {
  mockApi([trial('saved')])
  renderAt('/settings')
  expect(await screen.findByRole('heading', { name: 'Could not read the settings' })).toBeTruthy()
  expect(screen.getByText(/Request failed \(404\)|Not Found/)).toBeTruthy()
  expect(screen.queryByRole('combobox', { name: 'Display language' })).toBeNull()
  expect(screen.queryByRole('region', { name: 'Store location' })).toBeNull()

  await userEvent.click(within(menu()).getByRole('link', { name: 'Home' }))
  expect(await screen.findByRole('region', { name: /^History/ })).toBeTruthy()
  expect(document.documentElement.lang).toBe('en')
})

test('[SP-GEVANNI-140] a store location may break only after a slash, so that no folder name is split across lines', async () => {
  const active = '/Users/alex/Projects/gevanni-store/run-20261209T195145+0900/media/store'
  const saved = '/Volumes/media/digestore'
  settingsService(store('settings', active, saved))
  renderAt('/settings')
  const section = await storeSection()
  await waitFor(() => expect(fact(section, 'In use')).toBe(active))
  for (const [name, path] of [['In use', active], ['Saved', saved]]) {
    const code = [...section.querySelectorAll('dt')].find(term => term.textContent === name)!.nextElementSibling!.querySelector('code')!
    // Each folder name with its slash is one piece, and a break may come only between pieces.
    const pieces = [...code.children].filter(child => child.tagName !== 'WBR')
    expect(pieces.map(piece => piece.textContent)).toEqual(path.split(/(?<=\/)/))
    expect([...code.children].map(child => child.tagName === 'WBR')).toEqual(pieces.flatMap((_, index) => index ? [true, false] : [false]))
    expect(code.textContent).toBe(path)
  }
})
