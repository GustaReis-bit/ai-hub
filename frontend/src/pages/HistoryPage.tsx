import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'

import { TaskList } from '../components/TaskList'
import { Button, ErrorNotice, Loading, PageTitle } from '../components/ui'
import { useAgents } from '../hooks/queries'
import { Page } from '../layouts/AppLayout'
import { api } from '../services/api'
import { STATUS_LABEL } from '../services/format'

const SIZE = 20
const FILTERS = ['succeeded', 'partial', 'failed', 'cancelled'] as const

export function HistoryPage() {
  const [params, setParams] = useSearchParams()
  const agents = useAgents()
  const status = params.get('status') ?? ''
  const agent = params.get('agente') ?? ''
  const page = Math.max(0, Number(params.get('pagina')) || 0)
  const tasks = useQuery({
    queryKey: ['tasks', status, agent, page],
    queryFn: () => api.tasks({ status, agent, limit: SIZE, offset: page * SIZE }),
    placeholderData: keepPreviousData,
    refetchInterval: 5_000,
  })

  function filter(name: string, value: string) {
    const next = new URLSearchParams(params)
    next.delete('pagina')
    if (value) next.set(name, value)
    else next.delete(name)
    setParams(next, { replace: name !== 'pagina' })
  }

  const total = tasks.data?.total ?? 0
  return (
    <Page>
      <PageTitle title="Histórico">
        <div className="flex flex-wrap gap-3">
          <select
            aria-label="Filtrar por status"
            className="field w-auto"
            value={status}
            onChange={(event) => filter('status', event.target.value)}
          >
            <option value="">Todos os status</option>
            <option value="active">Em andamento</option>
            {FILTERS.map((value) => (
              <option key={value} value={value}>
                {STATUS_LABEL[value]}
              </option>
            ))}
          </select>
          <select
            aria-label="Filtrar por agente"
            className="field w-auto"
            value={agent}
            onChange={(event) => filter('agente', event.target.value)}
          >
            <option value="">Todos os agentes</option>
            {agents.data?.map((item) => (
              <option key={item.slug} value={item.slug}>
                {item.name}
              </option>
            ))}
          </select>
        </div>
      </PageTitle>
      <ErrorNotice error={tasks.error} />
      {tasks.isPending && <Loading />}
      {tasks.data && (
        <TaskList
          tasks={tasks.data.items}
          empty={status || agent ? 'Nenhuma tarefa com esses filtros.' : 'As tarefas executadas aparecem aqui.'}
        />
      )}
      {total > SIZE && (
        <div className="mt-4 flex items-center justify-between">
          <Button disabled={page === 0} onClick={() => filter('pagina', String(page - 1))}>
            Anterior
          </Button>
          <span className="text-soft tabular-nums">
            Página {page + 1} de {Math.ceil(total / SIZE)}
          </span>
          <Button disabled={(page + 1) * SIZE >= total} onClick={() => filter('pagina', String(page + 1))}>
            Próxima
          </Button>
        </div>
      )}
    </Page>
  )
}
