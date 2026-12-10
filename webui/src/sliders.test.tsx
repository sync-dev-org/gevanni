import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { expect, test } from 'vitest'
import type { ErrorSchema, RJSFSchema } from '@rjsf/utils'
import { SchemaForm } from './SchemaForm'
import { rangeOf, slideTo } from './RangeField'
import falMinimax from './fixtures/fal-minimax-reference-to-video.json'
import falGeminiTts from './fixtures/fal-gemini-tts.json'
import { showPseudoLanguage } from './testI18n'

const minimax = falMinimax as RJSFSchema
const geminiTts = falGeminiTts as RJSFSchema
// minimax's duration without its ui.important, so that it does not fold the fields beside it into Additional Settings.
const { ui: _ui, ...duration } = minimax.properties!.duration as RJSFSchema & { ui?: unknown }
const { ui: _middleUi, ...middleFrameTime } = minimax.properties!.middle_frame_time as RJSFSchema & { ui?: unknown }
// kling/v4/flash/text-to-video's duration, as the REST API returns it.
const wholeSeconds: RJSFSchema = { type: 'integer', title: 'Duration', minimum: 3, maximum: 20, default: 5, description: 'Video duration in seconds (3-20).' }

function EditingForm({ schema, initial = {}, errors, disabled }: { schema: RJSFSchema; initial?: Record<string, unknown>; errors?: ErrorSchema; disabled?: boolean }) {
  const [value, setValue] = useState(initial)
  return <><SchemaForm schema={schema} value={value} onChange={setValue} errors={errors} disabled={disabled} /><output data-testid="parameters">{JSON.stringify(value)}</output></>
}
const sent = () => JSON.parse(screen.getByTestId('parameters').textContent!) as Record<string, unknown>
const one = (name: string, field: RJSFSchema): RJSFSchema => ({ type: 'object', properties: { [name]: field } })
const slider = (name: string) => screen.getByRole('slider', { name }) as HTMLInputElement
const numberField = (name: string) => screen.getByRole('spinbutton', { name }) as HTMLInputElement
const fieldOf = (element: Element) => element.closest('.schema-field') as HTMLElement

test('[SP-GEVANNI-88] a number field with both bounds shows a slider with the schema range and step beside its number field, at the default', () => {
  render(<EditingForm schema={one('duration', duration)} />)
  const track = slider('Duration')
  expect([track.min, track.max, track.step, track.value]).toEqual(['0.92', '15', '0.1', '5'])
  expect(numberField('Duration').value).toBe('5')
  const field = fieldOf(track)
  expect(field.contains(numberField('Duration'))).toBe(true)
  expect(within(field).getByText('0.92')).toBeTruthy()
  expect(within(field).getByText('15')).toBeTruthy()
  expect(sent()).toEqual({ duration: 5 })
})

test.each([
  { rule: 'an integer of eight values', field: { type: 'integer', minimum: 1, maximum: 8, default: 1 }, slider: false },
  { rule: 'an integer of nine values', field: { type: 'integer', minimum: 1, maximum: 9, default: 1 }, slider: true },
  { rule: 'more than 1000 steps', field: { type: 'integer', minimum: 0, maximum: 4294967295 }, slider: false },
  { rule: 'only a lower bound', field: { type: 'number', minimum: 0, default: 1 }, slider: false },
  { rule: 'no bounds, whatever its name', field: { type: 'number', default: 5 }, slider: false },
  { rule: 'numeric choices', field: { type: 'integer', enum: [3, 5, 10, 15, 20, 25, 30, 35, 40], default: 5 }, slider: false },
  { rule: 'both bounds, whatever its name', field: { type: 'number', minimum: 0, maximum: 1, default: 0.5 }, slider: true },
])('[SP-GEVANNI-88] the schema alone decides the slider: $rule', ({ field, slider: shown }) => {
  render(<SchemaForm schema={one('duration', { title: 'Duration', ...field } as RJSFSchema)} value={{}} onChange={() => {}} />)
  expect(Boolean(screen.queryByRole('slider', { name: 'Duration' }))).toBe(shown)
})

