import { expect, test } from 'vitest'
import playground from './playground.css?raw'
import tokens from './ui/tokens.css?raw'
import ui from './ui/ui.css?raw'

// The declarations of the first rule whose selector list is exactly `selector`.
function declarations(css: string, selector: string) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const match = new RegExp(`(?:^|[{}])\\s*${escaped}\\s*{`, 'm').exec(css)
  if (!match) throw new Error(`No rule for ${selector}`)
  const at = match.index + match[0].length
  return css.slice(at, css.indexOf('}', at))
}

test('[SP-GEVANNI-90] Sent settings breaks a parameter’s name between its words, not inside a word', () => {
  const names = declarations(playground, '.settings-row dt')
  expect(names).not.toMatch(/overflow-wrap:\s*anywhere/)
  expect(names).toMatch(/overflow-wrap:\s*break-word/)
})

test('[SP-GEVANNI-90] a task’s failure record breaks a field’s name between its words, not inside a word', () => {
  const names = declarations(playground, '.failure-fields dt')
  expect(names).not.toMatch(/overflow-wrap:\s*anywhere/)
  expect(names).toMatch(/overflow-wrap:\s*break-word/)
})

test('[SP-GEVANNI-128] a history tile shows at most the first two lines of the prompt, keeping the prompt’s own line breaks', () => {
  const prompt = declarations(playground, '.job-prompt')
  expect(prompt).toMatch(/-webkit-line-clamp:\s*2\b/)
  expect(prompt).toMatch(/white-space:\s*pre-line/)
})

test('[SP-GEVANNI-42] [SP-GEVANNI-166] the two Run fields sit at the top of their row, so the note under Iterations leaves Max concurrency at its own height', () => {
  expect(declarations(playground, '.field-pair')).toMatch(/align-items:\s*start/)
})

test('[SP-GEVANNI-166] a table cell of a field with choices is as wide as its select needs to show the chosen value or Choose… whole, and a table wider than the form scrolls sideways', () => {
  expect(declarations(playground, '.matrix-table .matrix-cell-value:has(> .ui-select-field)')).toMatch(/min-width:\s*max-content/)
  expect(declarations(playground, '.matrix-table-scroll')).toMatch(/overflow-x:\s*auto/)
})

test('[SP-GEVANNI-166] in a table cell of a field of several types, the type select and the selects within the type are as wide as they need to show the chosen type and value whole, and a table wider than the form scrolls sideways', () => {
  expect(declarations(playground, '.matrix-table .schema-field .ui-select-field')).toMatch(/min-width:\s*max-content/)
  expect(declarations(playground, '.matrix-table-scroll')).toMatch(/overflow-x:\s*auto/)
})

// The gap of the first rule whose selector list is exactly `selector`, in playground.css.
const gap = (selector: string) => /(?:^|;)\s*gap:\s*([^;]+?)\s*(?:;|$)/.exec(declarations(playground, selector))?.[1]

test('[SP-GEVANNI-88] [SP-GEVANNI-166] a field of several types sets its type select and the chosen type’s controls apart by the space between the form’s fields, outside and in a varied value, and in a table cell keeps the width its selects need to show the chosen type and value whole', () => {
  const union = declarations(playground, '.schema-union')
  expect(union).toMatch(/display:\s*grid/)
  expect(gap('.schema-union')).toBe(gap('.schema-object, .schema-array'))
  // A minimum width of 0 would let the table narrow the cell below the selects' max-content width.
  expect(union).not.toMatch(/min-width:/)
})

test('[SP-GEVANNI-89] [SP-GEVANNI-166] the controls of one stored input under the File and Files select, its file’s input or uploaded file, its Upload and its failures, stay as close together as a field’s name and its control, and in a table cell keep the width the Upload needs', () => {
  const controls = declarations(playground, '.stored-input-controls')
  expect(controls).toMatch(/display:\s*grid/)
  expect(gap('.stored-input-controls')).toBe(gap('.schema-field'))
  // A minimum width of 0 would let the table narrow the cell below the Upload's width, so the input and the Upload would
  // stand out of the cell.
  expect(controls).not.toMatch(/min-width:/)
})

const withoutComments = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, '')
// The custom properties the `:root` rules of `css` declare, a later declaration of a name taking its place.
function rootProperties(css: string) {
  const properties = new Map<string, string>()
  for (const [, body] of withoutComments(css).matchAll(/:root\s*{([^}]*)}/g)) {
    for (const [, name, value] of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) properties.set(name, value.trim())
  }
  return properties
}
// A value with each var() replaced by the property's own value, as the browser computes it.
function resolve(value: string, properties: Map<string, string>): string {
  return value.replace(/var\((--[\w-]+)\)/g, (_, name: string) => resolve(properties.get(name) ?? '', properties))
}

