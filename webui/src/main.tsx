import { createRoot } from 'react-dom/client'
import { I18nextProvider } from 'react-i18next'
import { App } from './App'
import i18n from './i18n'
import './ui/tokens.css'
import './ui/ui.css'
import './playground.css'

createRoot(document.getElementById('root')!).render(
  <I18nextProvider i18n={i18n}><App /></I18nextProvider>,
)
