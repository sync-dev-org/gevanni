import { useTranslation } from 'react-i18next'
import { StatusBadge } from './ui/Display'
import { Icon } from './ui/Icon'

// Marks a model or provider whose provider the REST API reported without credentials on the service (SP-GEVANNI-138),
// in filmstrip's straw color for states that need a decision.
export function CredentialsBadge({ provider }: { provider: string }) {
  const { t } = useTranslation('playground')
  return <span className="credentials-badge" title={t('credentials.missingFor', { provider })}><StatusBadge tone="expired">{t('credentials.missing')}</StatusBadge></span>
}

// Marks one model of such a provider where the provider's group or the row's own facts already say so once: a small
// warning mark, whose words assistive technology reads, in place of a badge on every row (SP-GEVANNI-138).
export function CredentialsMark({ provider }: { provider: string }) {
  const { t } = useTranslation('playground')
  return <span className="credentials-mark" title={t('credentials.missingFor', { provider })}><Icon name="warning" /><span className="sr-only">{t('credentials.missing')}</span></span>
}
