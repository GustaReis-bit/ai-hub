import { useAgentName } from '../hooks/queries'
import { agentColor, formatDuration } from '../services/format'
import type { Execution, Task } from '../types/api'
import { ApprovalCard } from './ApprovalCard'
import { Station, StatusLabel } from './ui'

function Tools({ execution }: { execution: Execution }) {
  if (execution.tools.length === 0) return null
  return (
    <ul className="mt-1 space-y-1 text-sm">
      {execution.tools.map((record, index) => (
        <li key={index}>
          <details>
            <summary className="inline-flex min-h-6 items-center gap-2 text-soft hover:text-ink">
              <code className="font-mono">{record.tool}</code>
              <span className={record.ok ? 'text-good' : 'text-bad'}>{record.ok ? 'feito' : 'não concluído'}</span>
            </summary>
            <pre className="mt-1 max-h-48 overflow-auto rounded-md bg-sunken p-2 font-mono text-xs whitespace-pre-wrap">
              {record.output}
            </pre>
          </details>
        </li>
      ))}
    </ul>
  )
}

/** Percurso de uma tarefa: cada agente acionado é uma estação, na ordem real de execução. */
export function TaskRoute({ task, showOutput = false }: { task: Task; showOutput?: boolean }) {
  const nameOf = useAgentName()
  if (task.executions.length === 0) return null
  const delegated = task.executions.some((execution) => execution.parent_id !== null)
  return (
    <ol aria-label="Percurso da tarefa">
      {task.executions.map((execution, index) => {
        const last = index === task.executions.length - 1
        const approvals = task.approvals.filter((approval) => approval.execution_id === execution.id)
        const waiting = approvals.some((approval) => approval.status === 'pending')
        return (
          <li key={execution.id} className="relative flex gap-3 pb-4 last:pb-0">
            {!last && (
              <span
                aria-hidden
                className="absolute top-4 bottom-[-0.35rem] left-[5px] w-1"
                style={{ background: agentColor(task.executions[index + 1]!.agent_slug) }}
              />
            )}
            <span className="relative mt-1">
              <Station slug={execution.agent_slug} status={execution.status} />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-3">
                <span className="font-medium">{nameOf(execution.agent_slug)}</span>
                <StatusLabel status={waiting ? 'waiting_approval' : execution.status} />
                <span className="text-sm text-soft tabular-nums">
                  {formatDuration(execution.started_at, execution.finished_at)}
                </span>
              </div>
              {delegated && execution.parent_id && execution.instruction !== task.instruction && (
                <p className="line-clamp-2 text-sm text-soft">{execution.instruction.split('\n').at(-1)}</p>
              )}
              <Tools execution={execution} />
              {execution.error_message && <p className="text-sm text-bad">{execution.error_message}</p>}
              {showOutput && execution.parent_id && execution.output && (
                <details className="mt-1 text-sm">
                  <summary className="text-accent">Ver resultado desta etapa</summary>
                  <p className="mt-2 whitespace-pre-wrap">{execution.output}</p>
                </details>
              )}
              {approvals.length > 0 && (
                <div className="mt-2 space-y-2">
                  {approvals.map((approval) => (
                    <ApprovalCard key={approval.id} approval={approval} />
                  ))}
                </div>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
