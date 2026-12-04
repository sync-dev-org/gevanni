// The English dictionaries define the keys every screen may use; tsc rejects any other key (SP-GEVANNI-132).
// filmstrip generates the same declaration with i18next-cli; gevanni types the dictionaries directly.
import 'i18next'
import type playground from './locales/en/playground.json'
import type schemaForm from './locales/en/schemaForm.json'
import type ui from './locales/en/ui.json'

declare module 'i18next' {
  interface CustomTypeOptions {
    enableSelector: false
    defaultNS: 'ui'
    resources: { playground: typeof playground; schemaForm: typeof schemaForm; ui: typeof ui }
    strictKeyChecks: true
  }
}
