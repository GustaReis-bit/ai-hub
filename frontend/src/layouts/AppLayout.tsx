import { History, LayoutDashboard, LogOut, MessageSquare, Settings, Users } from 'lucide-react'
import { NavLink, Outlet } from 'react-router'

import { useApprovals, useLogout, useOllama, useSettings } from '../hooks/queries'
import type { User } from '../types/api'

const LINKS = [
  { to: '/', label: 'Painel', icon: LayoutDashboard },
  { to: '/chat', label: 'Chat', icon: MessageSquare },
  { to: '/agentes', label: 'Agentes', icon: Users },
  { to: '/historico', label: 'Histórico', icon: History },
  { to: '/configuracoes', label: 'Ajustes', icon: Settings },
]

function Navigation({ className, pending }: { className: string; pending: number }) {
  return (
    <nav aria-label="Principal" className={className}>
      {LINKS.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === '/'}
          className={({ isActive }) =>
            `relative flex min-h-11 items-center gap-3 rounded-md px-3 max-lg:flex-1 max-lg:flex-col max-lg:justify-center max-lg:gap-0.5 max-lg:px-1 max-lg:py-1.5 max-lg:text-xs ${isActive ? 'bg-tint font-semibold text-accent' : 'text-soft hover:bg-sunken hover:text-ink'}`
          }
        >
          <Icon aria-hidden className="size-5" />
          {label}
          {to === '/' && pending > 0 && (
            <span className="rounded-full bg-warn px-2 text-xs font-semibold text-panel max-lg:absolute max-lg:top-1 max-lg:right-2 lg:ml-auto">
              {pending}
              <span className="sr-only"> aprovações pendentes</span>
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  )
}

export function OllamaBadge() {
  const { data } = useOllama()
  const { data: settings } = useSettings()
  if (!data) return null
  return (
    <div className="text-sm">
      <p className="flex items-center gap-2">
        <span aria-hidden className={`size-2 shrink-0 rounded-full ${data.reachable ? 'bg-good' : 'bg-bad'}`} />
        {data.reachable ? 'Ollama conectado' : 'Ollama desconectado'}
      </p>
      <p className="truncate font-mono text-xs text-soft">{settings?.default_model ?? 'nenhum modelo'}</p>
    </div>
  )
}

export function AppLayout({ user }: { user: User }) {
  const { data: approvals } = useApprovals()
  const logout = useLogout()
  const pending = approvals?.length ?? 0
  return (
    <div className="flex h-full flex-col lg:flex-row">
      <a href="#conteudo" className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-panel focus:p-3">
        Ir para o conteúdo
      </a>
      <aside className="hidden w-60 shrink-0 flex-col border-r border-rule bg-panel p-4 lg:flex">
        <p className="mb-6 flex items-center gap-2 px-2 text-lg font-bold tracking-tight">
          <img src="/icon.svg" alt="" className="size-7" /> AI Hub
        </p>
        <Navigation className="flex flex-col gap-1" pending={pending} />
        <div className="mt-auto space-y-4 border-t border-rule px-2 pt-4">
          <OllamaBadge />
          <div className="flex items-center justify-between gap-2">
            <span className="truncate">{user.name}</span>
            <button
              type="button"
              aria-label="Sair"
              title="Sair"
              onClick={() => logout.mutate()}
              className="grid size-10 place-items-center rounded-md text-soft hover:bg-sunken hover:text-ink"
            >
              <LogOut className="size-5" />
            </button>
          </div>
        </div>
      </aside>
      <main id="conteudo" className="min-h-0 min-w-0 flex-1 overflow-y-auto">
        <Outlet />
      </main>
      <Navigation className="flex shrink-0 gap-1 border-t border-rule bg-panel p-1.5 lg:hidden" pending={pending} />
    </div>
  )
}

export function Page({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-5xl px-4 py-6 sm:px-8 sm:py-8">{children}</div>
}
