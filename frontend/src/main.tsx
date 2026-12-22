import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { installErrorCapture } from './lib/feedbackContext'
import './tailwind.css'
import './index.css'
import './theme.css'
import './styles/ui.css'
import './styles/review.css'
import './styles/exam.css'
import './styles/essay.css'
import './styles/dashboard.css'
import './styles/arena.css'
import './styles/studio.css'
import './styles/panel-list.css'
import './styles/grandec-tokens.css'
import './styles/stitch-ui-2.css'
import './styles/workspace.css'
import './styles/panel-shell.css'
import './styles/student-home.css'
import App from './App.tsx'
import { prefetchCurrentUser } from './lib/api'
import { LangProvider } from './i18n/LangProvider.tsx'

/**
 * React equivalent of legacy static/js/push-notifications.js PushManager.init().
 * Registers the service worker (/sw.js, shipped from frontend/public/ via
 * Vite into dist/) on app start. Registration only — subscribing still needs
 * a user gesture + VAPID key (see Push.subscribe in lib/api.ts), exactly like
 * the legacy manager. Prod-only so dev never serves stale cached bundles,
 * and fully non-blocking (push is best-effort).
 */
function initPushNotifications(): void {
  if (!('serviceWorker' in navigator)) return
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {
      /* PWA / push unavailable — app works without it */
    })
  })
}

initPushNotifications()

import { ThemeProvider } from './theme/ThemeContext.tsx'

installErrorCapture()

prefetchCurrentUser()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <LangProvider>
        <App />
      </LangProvider>
    </ThemeProvider>
  </StrictMode>,
)
