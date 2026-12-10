import { expect, test } from 'vitest'
import playground from './playground.css?raw'
import tokens from './ui/tokens.css?raw'
import ui from './ui/ui.css?raw'

// The declarations of the first rule whose selector list is exactly `selector`.
function declarations(css: string, selector: string) {
  const at = css.indexOf(`${selector} {`)
  if (at === -1) throw new Error(`No rule for ${selector}`)
  return css.slice(css.indexOf('{', at) + 1, css.indexOf('}', at))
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

test('[SP-GEVANNI-128] a job’s slate draws its heading, the prompt, larger than the small line that names the model', () => {
  const properties = rootProperties(tokens)
  const size = (selector: string) => parseFloat(resolve(/(?:^|;)\s*font-size:\s*([^;]+);/.exec(declarations(playground, selector))![1].trim(), properties))
  expect(size('.trial-title')).toBeGreaterThan(size('.trial-meta'))
  expect(size('.trial-meta')).toBeLessThanOrEqual(parseFloat(properties.get('--text-xs')!))
})
