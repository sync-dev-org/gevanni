import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { imageModelPath, mockApi, renderAt, trial } from './testApi'

afterEach(() => { vi.unstubAllGlobals() })

function menu() { return screen.getByRole('navigation', { name: 'Menu' }) }
// The menu items marked as the screen that is open.
function marked(nav: HTMLElement) {
  return within(nav).getAllByRole('link').filter(link => link.getAttribute('aria-current') === 'page').map(link => link.textContent)
}

test('[SP-GEVANNI-135] the menu at the left of every screen moves to Home, Models and Settings and marks the screen that is open', async () => {
  mockApi([trial('saved')])
  renderAt('/')
  const nav = await screen.findByRole('navigation', { name: 'Menu' })
  expect(within(nav).getAllByRole('link').map(link => [link.textContent, link.getAttribute('href')])).toEqual([['Home', '/'], ['Models', '/models'], ['Settings', '/settings']])
  expect(marked(nav)).toEqual(['Home'])
  expect(screen.queryByRole('button', { name: 'Open menu' })).toBeNull()

  await userEvent.click(within(nav).getByRole('link', { name: 'Models' }))
  expect(window.location.pathname).toBe('/models')
  expect(await screen.findByRole('heading', { level: 1, name: /^Models/ })).toBeTruthy()
  expect(marked(menu())).toEqual(['Models'])

  // A model page and a job's result page belong to Models.
  for (const path of [imageModelPath, '/jobs/saved']) {
    cleanup()
    renderAt(path)
    await screen.findByRole('form', { name: 'Job editor' })
    expect(marked(menu())).toEqual(['Models'])
  }
  await userEvent.click(within(menu()).getByRole('link', { name: 'Settings' }))
  expect(window.location.pathname).toBe('/settings')
  expect(await screen.findByRole('heading', { level: 1, name: 'Settings' })).toBeTruthy()
  expect(marked(menu())).toEqual(['Settings'])

  await userEvent.click(within(menu()).getByRole('link', { name: 'Home' }))
  expect(window.location.pathname).toBe('/')
  expect(await screen.findByRole('region', { name: /^History/ })).toBeTruthy()
  expect(marked(menu())).toEqual(['Home'])

  // A URL for no screen keeps the menu and marks nothing.
  cleanup()
  renderAt('/elsewhere')
  await screen.findByText('This page does not exist.')
  expect(marked(menu())).toEqual([])
})

test('[SP-GEVANNI-135] on a phone the menu opens from the bar, and choosing a screen moves there and closes the menu', async () => {
  vi.stubGlobal('innerWidth', 390)
  mockApi([])
  renderAt(imageModelPath)
  await screen.findByRole('form', { name: 'Job editor' })
  expect(screen.queryByRole('navigation', { name: 'Menu' })).toBeNull()

  // The bar names the screen; the brand, a way home, is in the menu.
  await userEvent.click(screen.getByRole('button', { name: 'Open menu' }))
  const nav = await screen.findByRole('navigation', { name: 'Menu' })
  expect(screen.getByRole('link', { name: 'gevanni Playground home' }).getAttribute('href')).toBe('/')
  expect(marked(nav)).toEqual(['Models'])
  await userEvent.click(within(nav).getByRole('link', { name: 'Settings' }))
  expect(window.location.pathname).toBe('/settings')
  await waitFor(() => expect(screen.queryByRole('navigation', { name: 'Menu' })).toBeNull())
  expect(await screen.findByRole('heading', { level: 1, name: 'Settings' })).toBeTruthy()

  await userEvent.click(screen.getByRole('button', { name: 'Open menu' }))
  expect(marked(await screen.findByRole('navigation', { name: 'Menu' }))).toEqual(['Settings'])
  await userEvent.click(within(menu()).getByRole('link', { name: 'Home' }))
  expect(window.location.pathname).toBe('/')
  await waitFor(() => expect(screen.queryByRole('navigation', { name: 'Menu' })).toBeNull())
  expect(await screen.findByRole('region', { name: /^History/ })).toBeTruthy()

  // The menu also closes without a choice.
  await userEvent.click(screen.getByRole('button', { name: 'Open menu' }))
  await screen.findByRole('navigation', { name: 'Menu' })
  await userEvent.click(screen.getByRole('button', { name: 'Close menu' }))
  await waitFor(() => expect(screen.queryByRole('navigation', { name: 'Menu' })).toBeNull())
  expect(window.location.pathname).toBe('/')
})
