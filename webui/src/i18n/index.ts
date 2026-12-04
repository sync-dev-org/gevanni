import i18next, { type Resource } from 'i18next'
import { initReactI18next } from 'react-i18next'

// As filmstrip's catalogs: small and bundled together, so switching languages needs no request. A namespace is the
// JSON filename and a language is its folder; a new language is a new folder of the same files (SP-GEVANNI-132).
const catalogs = import.meta.glob<Record<string, unknown>>('./locales/*/*.json', { eager: true, import: 'default' })
const resources: Resource = {}
for (const [path, catalog] of Object.entries(catalogs)) {
  const [, language, namespace] = path.match(/^\.\/locales\/([^/]+)\/([^/]+)\.json$/)!
  const languageResources = resources[language] ??= {}
  languageResources[namespace] = catalog
}

// The language the screens show while no display language has been chosen, and for any key another language lacks.
export const DEFAULT_LANGUAGE = 'en'

void i18next.use(initReactI18next).init({
  resources,
  lng: DEFAULT_LANGUAGE,
  fallbackLng: DEFAULT_LANGUAGE,
  defaultNS: 'ui',
  ns: Object.keys(resources[DEFAULT_LANGUAGE]),
  initAsync: false,
  interpolation: { escapeValue: false },
})

// The language of the text on screen: the chosen language when it has a dictionary, otherwise English. Dates and the
// page's `lang` follow it.
export const getDisplayLanguage = () => i18next.resolvedLanguage ?? DEFAULT_LANGUAGE
const syncDocumentLanguage = () => { document.documentElement.lang = getDisplayLanguage() }
i18next.on('languageChanged', syncDocumentLanguage)
syncDocumentLanguage()

/** The one place that changes the display language, for the settings screen to call with the saved choice or none. */
export const setDisplayLanguage = (language?: string | null) => i18next.changeLanguage(language || DEFAULT_LANGUAGE)

/** The languages the WebUI holds dictionaries for, which Settings offers as display languages (SP-GEVANNI-140). */
export const dictionaryLanguages = () => Object.entries(i18next.store.data).filter(([, namespaces]) => Object.keys(namespaces).length).map(([language]) => language)

/** A language's name in that language, as language choosers show it so that each reader finds their own. */
export function languageName(language: string) {
  try { return new Intl.DisplayNames([language], { type: 'language' }).of(language) ?? language } catch { return language }
}
export default i18next
