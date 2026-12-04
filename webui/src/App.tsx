import { BrowserRouter, Route, Routes } from 'react-router'
import { CatalogProvider } from './catalog'
import { HomePage } from './HomePage'
import { JobRoute } from './JobPage'
import { ModelRoute } from './ModelPage'
import { ModelsPage } from './ModelsPage'
import { NotFound } from './NotFound'
import { SCREEN_ROUTES } from './routes'
import { ScrollOnNavigate } from './Screen'
import { SettingsProvider } from './settings'
import { SettingsPage } from './SettingsPage'

// The Playground's screens, each opened by its URL (SP-GEVANNI-128), in the saved display language (SP-GEVANNI-140).
export function App() {
  return <BrowserRouter>
    <ScrollOnNavigate />
    <SettingsProvider>
      <CatalogProvider>
        <Routes>
          <Route path={SCREEN_ROUTES.home} element={<HomePage />} />
          <Route path={SCREEN_ROUTES.models} element={<ModelsPage />} />
          <Route path={SCREEN_ROUTES.settings} element={<SettingsPage />} />
          <Route path={SCREEN_ROUTES.model} element={<ModelRoute />} />
          <Route path={SCREEN_ROUTES.job} element={<JobRoute />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </CatalogProvider>
    </SettingsProvider>
  </BrowserRouter>
}
