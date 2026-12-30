import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { AgentMap } from '../components/AgentMap'
import { ApprovalCard } from '../components/ApprovalCard'
import { TaskList } from '../components/TaskList'
import { ErrorNotice, Loading, Notice, PageTitle } from '../components/ui'
import { useAgents, useApprovals } from '../hooks/queries'
import { Page } from '../layouts/AppLayout'
import { api } from '../services/api'
import type { Dashboard } from '../types/api'

function SetupNotice({ board }: { board: Dashboard }) {
  const link = (
    <Link to="/configuracoes" className="font-medium underline">
      Abrir ajustes
    </Link>
  )
  if (!board.ollama.reachable)
    return (
      <Notice tone="warn">
        {board.ollama.installed === false
          ? 'O Ollama não está instalado. Os agentes precisam dele para responder.'
          : board.ollama.error}{' '}
        {link}
      </Notice>
    )
  if (board.ollama.models.length === 0)
    return <Notice tone="warn">O Ollama está conectado, mas não tem nenhum modelo instalado. {link}</Notice>
  if (!board.default_model) return <Notice tone="warn">Falta escolher o modelo que os agentes vão usar. {link}</Notice>
  return null
}

export function DashboardPage() {
  const board = useQuery({ queryKey: ['dashboard'], queryFn: api.dashboard, refetchInterval: 5_000 })
  const agents = useAgents()
  const approvals = useApprovals()

  return (
    <Page>
      <PageTitle title="Painel" />
      <div className="space-y-6">
        <ErrorNotice error={board.error ?? agents.error} />
        {board.isPending && <Loading />}
        {board.data && (
          <>
            <SetupNotice board={board.data} />
            {approvals.data?.map((approval) => (
              <ApprovalCard key={approval.id} approval={approval} />
            ))}
            <dl className="panel grid grid-cols-2 lg:grid-cols-4">
              {[
                ['Agentes disponíveis', `${board.data.agents_enabled} de ${board.data.agents_total}`],
                ['Tarefas em execução', board.data.tasks_active],
                ['Tarefas no histórico', board.data.tasks_total],
                ['Modelo selecionado', board.data.default_model ?? 'Nenhum'],
              ].map(([label, value]) => (
                <div key={label} className="min-w-0 p-4">
                  <dt className="text-sm text-soft">{label}</dt>
                  <dd className="truncate text-xl font-semibold tabular-nums" title={String(value)}>
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          </>
        )}
        {agents.data && (
          <section className="panel p-4 sm:p-6">
            <h2 className="mb-2 text-lg font-semibold">Linhas de atendimento</h2>
            <AgentMap agents={agents.data} />
          </section>
        )}
        {board.data && (
          <section>
            <div className="mb-2 flex items-baseline justify-between">
              <h2 className="text-lg font-semibold">Atividade recente</h2>
              <Link to="/historico" className="text-accent hover:underline">
                Ver histórico
              </Link>
            </div>
            <TaskList tasks={board.data.recent} empty="Nenhuma tarefa ainda. Comece uma conversa no Chat." />
          </section>
        )}
      </div>
    </Page>
  )
}
