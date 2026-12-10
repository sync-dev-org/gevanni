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
