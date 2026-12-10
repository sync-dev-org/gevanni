import { useEffect, useLayoutEffect, useState, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigationType } from 'react-router'
import { MenuDrawer, Sidebar } from './Menu'
import type { ScreenState, ScreenView } from './routes'
import { isMobile, useMobile } from './ui/mobile'

export type Crumb = { label: ReactNode; to?: string }
type Switcher = { stage: ReactNode; inspector: ReactNode }
type Props = {
  title: string
  // Where a screen below the menu's screens sits: provider / model / job. A screen of one level (Home, Models,
  // Settings) has none, since its heading already names it.
  crumbs?: Crumb[]
  // The screen's name, which the bar of a narrow screen shows in place of the brand while the breadcrumb is hidden.
  name?: ReactNode
  view?: ScreenView
  switcher?: Switcher
  onView?: (view: ScreenView) => void
  children: ReactNode
}

// Every screen sits beside filmstrip's sidebar, which holds the brand and the menu (SP-GEVANNI-135), and shares
// filmstrip's asset-detail arrangement: results on the Stage at the left and an inspector on the Panel at the right.
// Below 700px the menu, with the brand, opens from the bar, which names the screen; the two halves share the screen
// while the switch in the bar chooses one.
export function Screen({ title, crumbs, name, view = 'inspector', switcher, onView, children }: Props) {
  const { t } = useTranslation('playground')
  const mobile = useMobile()
  useEffect(() => { document.title = t('app.documentTitle', { title }) }, [title, t])
  return <div className="app-shell">
    {!mobile && <Sidebar />}
    {/* A screen without the two halves has nothing to switch, so a narrow screen shows all of it. */}
    <div className="playground" data-view={switcher ? view : undefined} data-layout={switcher ? 'split' : 'single'}>
      <header className="app-bar">
        {mobile && <><MenuDrawer />{name && <span className="bar-name">{name}</span>}</>}
        {crumbs && crumbs.length > 0 && <nav className="crumbs" aria-label={t('screen.location')}><ol>
          {crumbs.map((crumb, index) => <li key={index}>{crumb.to ? <Link to={crumb.to}>{crumb.label}</Link> : <span aria-current={index === crumbs.length - 1 ? 'page' : undefined}>{crumb.label}</span>}</li>)}
        </ol></nav>}
        {switcher && onView && <nav className="view-switch" aria-label={t('screen.view')}>
          <button type="button" aria-pressed={view === 'stage'} onClick={() => onView('stage')}>{switcher.stage}</button>
          <button type="button" aria-pressed={view === 'inspector'} onClick={() => onView('inspector')}>{switcher.inspector}</button>
        </nav>}
      </header>
      {children}
    </div>
  </div>
}

// The half a narrow screen shows: the screen's own default, or the one the move that opened it asked for.
export function useScreenView(initial: ScreenView) {
  const { state } = useLocation()
  const [view, setView] = useState<ScreenView>(() => (state as ScreenState)?.view ?? initial)
  function show(next: ScreenView) {
    flushSync(() => setView(next))
    if (isMobile()) window.scrollTo({ top: 0 })
  }
  return [view, show] as const
}

// A new screen opens at its top; the browser's back and forward keep their own scroll position.
export function ScrollOnNavigate() {
  const { pathname } = useLocation()
  const type = useNavigationType()
  useLayoutEffect(() => { if (type !== 'POP') window.scrollTo({ top: 0 }) }, [pathname, type])
  return null
}
