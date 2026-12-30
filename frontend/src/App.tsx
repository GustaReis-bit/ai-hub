import { lazy, Suspense } from 'react'
import { BrowserRouter, Link, Route, Routes } from 'react-router'

import { ErrorNotice, Loading } from './components/ui'
import { useMe } from './hooks/queries'
import { useTheme } from './hooks/useTheme'
import { AppLayout, Page } from './layouts/AppLayout'
import { AgentsPage } from './pages/AgentsPage'
import { AuthPage } from './pages/AuthPage'
import { DashboardPage } from './pages/DashboardPage'
import { HistoryPage } from './pages/HistoryPage'
import { SettingsPage } from './pages/SettingsPage'

// As páginas com Markdown são as mais pesadas; carregam só quando abertas.
const ChatPage = lazy(() => import('./pages/ChatPage').then((m) => ({ default: m.ChatPage })))
const TaskPage = lazy(() => import('./pages/TaskPage').then((m) => ({ default: m.TaskPage })))

export function App() {
  const me = useMe()
  useTheme(me.data?.preferences.theme)
  if (me.isPending) return <div className="p-8"><Loading /></div>
  if (me.data === undefined) return <div className="p-8"><ErrorNotice error={me.error} /></div>
  if (me.data === null) return <AuthPage />
  const user = me.data
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout user={user} />}>
          <Route index element={<DashboardPage />} />
          <Route path="chat/:id?" element={<Suspense fallback={<Page><Loading /></Page>}><ChatPage user={user} /></Suspense>} />
          <Route path="agentes" element={<AgentsPage user={user} />} />
          <Route path="historico" element={<HistoryPage />} />
          <Route path="historico/:id" element={<Suspense fallback={<Page><Loading /></Page>}><TaskPage /></Suspense>} />
          <Route path="configuracoes" element={<SettingsPage user={user} />} />
          <Route
            path="*"
            element={
              <Page>
                <h1 className="text-2xl font-semibold">Página não encontrada</h1>
                <Link to="/" className="text-accent underline">
                  Ir para o painel
                </Link>
              </Page>
            }
          />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