test('[SP-GEVANNI-88] the slider step is multipleOf, 1 for integers, or a hundredth of the width rounded down to a power of ten', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    quarter: { type: 'number', title: 'Quarter', minimum: 0, maximum: 4, multipleOf: 0.25, default: 1 },
    steps: { type: 'integer', title: 'Steps', minimum: 1, maximum: 50, default: 28 },
    strength: { type: 'number', title: 'Strength', minimum: 0, maximum: 1, default: 0.5 },
  } }} value={{}} onChange={() => {}} />)
  expect(slider('Quarter').step).toBe('0.25')
  expect(slider('Steps').step).toBe('1')
  expect(slider('Strength').step).toBe('0.01')
})

test('[SP-GEVANNI-88] keys move the slider along the step grid of the schema, from the bounds too, and send numbers of its type', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={{ type: 'object', properties: { duration, whole: { ...wholeSeconds, title: 'Whole' } } }} initial={{ duration: 0.92 }} />)
  slider('Duration').focus()
  await user.keyboard('{ArrowRight}')
  expect(sent().duration).toBe(1)
  await user.keyboard('{ArrowRight}')
  expect(sent().duration).toBe(1.1)
  await user.keyboard('{ArrowLeft}{ArrowLeft}')
  expect(sent().duration).toBe(0.92)
  slider('Whole').focus()
  await user.keyboard('{ArrowRight}')
  expect(sent().whole).toBe(6)
  expect(slider('Whole').value).toBe('6')
  expect(numberField('Whole').value).toBe('6')
})

test('[SP-GEVANNI-88] a typed number moves the slider, and a number outside the range stays as typed for the service to judge', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={one('duration', duration)} />)
  await user.clear(numberField('Duration'))
  await user.type(numberField('Duration'), '8.25')
  expect(sent().duration).toBe(8.25)
  expect(slider('Duration').value).toBe('8.25')
  await user.clear(numberField('Duration'))
  await user.type(numberField('Duration'), '20')
  expect(sent().duration).toBe(20)
  expect(numberField('Duration').value).toBe('20')
  expect(slider('Duration').value).toBe('15')
})

test('[SP-GEVANNI-88] [SP-GEVANNI-132] Reset appears only away from the default and returns the field to it', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={one('duration', duration)} />)
  expect(screen.queryByRole('button', { name: /^Reset/ })).toBeNull()
  await user.clear(numberField('Duration'))
  await user.type(numberField('Duration'), '8')
  await user.click(screen.getByRole('button', { name: 'Reset to 5' }))
  expect(sent().duration).toBe(5)
  expect(slider('Duration').value).toBe('5')
  expect(screen.queryByRole('button', { name: /^Reset/ })).toBeNull()
})

test('[SP-GEVANNI-88] [SP-GEVANNI-132] a field that may be unset starts unset with its switch off, and the switch, the number field and the slider set it', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={one('middle_frame_time', middleFrameTime)} />)
  const set = screen.getByRole('switch', { name: 'Set Middle Frame Time' })
  const number = numberField('Middle Frame Time')
  expect(set.getAttribute('aria-checked')).toBe('false')
  expect(number.value).toBe('')
  expect(number.placeholder).toBe('Not set')
  expect(sent()).toEqual({ middle_frame_time: null })
  // Open bounds: the slider stops one step inside them, and the scale says the bound is not reached.
  expect([slider('Middle Frame Time').min, slider('Middle Frame Time').max]).toEqual(['0.1', '14.9'])
  const field = fieldOf(number)
  expect(within(field).getByText('> 0')).toBeTruthy()
  expect(within(field).getByText('< 15')).toBeTruthy()
  await user.click(set)
  expect(sent().middle_frame_time).toBe(7.5)
  expect(set.getAttribute('aria-checked')).toBe('true')
  await user.click(set)
  expect(sent().middle_frame_time).toBeNull()
  await user.type(number, '3')
  expect(sent().middle_frame_time).toBe(3)
  expect(set.getAttribute('aria-checked')).toBe('true')
  await user.clear(number)
  expect(sent().middle_frame_time).toBeNull()
  await user.click(set)
  expect(sent().middle_frame_time).toBe(3)
})

