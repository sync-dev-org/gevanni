import { Fragment, useEffect, useId, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { errorMessage } from './api'
import { dictionaryLanguages, languageName } from './i18n'
import { Screen } from './Screen'
import { useSettings } from './settings'
import type { Settings } from './types'
import { Button } from './ui/Button'
import { Select, TextField } from './ui/Controls'
import { EmptyState } from './ui/Display'

type Store = Settings['store_dir']

// `/settings`: the display language and the store location the service keeps (SP-GEVANNI-140), laid out as filmstrip's
// account settings. The settings are read again each time the screen opens, so a restarted service shows its new store.
export function SettingsPage() {
  const { t } = useTranslation('playground')
  const { settings, error, reload } = useSettings()
  useEffect(() => { reload() }, [reload])
  return <Screen title={t('settingsScreen.title')} name={t('settingsScreen.title')}>
    <main className="history-panel settings-page" aria-labelledby="settings-heading">
      <div className="history-heading screen-heading"><h1 id="settings-heading">{t('settingsScreen.title')}</h1></div>
      {error
        ? <EmptyState icon="warning" title={t('settingsScreen.unavailable')} description={t('settingsScreen.unavailableDescription', { reason: error })} action={<Button onClick={reload}>{t('actions.retry')}</Button>} />
        : settings
          ? <div className="settings-sections"><LanguageSetting language={settings.language} /><StoreSetting store={settings.store_dir} /></div>
          : <p className="ui-description" role="status">{t('settingsScreen.loading')}</p>}
    </main>
  </Screen>
}

// Each language the WebUI has a dictionary for, named in its own language, after the choice of none. A saved language
// without a dictionary stays listed so that it shows as chosen while the screens fall back to English.
function LanguageSetting({ language }: { language: string | null }) {
  const { t } = useTranslation('playground')
  const { save } = useSettings()
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const id = useId()
  const languages = [...new Set([...dictionaryLanguages(), ...(language ? [language] : [])])]
    .map(code => ({ value: code, label: languageName(code), lang: code }))
    .sort((a, b) => a.label.localeCompare(b.label))
  async function choose(next: string | null) {
    setBusy(true)
    setFailure('')
    try { await save({ language: next }) } catch (cause) { setFailure(errorMessage(cause)) } finally { setBusy(false) }
  }
  return <section className="settings-section" aria-labelledby={`${id}-heading`}>
    <div className="settings-section-heading"><h2 id={`${id}-heading`}>{t('settingsScreen.language')}</h2></div>
    <Select label={t('settingsScreen.language')} hideLabel value={language} disabled={busy} invalid={Boolean(failure)} descriptionId={`${id}-description`}
      options={[{ value: null, label: t('settingsScreen.languageUnset') }, ...languages]} onValueChange={next => { void choose(next) }} />
    <p id={`${id}-description`} className="ui-description">{failure ? <span className="ui-error">{failure}</span> : t('settingsScreen.languageDescription')}</p>
    {busy && <p className="ui-description" role="status">{t('settingsScreen.saving')}</p>}
  </section>
}

// A path that may break only after a slash: each folder name with its slash is one piece that stays whole on its line,
// unless the piece alone is wider than the line. The text is the path, character for character.
function PathText({ path }: { path: string }) {
  return <code className="settings-path">{path.split(/(?<=\/)/).map((piece, index) => <Fragment key={index}>{index > 0 && <wbr />}<span className="path-piece">{piece}</span></Fragment>)}</code>
}

// What the next start of the service will change: nothing, the saved location, or the default when the saved one was
// cleared after the service started with it. An option given to `gev serve` overrides both.
function nextStart({ saved, active, source }: Store): 'saved' | 'default' | null {
  if (source === 'option') return null
  if (saved === null) return source === 'settings' ? 'default' : null
  return saved === active ? null : 'saved'
}

function StoreSetting({ store }: { store: Store }) {
  const { t } = useTranslation('playground')
  const { save } = useSettings()
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState('')
  const id = useId()
  const waiting = nextStart(store)

  async function send(location: string | null) {
    setBusy(true)
    setFailure('')
    try {
      await save({ store_dir: location })
      setDraft('')
    } catch (cause) { setFailure(errorMessage(cause)) } finally { setBusy(false) }
  }
  function submit(event: FormEvent) {
    event.preventDefault()
    if (draft.trim()) void send(draft.trim())
  }

  return <section className="settings-section" aria-labelledby={`${id}-heading`}>
    <div className="settings-section-heading"><h2 id={`${id}-heading`}>{t('settingsScreen.store')}</h2></div>
    <div className="settings-notes">
      <p className="ui-description">{t('settingsScreen.storeDescription')}</p>
      <p className="ui-description">{t('settingsScreen.storeCopy')}</p>
    </div>
    <dl className="settings-facts">
      <div><dt>{t('settingsScreen.inUse')}</dt><dd><PathText path={store.active} /></dd></div>
      <div><dt>{t('settingsScreen.chosenBy')}</dt><dd>{t(`settingsScreen.sources.${store.source}`)}</dd></div>
      <div><dt>{t('settingsScreen.saved')}</dt><dd>{store.saved === null ? <span className="settings-unset">{t('settingsScreen.notSaved')}</span> : <PathText path={store.saved} />}</dd></div>
    </dl>
    {store.source === 'option' && <p className="ui-message ui-warning">{t('settingsScreen.optionWins')}</p>}
    {waiting && <p className="ui-message ui-notice settings-waiting" role="status">{t(waiting === 'saved' ? 'settingsScreen.waitingSaved' : 'settingsScreen.waitingDefault')}</p>}
    <form className="settings-store-form" onSubmit={submit}>
      <TextField label={t('settingsScreen.newLocation')} value={draft} placeholder={t('settingsScreen.newLocationPlaceholder')} autoComplete="off" spellCheck={false}
        disabled={busy} error={failure} onValueChange={value => { setDraft(value); setFailure('') }} />
      <div className="settings-form-actions">
        <Button variant="ghost" disabled={busy || store.saved === null} onClick={() => { void send(null) }}>{t('settingsScreen.clear')}</Button>
        <Button type="submit" variant="primary" disabled={busy || !draft.trim()}>{busy ? t('settingsScreen.saving') : t('settingsScreen.save')}</Button>
      </div>
    </form>
  </section>
}
