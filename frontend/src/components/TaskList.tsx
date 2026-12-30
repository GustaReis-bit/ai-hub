import { Link } from 'react-router'

import { useAgentName } from '../hooks/queries'
import { formatDate } from '../services/format'
import type { TaskSummary } from '../types/api'
import { Station, StatusLabel } from './ui'

export function TaskList({ tasks, empty }: { tasks: TaskSummary[]; empty: string }) {
  const nameOf = useAgentName()
  if (tasks.length === 0) return <p className="panel px-4 py-8 text-center text-soft">{empty}</p>
  return (
    <ul className="panel divide-y divide-rule">
      {tasks.map((task) => (
        <li key={task.id}>
          <Link
            to={`/historico/${task.id}`}
            className="grid gap-x-4 gap-y-1 px-4 py-3 hover:bg-sunken sm:grid-cols-[1fr_auto] sm:items-center"
          >
            <span className="min-w-0">
              <span className="block truncate font-medium">{task.instruction}</span>
              <span className="flex items-center gap-2 text-sm text-soft">
                <Station slug={task.agent_slug} status={task.status} />
                {nameOf(task.agent_slug)}
                <time dateTime={task.created_at} className="tabular-nums">
                  {formatDate(task.created_at)}
                </time>
              </span>
            </span>
            <StatusLabel status={task.status} />
          </Link>
        </li>
      ))}
    </ul>
  )
}