test('[SP-GEVANNI-88] a validation failure from the service shows under the slider and marks its number field', () => {
  const errors: ErrorSchema = { duration: {} }
  errors.duration!.__errors = ['Input should be less than or equal to 15']
  render(<EditingForm schema={one('duration', duration)} initial={{ duration: 20 }} errors={errors} />)
  const message = screen.getByText('Input should be less than or equal to 15')
  expect(fieldOf(message)).toBe(fieldOf(slider('Duration')))
  expect(numberField('Duration').getAttribute('aria-invalid')).toBe('true')
})

test('[SP-GEVANNI-88] a disabled form disables the slider, the number field, Reset and the switch', () => {
  render(<EditingForm schema={{ type: 'object', properties: { duration, middle_frame_time: middleFrameTime } }} initial={{ duration: 8 }} disabled />)
  expect(slider('Duration').disabled).toBe(true)
  expect(numberField('Duration').disabled).toBe(true)
  expect((screen.getByRole('button', { name: 'Reset to 5' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByRole('switch', { name: 'Set Middle Frame Time' }).hasAttribute('data-disabled')).toBe(true)
})

test('[SP-GEVANNI-88] an integer field of at most 20 values marks each value, and the default is marked on the track', () => {
  render(<SchemaForm schema={{ type: 'object', properties: {
    whole: { ...wholeSeconds, title: 'Whole' },
    long: { type: 'integer', title: 'Long', minimum: 1, maximum: 30, default: 5 },
    duration,
  } } as RJSFSchema} value={{}} onChange={() => {}} />)
  const marks = (name: string) => fieldOf(slider(name)).querySelectorAll('.range-tick').length
  expect(marks('Whole')).toBe(18)
  expect(marks('Long')).toBe(0)
  expect(marks('Duration')).toBe(0)
  for (const name of ['Whole', 'Long', 'Duration']) expect(fieldOf(slider(name)).querySelectorAll('.range-default'), name).toHaveLength(1)
})

test('[SP-GEVANNI-161] a folded slider field counts as changed until Reset returns it to the default', async () => {
  const user = userEvent.setup()
  render(<EditingForm schema={geminiTts} initial={{ prompt: 'Hello' }} />)
  const trigger = screen.getByRole('button', { name: /^Additional Settings/ })
  await user.click(trigger)
  slider('Temperature').focus()
  await user.keyboard('{ArrowRight}')
  expect(trigger.textContent).toContain('1 changed')
  await user.click(screen.getByRole('button', { name: /^Reset to / }))
  expect(trigger.textContent).not.toMatch(/changed/)
})

test('[SP-GEVANNI-88] a drag that comes within 2% of the width of the default stops on it; keys and track presses do not', () => {
  const range = rangeOf(duration)!
  expect(slideTo(range, 5.2, 'drag')).toBe(5)
  expect(slideTo(range, 5.4, 'drag')).toBe(5.4)
  expect(slideTo(range, 5.2, 'keyboard')).toBe(5.2)
  expect(slideTo(range, 5.2, 'track-press')).toBe(5.2)
  // Values land on the step grid, never on the grid that starts at the lower bound, and stop at the bounds.
  expect(slideTo(range, 8.02, 'track-press')).toBe(8)
  expect(slideTo(range, 0.93, 'drag')).toBe(0.92)
  expect(slideTo(range, 15.04, 'drag')).toBe(15)
})

test('[SP-GEVANNI-132] the slider field\'s own words come from the dictionary, and the field\'s name and bounds stay as the schema gives them', async () => {
  await showPseudoLanguage()
  render(<EditingForm schema={{ type: 'object', properties: { duration, middle_frame_time: middleFrameTime } }} initial={{ duration: 8 }} />)
  expect(screen.getByRole('button', { name: '⟦Reset to 5⟧' })).toBeTruthy()
  expect(screen.getByRole('switch', { name: '⟦Set Middle Frame Time⟧' })).toBeTruthy()
  expect(numberField('Middle Frame Time').placeholder).toBe('⟦Not set⟧')
  const field = fieldOf(slider('Middle Frame Time'))
  expect(within(field).getByText('⟦> 0⟧')).toBeTruthy()
  expect(within(field).getByText('⟦< 15⟧')).toBeTruthy()
  expect(within(fieldOf(slider('Duration'))).getByText('0.92')).toBeTruthy()
})
