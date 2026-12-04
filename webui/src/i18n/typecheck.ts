import i18next from 'i18next'
import { useTranslation } from 'react-i18next'

// SP-GEVANNI-132: checked by tsc during every build, as filmstrip's typecheck.ts; never executed.
export function checkTranslationTypes() {
  const t = i18next.getFixedT(null, 'playground')
  t('actions.generate')
  t('editor.accepted', { id: 'job' })
  // @ts-expect-error unknown keys must fail even with a default value
  t('unknown.key', { defaultValue: 'Fallback' })
  // @ts-expect-error a key of another namespace is not a key of this one
  t('actions.choose')
}
export function CheckHookTranslationTypes() {
  const { t } = useTranslation('schemaForm')
  t('rjsf.OptionPrefix')
  // @ts-expect-error hooks must reject unknown keys
  t('unknown.key')
  return null
}
