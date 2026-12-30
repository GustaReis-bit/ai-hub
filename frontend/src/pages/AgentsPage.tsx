import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'

import { ErrorNotice, Loading, PageTitle, Switch } from '../components/ui'
import { useAgents, useOllama } from '../hooks/queries'
import { Page } from '../layouts/AppLayout'
import { api } from '../services/api'
import { agentColor } from '../services/format'
import type { Agent, User } from '../types/api'

function AgentCard({ agent, admin, models }: { agent: Agent; admin: boolean; models: string[] }) {
  const client = useQueryClient()
  const update = useMutation({
    mutationFn: (data: { enabled?: boolean; model?: string | null }) => api.updateAgent(agent.slug, data),
    onSuccess: () => client.invalidateQueries({ queryKey: ['agents'] }),
  })
  const options = agent.model && !models.includes(agent.model) ? [agent.model, ...models] : models
  return (
    <li className="panel flex flex-col p-5" style={{ borderTop: `4px solid ${agentColor(agent.slug)}` }}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg leading-snug font-semibold">{agent.name}</h2>
          <p className={`text-sm ${agent.enabled ? 'text-good' : 'text-soft'}`}>
            {!agent.enabled ? 'Desativado' : agent.running > 0 ? 'Trabalhando agora' : 'Disponível'}
          </p>
        </div>
        <Switch
          label={`${agent.enabled ? 'Desativar' : 'Ativar'} ${agent.name}`}
          checked={agent.enabled}
          disabled={!admin || agent.slug === 'orchestrator' || update.isPending}
          onChange={(enabled) => update.mutate({ enabled })}
        />
      </div>
      <p className="mt-2">{agent.description}</p>
      <p className="mt-2 text-sm text-soft">Especialidade: {agent.specialty}.</p>
      <details className="mt-3 text-sm">
        <summary className="text-accent">O que faz e o que pode usar</summary>
        <ul className="mt-2 list-disc pl-5">
          {agent.capabilities.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
        {agent.tools.length > 0 && (
          <ul className="mt-3 space-y-1">
            {agent.tools.map((tool) => (
              <li key={tool.name}>
                <code className="font-mono">{tool.name}</code>
                {tool.sensitive && <span className="text-warn"> (pede aprovação)</span>}
                <span className="block text-soft">{tool.description}</span>
              </li>
            ))}
          </ul>
        )}
      </details>
      <div className="mt-auto flex flex-wrap items-end justify-between gap-3 pt-4">
        <label className="min-w-0 flex-1 text-sm">
          <span className="mb-1 block text-soft">Modelo</span>
          <select
            className="field"
            disabled={!admin || update.isPending}
            value={agent.model ?? ''}
            onChange={(event) => update.mutate({ model: event.target.value || null })}
          >
            <option value="">Padrão{agent.model ? '' : ` (${agent.effective_model ?? 'não definido'})`}</option>
            {options.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        {agent.enabled && (
          <Link to={`/chat?agente=${agent.slug}`} className="py-2 font-medium text-accent hover:underline">
            Conversar
          </Link>
        )}
      </div>
      <ErrorNotice error={update.error} />
    </li>
  )
}

export function AgentsPage({ user }: { user: User }) {
  const agents = useAgents()
  const ollama = useOllama()
  const admin = user.role === 'admin'
  return (
    <Page>
      <PageTitle title="Central de agentes" />
      {!admin && <p className="mb-4 text-soft">Só administradores ativam agentes ou trocam modelos.</p>}
      <ErrorNotice error={agents.error} />
      {agents.isPending && <Loading />}
      <ul className="grid gap-4 md:grid-cols-2">
        {agents.data?.map((agent) => (
          <AgentCard
            key={agent.slug}
            agent={agent}
            admin={admin}
            models={ollama.data?.models.map((model) => model.name) ?? []}
          />
        ))}
      </ul>
    </Page>
  )
}
