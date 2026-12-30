import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'

import { Markdown } from '../components/Markdown'
import { TaskRoute } from '../components/TaskRoute'
import { ErrorNotice, Loading, Notice, PageTitle, StatusLabel } from '../components/ui'
import { useAgentName, useTask } from '../hooks/queries'
import { Page } from '../layouts/AppLayout'
import { api } from '../services/api'
import { formatDate, formatDuration } from '../services/format'

export function TaskPage() {
  const { id } = useParams()
  const nameOf = useAgentName()
  const { data: task, error, isPending } = useTask(id)
  const logs = useQuery({
    queryKey: ['task-logs', id, task?.status],
    queryFn: () => api.taskLogs(id!),
    enabled: task !== undefined,
  })
  return (
    <Page>
      <Link to="/historico" className="text-accent hover:underline">
        Voltar ao histórico
      </Link>
      <ErrorNotice error={error} />
      {isPending && <Loading />}
      {task && (
        <div className="mt-3 space-y-6">
          <PageTitle title="Tarefa">
            <StatusLabel status={task.status} />
          </PageTitle>
          <p className="max-w-[70ch] font-medium whitespace-pre-wrap">{task.instruction}</p>
          <dl className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
            {[
              ['Agente', nameOf(task.agent_slug)],
              ['Data', formatDate(task.created_at)],
              ['Duração', formatDuration(task.started_at, task.finished_at) || 'em andamento'],
              ['Modelo', [...new Set(task.executions.map((execution) => execution.model))].join(', ') || '–'],
            ].map(([label, value]) => (
              <div key={label}>
                <dt className="text-soft">{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {task.error_message && <Notice tone={task.status === 'failed' ? 'bad' : 'info'}>{task.error_message}</Notice>}
          <section className="panel p-5">
            <h2 className="mb-3 text-lg font-semibold">Percurso</h2>
            <TaskRoute task={task} showOutput />
          </section>
          {task.output && (
            <section className="panel p-5">
              <h2 className="mb-3 text-lg font-semibold">Resultado</h2>
              <Markdown>{task.output}</Markdown>
              {task.warnings.map((warning) => (
                <p key={warning} className="mt-3 text-sm text-warn">
                  {warning}
                </p>
              ))}
            </section>
          )}
          {task.conversation_id && (
            <Link to={`/chat/${task.conversation_id}`} className="text-accent hover:underline">
              Abrir a conversa
            </Link>
          )}
          <details className="panel p-5">
            <summary className="font-semibold">Registro técnico</summary>
            <ErrorNotice error={logs.error} />
            <ol className="mt-3 space-y-2 text-sm">
              {logs.data?.map((log) => (
                <li key={log.id}>
                  <details>
                    <summary>
                      <time className="text-soft tabular-nums">
                        {new Date(log.created_at).toLocaleTimeString('pt-BR')}
                      </time>{' '}
                      {log.message}
                    </summary>
                    <pre className="mt-1 max-h-64 overflow-auto rounded-md bg-sunken p-3 font-mono text-xs whitespace-pre-wrap">
                      {JSON.stringify(log.data, null, 2)}
                    </pre>
                  </details>
                </li>
              ))}
            </ol>
          </details>
        </div>
      )}
    </Page>
  )
}
