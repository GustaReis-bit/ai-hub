import { Link } from 'react-router'

import { agentColor } from '../services/format'
import type { Agent } from '../types/api'
import { Station } from './ui'

const ROW = 64
const WIDTH = 120

/** Mapa de linhas: o orquestrador é a estação central e cada agente é um ramal. */
export function AgentMap({ agents }: { agents: Agent[] }) {
  const hub = agents.find((agent) => agent.slug === 'orchestrator')
  const branches = agents.filter((agent) => agent.slug !== 'orchestrator')
  const height = branches.length * ROW
  const middle = height / 2
  return (
    <div className="flex items-center">
      {hub && (
        <Link
          to="/chat?agente=orchestrator"
          className="hidden w-36 shrink-0 rounded-md py-2 text-right hover:underline sm:block"
        >
          <span className="block font-semibold">{hub.name}</span>
          <span className="block text-sm text-soft">recebe e distribui</span>
        </Link>
      )}
      <svg aria-hidden width={WIDTH} height={height} className="ml-3 hidden shrink-0 sm:block">
        {branches.map((agent, index) => {
          const y = index * ROW + ROW / 2
          return (
            <path
              key={agent.slug}
              d={`M12 ${middle} H30 C70 ${middle} 50 ${y} 90 ${y} H${WIDTH}`}
              fill="none"
              stroke={agent.enabled ? agentColor(agent.slug) : 'var(--rule)'}
              strokeWidth={4}
              strokeDasharray={agent.enabled ? undefined : '2 7'}
              strokeLinecap="round"
            />
          )
        })}
        <circle cx={12} cy={middle} r={9} fill="var(--panel)" stroke="var(--line-orchestrator)" strokeWidth={5} />
      </svg>
      <ul className="min-w-0 flex-1">
        {branches.map((agent) => (
          <li key={agent.slug} style={{ height: ROW }} className="flex items-center gap-3">
            <Station slug={agent.slug} status={agent.running > 0 ? 'running' : undefined} />
            <div className="min-w-0 flex-1">
              {agent.enabled ? (
                <Link to={`/chat?agente=${agent.slug}`} className="font-medium hover:underline">
                  {agent.name}
                </Link>
              ) : (
                <span className="font-medium text-soft">{agent.name}</span>
              )}
              <p className="truncate text-sm text-soft">{agent.specialty}</p>
            </div>
            <span className="text-right text-sm text-soft tabular-nums">
              {!agent.enabled
                ? 'Desativado'
                : agent.running > 0
                  ? 'Trabalhando'
                  : `${agent.executions} ${agent.executions === 1 ? 'execução' : 'execuções'}`}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
