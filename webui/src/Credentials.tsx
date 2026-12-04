import { useTranslation } from 'react-i18next'
import { StatusBadge } from './ui/Display'

// Marks a model or provider whose provider the REST API reported without credentials on the service (SP-GEVANNI-138),
// in filmstrip's straw color for states that need a decision.
export function CredentialsBadge({ provider }: { provider: string }) {
  const { t } = useTranslation('playground')
  return <span className="credentials-badge" title={t('credentials.missingFor', { provider })}><StatusBadge tone="expired">{t('credentials.missing')}</StatusBadge></span>
}
