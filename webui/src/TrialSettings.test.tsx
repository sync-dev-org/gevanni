import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import type { RJSFSchema } from '@rjsf/utils'
import { TrialHistory } from './TrialHistory'
import { editModel, trial, uploadedInput } from './testApi'

function settings(id: string) {
  const row = screen.getAllByRole('article').find(item => item.getAttribute('data-trial-id') === id)!
  return within(row)
}

test('[SP-GEVANNI-90] each trial lists its sent settings and marks the values changed since the same model\'s previous trial', () => {
  const newest = trial('newest')
  newest.job!.parameters = { ...newest.job!.parameters, prompt: 'A heron' }
  const other = trial('other')
  other.job!.app_id = editModel
  other.job!.parameters = { prompt: 'Edit', image_urls: [uploadedInput] }
  const oldest = trial('oldest')
  render(<MemoryRouter><TrialHistory trials={[newest, other, oldest]} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)

  expect(settings('newest').getByText('1 change from this model’s previous job')).toBeTruthy()
  // The slate is headed by the prompt as well (SP-GEVANNI-128): the value is the one in the settings list.
  expect(settings('newest').getByText('A heron', { selector: 'dd' }).textContent).toBe('A heron (changed)')
  expect(settings('newest').getByText('{"width":768,"height":512}').textContent).toBe('{"width":768,"height":512}')
  expect(settings('other').getByText('reference.png')).toBeTruthy()
  expect(settings('other').queryByText(/previous job|\(changed\)/)).toBeNull()
  expect(settings('oldest').getByText('A kingfisher', { selector: 'dd' })).toBeTruthy()
  expect(settings('oldest').queryByText(/previous job|\(changed\)/)).toBeNull()
})

test('[SP-GEVANNI-90] a parameter the same model\'s previous trial set and this trial left out is listed as unset and changed', () => {
  const newest = trial('newest')
  newest.job!.parameters = { prompt: 'A kingfisher' }
  render(<MemoryRouter><TrialHistory trials={[newest, trial('oldest')]} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)

  expect(settings('newest').getByText('1 change from this model’s previous job')).toBeTruthy()
  expect(settings('newest').getByText('image_size').nextElementSibling?.textContent).toBe('Not set (changed)')
})

// The model's parameter schema, whose titles the form shows as the fields' names (SP-GEVANNI-88).
const titled: RJSFSchema = { type: 'object', properties: {
  prompt: { type: 'string', title: 'Prompt' },
  prompt_expansion_mode: { type: 'string', title: 'Prompt Expansion Mode' },
  aspect_ratio: { type: 'string', title: 'Aspect Ratio' },
  width: { type: 'integer', title: 'Width' },
  height: { type: 'integer', title: 'Height' },
} }
const names = (id: string) => [...settings(id).getAllByRole('term')].map(term => term.textContent)

test('[SP-GEVANNI-90] Sent settings names each parameter by its schema title, as the form does, and a parameter the schema lacks by its key', () => {
  const item = trial('titled')
  item.job!.parameters = { prompt: 'A heron', prompt_expansion_mode: 'balanced', legacy_flag: true }
  render(<MemoryRouter><TrialHistory trials={[item]} schema={titled} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
  expect(names('titled')).toEqual(['Prompt', 'Prompt Expansion Mode', 'legacy_flag', 'Iterations', 'Max concurrency'])
})

test('[SP-GEVANNI-90] Sent settings lists each matrix axis on a line of its own, by the parameters it varies and its values', () => {
  const item = trial('matrix')
  item.job!.parameters = { prompt: 'A heron' }
  item.job!.matrix_axes = { mode: 'cartesian', axes: [
    { field: 'aspect_ratio', values: ['16:9', '1:1', '9:16'] },
    { fields: ['width', 'height'], value_set: [[512, 768], [1024, null]] },
  ] }
  render(<MemoryRouter><TrialHistory trials={[item]} schema={titled} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
  const matrix = settings('matrix').getByText('Matrix axes').closest('div')!
  expect(within(matrix).getAllByRole('listitem').map(line => line.textContent)).toEqual([
    'Aspect Ratio × 3: 16:9, 1:1, 9:16',
    'Width + Height × 2: (512, 768), (1024, Job’s value)',
  ])
  expect(settings('matrix').queryByText(/"mode"|"axes"/)).toBeNull()
})

test('[SP-GEVANNI-44] [SP-GEVANNI-90] a matrix value of null reads as the job’s value, as the form names it, in Sent settings and in the heading of its task, and a parameter left unset outside the matrix still reads as Not set', () => {
  const item = trial('matrix')
  // The earlier job of the model set image_size, which this job leaves unset.
  item.job!.parameters = { prompt: 'A heron' }
  item.job!.matrix_axes = { mode: 'cartesian', axes: [{ field: 'prompt', values: ['A kingfisher', null] }] }
  item.tasks[0].label = { prompt: null }
  render(<MemoryRouter><TrialHistory trials={[item, trial('oldest')]} schema={titled} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)
  const matrix = settings('matrix').getByText('Matrix axes').closest('div')!
  expect(within(matrix).getAllByRole('listitem').map(line => line.textContent)).toEqual(['Prompt × 2: A kingfisher, Job’s value'])
  const task = within(settings('matrix').getByRole('region', { name: 'Task 1' }))
  expect(task.getByText('Prompt: Job’s value')).toBeTruthy()
  expect(task.queryByText(/Not set/)).toBeNull()
  expect(settings('matrix').getByText('image_size').nextElementSibling?.textContent).toBe('Not set (changed)')
})
