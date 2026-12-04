import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { Screen } from './Screen'
import { Button } from './ui/Button'
import { EmptyState } from './ui/Display'

// A URL for a provider, model or job that does not exist, or for no screen at all (SP-GEVANNI-128).
// Without a message, the URL is for no screen at all.
export function NotFound({ message }: { message?: string }) {
  const { t } = useTranslation('playground')
  return <Screen title={t('notFound.title')}>
    <main className="history-panel not-found">
      <EmptyState icon="warning" title={t('notFound.title')} description={message ?? t('notFound.page')} action={<Button render={<Link to="/" />}>{t('notFound.home')}</Button>} />
    </main>
  </Screen>
}