test('[SP-GEVANNI-90] processing, waiting and never-sent states take three different colors, processing the progress color, and filmstrip’s shared tokens stay as they are', () => {
  const properties = rootProperties(tokens)
  // The first :root rule is the block kept identical to filmstrip's tokens.css.
  const shared = rootProperties(withoutComments(tokens).match(/:root\s*{[^}]*}/)![0])
  expect(shared.get('--status-processing')).toBe('var(--secondary)')
  const color = (css: string, selector: string) => resolve(/(?:^|;)\s*color:\s*([^;]+);/.exec(declarations(css, selector))![1].trim(), properties)
  const tones = ['processing', 'pending', 'unsent']
  const badges = tones.map(tone => color(ui, `.ui-status-${tone}`))
  expect(new Set(badges).size).toBe(3)
  expect(badges[0]).toBe(resolve('var(--progress)', properties))
  expect(tones.map(tone => color(playground, `.task-status[data-tone=${tone}]`))).toEqual(badges)
})

// The tokens that draw borders and outlines, whose values need not hold up as text.
const BORDER_TOKENS = ['--edge', '--border', '--border-strong']
// The custom properties a value reaches through var(), directly or through other properties.
function reached(value: string, properties: Map<string, string>): string[] {
  return [...value.matchAll(/var\((--[\w-]+)\)/g)].flatMap(([, name]) => [name, ...reached(properties.get(name) ?? '', properties)])
}
// A resolved color as sRGB channels from 0 to 255: a hex color, or a `color-mix(in srgb, …)` of two of them.
function rgb(color: string): number[] {
  const hex = /^#([0-9a-f]{6})$/i.exec(color.trim())
  if (hex) return [0, 2, 4].map(at => parseInt(hex[1].slice(at, at + 2), 16))
  const mix = /^color-mix\(in srgb,\s*(#[0-9a-f]{6})(?:\s+([\d.]+)%)?,\s*(#[0-9a-f]{6})(?:\s+([\d.]+)%)?\)$/i.exec(color.trim())
  if (!mix) throw new Error(`Not a color this test reads: ${color}`)
  const first = mix[2] !== undefined ? Number(mix[2]) / 100 : mix[4] !== undefined ? 1 - Number(mix[4]) / 100 : 0.5
  const [a, b] = [rgb(mix[1]), rgb(mix[3])]
  return a.map((channel, index) => channel * first + b[index] * (1 - first))
}
// WCAG 2.2's relative luminance and contrast ratio.
function luminance(color: string) {
  const [r, g, b] = rgb(color).map(channel => channel / 255).map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
function contrast(foreground: string, background: string) {
  const [light, dark] = [luminance(foreground), luminance(background)].sort((x, y) => y - x)
  return (light + 0.05) / (dark + 0.05)
}
// The text color a rule declares, with the properties it reaches and its contrast on the Stage and the Panel, where the
// history, the form and their frames sit.
function textColor(css: string, selector: string) {
  const properties = rootProperties(tokens)
  const value = /(?:^|;)\s*color:\s*([^;]+);/.exec(declarations(css, selector))![1].trim()
  const color = resolve(value, properties)
  return { tokens: reached(value, properties), stage: contrast(color, resolve('var(--stage)', properties)), panel: contrast(color, resolve('var(--panel)', properties)) }
}

test('[SP-GEVANNI-90] a never-sent task’s status is drawn in a text color at 4.5:1 or more on the Stage and the Panel, and keeps the dashed mark a waiting task’s status lacks', () => {
  for (const [css, selector] of [[ui, '.ui-status-unsent'], [playground, '.task-status[data-tone=unsent]']] as const) {
    const unsent = textColor(css, selector)
    expect(unsent.tokens.filter(name => BORDER_TOKENS.includes(name)), selector).toEqual([])
    expect(unsent.tokens.some(name => name.startsWith('--text')), selector).toBe(true)
    expect(unsent.stage, selector).toBeGreaterThanOrEqual(4.5)
    expect(unsent.panel, selector).toBeGreaterThanOrEqual(4.5)
  }
  expect(declarations(ui, '.ui-status-unsent')).toMatch(/outline:\s*1px dashed/)
  expect(declarations(ui, '.ui-status-pending')).not.toMatch(/outline/)
  expect(declarations(playground, '.task-waiting')).toMatch(/border:\s*1px dashed/)
})

test('[SP-GEVANNI-89] a stored input’s short digest is drawn in a text color at 4.5:1 or more on the Stage and the Panel', () => {
  const digest = textColor(playground, '.stored-input-digest')
  expect(digest.tokens.filter(name => BORDER_TOKENS.includes(name))).toEqual([])
  expect(digest.tokens.some(name => name.startsWith('--text'))).toBe(true)
  expect(digest.stage).toBeGreaterThanOrEqual(4.5)
  expect(digest.panel).toBeGreaterThanOrEqual(4.5)
})

test('[SP-GEVANNI-128] the mark between the breadcrumb’s places is drawn in a text color at 4.5:1 or more on the Stage and the Panel, not in a border color', () => {
  const mark = textColor(playground, '.crumbs li + li::before')
  expect(mark.tokens.filter(name => BORDER_TOKENS.includes(name))).toEqual([])
  expect(mark.tokens.some(name => name.startsWith('--text'))).toBe(true)
  expect(mark.stage).toBeGreaterThanOrEqual(4.5)
  expect(mark.panel).toBeGreaterThanOrEqual(4.5)
})

// The value a rule declares for `property`, as written.
function declared(css: string, selector: string, property: string) {
  const value = new RegExp(`(?:^|;)\\s*${property}:\\s*([^;]+);`).exec(declarations(css, selector))?.[1].trim()
  if (value === undefined) throw new Error(`${selector} declares no ${property}`)
  return value
}

test('[SP-GEVANNI-94] the form’s section headings, such as Parameters and Run, read at 13 to 14 px in the semibold weight and the body color, heavier than the field names, from the existing tokens', () => {
  const properties = rootProperties(tokens)
  const heading = '.editor-section > h3'
  const size = declared(playground, heading, 'font-size')
  expect(size).toMatch(/^var\(--text-(sm|base)\)$/)
  expect(parseFloat(resolve(size, properties))).toBeGreaterThanOrEqual(13)
  expect(parseFloat(resolve(size, properties))).toBeLessThanOrEqual(14)
  expect(declared(playground, heading, 'font-weight')).toBe('var(--weight-semibold)')
  expect(resolve('var(--weight-semibold)', properties)).toBe('600')
  expect(declared(playground, heading, 'color')).toBe('var(--text)')
  const weight = (css: string, selector: string) => Number(resolve(declared(css, selector, 'font-weight'), properties))
  expect(weight(playground, heading)).toBeGreaterThan(weight(ui, '.ui-label'))
})

test('[SP-GEVANNI-94] the Additional Settings heading is set in the semibold weight of the form’s section headings, and its field count stays in the normal weight', () => {
  expect(declared(playground, '.schema-more-trigger', 'font-weight')).toBe('var(--weight-semibold)')
  expect(declared(playground, '.schema-more-count', 'font-weight')).toBe('var(--weight-normal)')
})

test('[SP-GEVANNI-94] the text around the results stays small and muted: the breadcrumb, a job’s date and model line, a task’s caption and the form’s provider line', () => {
  const properties = rootProperties(tokens)
  const muted = resolve('var(--text-muted)', properties)
  for (const selector of ['.crumbs ol', '.trial-date', '.trial-meta', '.task-caption', '.editor-provider']) {
    expect(parseFloat(resolve(declared(playground, selector, 'font-size'), properties)), selector).toBeLessThanOrEqual(13)
    expect(resolve(declared(playground, selector, 'color'), properties), selector).toBe(muted)
  }
})

test('[SP-GEVANNI-94] a field’s name and the value chosen in it are drawn in the body color, and a select marked unset draws its value in an empty field’s placeholder color, at 4.5:1 or more on the Stage and the Panel', () => {
  const properties = rootProperties(tokens)
  const body = resolve('var(--text)', properties)
  expect(resolve(declared(ui, '.ui-label', 'color'), properties)).toBe(body)
  expect(resolve(declared(ui, '.ui-input, .ui-select', 'color'), properties)).toBe(body)
  const placeholder = resolve(declared(ui, 'input::placeholder, textarea::placeholder', 'color'), properties)
  expect(placeholder).not.toBe(body)
  expect(resolve(declared(ui, '.ui-select[data-unset]', 'color'), properties)).toBe(placeholder)
  const unset = textColor(ui, '.ui-select[data-unset]')
  expect(unset.tokens.filter(name => BORDER_TOKENS.includes(name))).toEqual([])
  expect(unset.stage).toBeGreaterThanOrEqual(4.5)
  expect(unset.panel).toBeGreaterThanOrEqual(4.5)
})

test('[SP-GEVANNI-128] a job’s slate draws its heading, the prompt, larger than the small line that names the model', () => {
  const properties = rootProperties(tokens)
  const size = (selector: string) => parseFloat(resolve(/(?:^|;)\s*font-size:\s*([^;]+);/.exec(declarations(playground, selector))![1].trim(), properties))
  expect(size('.trial-title')).toBeGreaterThan(size('.trial-meta'))
  expect(size('.trial-meta')).toBeLessThanOrEqual(parseFloat(properties.get('--text-xs')!))
})
