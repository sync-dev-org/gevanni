import { render, screen, within } from '@testing-library/react'
import type { RJSFSchema } from '@rjsf/utils'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { TrialHistory } from './TrialHistory'
import { trial } from './testApi'
import type { Trial } from './types'

afterEach(() => { vi.unstubAllGlobals() })

function show(item: Trial, schema?: RJSFSchema) {
  render(<MemoryRouter><TrialHistory trials={[item]} schema={schema} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
}
// The text the job's slate shows in view, leaving out Sent settings while it is closed.
function shownText(text: string) {
  return within(screen.getByRole('article')).queryAllByText(text).filter(element => !element.closest('[hidden]'))
}

// A song model's parameters: a one-line voice, then the lyrics and a style note, both written over several lines.
const songSchema: RJSFSchema = {
  type: 'object',
  properties: {
    voice: { type: 'string', title: 'Voice', ui: { important: true } },
    lyrics: { anyOf: [{ type: 'string' }, { type: 'null' }], title: 'Lyrics', ui: { field: 'textarea' } },
    style: { type: 'string', title: 'Style', ui: { field: 'textarea' } },
  },
} as RJSFSchema

test('[SP-GEVANNI-162] on a narrow screen the slate of a model without a prompt shows the first text its schema writes over several lines', () => {
  vi.stubGlobal('innerWidth', 390)
  const song = trial('song')
  song.job!.parameters = { voice: 'Kore', lyrics: 'Verse one', style: 'Warm and slow' }
  show(song, songSchema)
  expect(within(screen.getByRole('article')).getByRole('button', { name: /^Sent settings/ }).getAttribute('aria-expanded')).toBe('false')
  expect(shownText('Verse one')).toHaveLength(1)
  expect(shownText('Kore')).toHaveLength(0)
  expect(shownText('Warm and slow')).toHaveLength(0)
})

test('[SP-GEVANNI-162] on a narrow screen the slate of a model with a prompt shows only the prompt, and nothing when the prompt is empty', () => {
  vi.stubGlobal('innerWidth', 390)
  const schema = { type: 'object', properties: { negative_prompt: { type: 'string', ui: { field: 'textarea' } }, prompt: { type: 'string', ui: { field: 'textarea' } } } } as RJSFSchema
  const image = trial('image')
  image.job!.parameters = { negative_prompt: 'Blur', prompt: 'A heron' }
  show(image, schema)
  expect(shownText('A heron')).toHaveLength(1)
  expect(shownText('Blur')).toHaveLength(0)
  image.job!.parameters = { negative_prompt: 'Blur', prompt: '' }
  render(<MemoryRouter><TrialHistory trials={[{ ...image, id: 'empty' }]} schema={schema} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
  const empty = screen.getAllByRole('article').find(item => item.getAttribute('data-trial-id') === 'empty')!
  expect(within(empty).queryAllByText('Blur').filter(element => !element.closest('[hidden]'))).toHaveLength(0)
})

test('[SP-GEVANNI-90] a task’s heading names the matrix values by the parameters’ titles, as Sent settings does, and a key the schema lacks as it is', () => {
  const schema = { type: 'object', properties: { aspect_ratio: { type: 'string', title: 'Aspect Ratio' } } } as RJSFSchema
  const item = trial('matrix')
  item.tasks[0].label = { aspect_ratio: '16:9', seed: 3 }
  show(item, schema)
  const task = within(screen.getByRole('region', { name: 'Task 1' }))
  expect(task.getByText('Aspect Ratio: 16:9')).toBeTruthy()
  expect(task.getByText('seed: 3')).toBeTruthy()
  expect(task.queryByText(/^aspect_ratio/)).toBeNull()
})
