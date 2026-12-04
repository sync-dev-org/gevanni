import { useTranslation } from 'react-i18next'
import { JobTiles } from './JobTiles'
import { RecentModels } from './RecentModels'
import { Screen, useScreenView } from './Screen'
import { useTrials } from './useTrials'
import { Button } from './ui/Button'
import { EmptyState } from './ui/Display'

// `/`: the history across every provider and model on the Stage, and model search and the recently used models in the
// inspector (SP-GEVANNI-128).
export function HomePage() {
  const { t } = useTranslation('playground')
  const history = useTrials('all')
  const [view, show] = useScreenView('inspector')
  const count = history.trials.length
  return <Screen title={t('home.title')} crumbs={[{ label: t('home.title') }]} view={view} onView={show} switcher={{ stage: <>{t('home.history')}{' '}<span className="view-count">{count}</span></>, inspector: t('home.models') }}>
    <main className="history-panel">
      <section aria-labelledby="history-heading">
        <div className="history-heading">
          <h1 id="history-heading">{t('home.history')}{' '}<span className="history-count">{count}</span></h1>
          <Button size="small" variant="ghost" disabled={history.loading} onClick={() => void history.reload()}>{t('actions.refresh')}</Button>
        </div>
        {history.error && <p className="ui-error ui-message history-error" role="alert">{history.error}</p>}
        {count
          ? <JobTiles trials={history.trials} />
          : <div className="trial-history" aria-busy={history.loading}><EmptyState title={history.loading ? t('home.loading') : t('home.empty')} description={t('home.emptyDescription')} /></div>}
      </section>
    </main>
    <RecentModels trials={history.trials} loading={history.loading} />
  </Screen>
}
