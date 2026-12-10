import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { SCREEN_ROUTES } from './routes'
import { Screen } from './Screen'
import { Button } from './ui/Button'
import { EmptyState } from './ui/Display'

// A URL for a provider, model or job that does not exist, or for no screen at all (SP-GEVANNI-128).
// Without a message, the URL is for no screen at all. `models` is the Models screen to offer, such as one narrowed to the
// provider whose model is missing.
export function NotFound({ message, models = SCREEN_ROUTES.models }: { message?: string; models?: string }) {
  const { t } = useTranslation('playground')
  return <Screen title={t('notFound.title')} name={t('notFound.title')}>
    <main className="history-panel not-found">
      <EmptyState icon="warning" title={t('notFound.title')} description={message ?? t('notFound.page')} action={<div className="not-found-actions"><Button render={<Link to="/" />}>{t('notFound.home')}</Button><Button variant="ghost" render={<Link to={models} />}>{t('notFound.models')}</Button></div>} />
    </main>
  </Screen>
}
