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
  // Until the first list arrives there is no count to show, and an empty history is not yet known (SP-GEVANNI-128).
  const counted = count > 0 || !history.loading
  const shownCount = counted ? <>{' '}<span className="view-count">{count}</span></> : null
  return <Screen title={t('home.title')} crumbs={[{ label: t('home.title') }]} view={view} onView={show} switcher={{ stage: <>{t('home.history')}{shownCount}</>, inspector: t('home.models') }}>
    <main className="history-panel">
      <section aria-labelledby="history-heading">
        <div className="history-heading">
          <h1 id="history-heading">{t('home.history')}{counted && <>{' '}<span className="history-count">{count}</span></>}</h1>
          <Button size="small" variant="ghost" disabled={history.loading} onClick={() => void history.reload()}>{t('actions.refresh')}</Button>
        </div>
        {history.error && <p className="ui-error ui-message history-error" role="alert">{history.error}</p>}
        {count
          ? <JobTiles trials={history.trials} />
          : history.loading
            ? <p className="ui-description history-loading" role="status">{t('home.loading')}</p>
            : <div className="trial-history"><EmptyState title={t('home.empty')} description={t('home.emptyDescription')} /></div>}
      </section>
    </main>
    <RecentModels trials={history.trials} loading={history.loading} />
  </Screen>
}
