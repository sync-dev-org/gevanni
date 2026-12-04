import i18next from 'i18next'
import { act } from '@testing-library/react'
import { setDisplayLanguage } from './i18n'

// Every key a screen asked the dictionaries for and none of them had (SP-GEVANNI-132). testSetup.ts empties it before
// each test and fails the test when it is not empty afterwards.
export const missingKeys: string[] = []
i18next.options.saveMissing = true
i18next.options.missingKeyHandler = (_languages, namespace, key) => { missingKeys.push(`${namespace}:${key}`) }

type Catalog = { [key: string]: string | Catalog }
const english = import.meta.glob<Catalog>('./i18n/locales/en/*.json', { eager: true, import: 'default' })
export const catalogs = Object.fromEntries(Object.entries(english).map(([path, catalog]) => [path.match(/([^/]+)\.json$/)![1], catalog]))

function wrap(catalog: Catalog): Catalog {
  return Object.fromEntries(Object.entries(catalog).map(([key, value]) => [key, typeof value === 'string' ? `⟦${value}⟧` : wrap(value)]))
}

// A pseudo language whose every entry is the English one inside ⟦ ⟧, so text a component wrote itself stands out.
export const PSEUDO = 'en-XA'
export async function showPseudoLanguage() {
  for (const [namespace, catalog] of Object.entries(catalogs)) i18next.addResourceBundle(PSEUDO, namespace, wrap(catalog), true, true)
  await act(async () => { await setDisplayLanguage(PSEUDO) })
}

// Adds a dictionary for a language in one test; testSetup.ts removes it when the test ends.
export function addLanguage(language: string, resources: Record<string, Catalog>) {
  for (const [namespace, catalog] of Object.entries(resources)) i18next.addResourceBundle(language, namespace, catalog, true, true)
}

// Adds a dictionary for a language in a test and shows the screens in it.
export async function showLanguage(language: string, resources: Record<string, Catalog>) {
  addLanguage(language, resources)
  await act(async () => { await setDisplayLanguage(language) })
}

export function removeTestLanguages() {
  for (const language of Object.keys(i18next.store.data)) if (language !== 'en') {
    for (const namespace of Object.keys(i18next.store.data[language])) i18next.removeResourceBundle(language, namespace)
  }
}
