import { useState } from 'react'
import { Drawer } from '@base-ui/react/drawer'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router'
import { SCREEN_ROUTES } from './routes'
import { BrandMark } from './ui/BrandMark'
import { IconButton } from './ui/Button'
import { Icon, type IconName } from './ui/Icon'

// The menu's items in their order (SP-GEVANNI-135). An item is marked while a path it holds is open.
type MenuItem = { to: string; label: 'menu.home' | 'menu.models' | 'menu.settings'; icon: IconName; holds: (path: string) => boolean }
const MENU_ITEMS: MenuItem[] = [
  { to: SCREEN_ROUTES.home, label: 'menu.home', icon: 'home', holds: path => path === SCREEN_ROUTES.home },
  // A model's page and a job's result page are a model's screens, so they sit under Models.
  { to: SCREEN_ROUTES.models, label: 'menu.models', icon: 'list', holds: path => path === SCREEN_ROUTES.models || path.startsWith('/models/') || path.startsWith('/jobs/') },
  { to: SCREEN_ROUTES.settings, label: 'menu.settings', icon: 'settings', holds: path => path === SCREEN_ROUTES.settings },
]

export function Brand({ className = '' }: { className?: string }) {
  const { t } = useTranslation('playground')
  return <Link className={`brand ${className}`} to="/" aria-label={t('app.home')}><BrandMark />gevanni{' '}<span className="brand-product">Playground</span></Link>
}

function MenuLinks({ onChoose }: { onChoose?: () => void }) {
  const { t } = useTranslation('playground')
  const { pathname } = useLocation()
  return <nav className="menu" aria-label={t('menu.label')}>
    {MENU_ITEMS.map(item => <Link key={item.to} to={item.to} className="nav-link" aria-current={item.holds(pathname) ? 'page' : undefined} onClick={onChoose}>
      <Icon name={item.icon} /><span>{t(item.label)}</span>
    </Link>)}
  </nav>
}

// filmstrip's sidebar: the brand and the menu at the left of every screen on wide screens.
export function Sidebar() {
  return <aside className="sidebar"><Brand className="sidebar-brand" /><MenuLinks /></aside>
}

// Below 700px the same menu slides in from the left, as filmstrip's navigation drawer, opened from the bar.
export function MenuDrawer() {
  const { t } = useTranslation('playground')
  const [open, setOpen] = useState(false)
  return <Drawer.Root open={open} onOpenChange={setOpen} swipeDirection="left">
    <Drawer.Trigger render={<IconButton label={t('menu.open')} variant="ghost" className="menu-trigger"><Icon name="menu" /></IconButton>} />
    <Drawer.Portal>
      <Drawer.Backdrop className="ui-backdrop" />
      <Drawer.Viewport className="ui-navigation-viewport">
        <Drawer.Popup render={<aside />} className="sidebar ui-navigation-drawer">
          <Drawer.Title className="sr-only">{t('menu.label')}</Drawer.Title>
          <Drawer.Close render={<IconButton label={t('menu.close')} variant="ghost" className="navigation-close"><Icon name="close" /></IconButton>} />
          <Drawer.Content className="ui-navigation-content"><Brand className="sidebar-brand" /><MenuLinks onChoose={() => setOpen(false)} /></Drawer.Content>
        </Drawer.Popup>
      </Drawer.Viewport>
    </Drawer.Portal>
  </Drawer.Root>
}
