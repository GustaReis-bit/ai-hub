import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '../services/api'
import { isActive } from '../services/format'

export const useMe = () => useQuery({ queryKey: ['me'], queryFn: api.me, staleTime: 60_000 })
export const useAgents = () => useQuery({ queryKey: ['agents'], queryFn: api.agents, staleTime: 10_000 })
export const useOllama = () =>
  useQuery({ queryKey: ['ollama'], queryFn: api.ollama, refetchInterval: 20_000 })
export const useSettings = () => useQuery({ queryKey: ['settings'], queryFn: api.settings })
export const useApprovals = () =>
  useQuery({ queryKey: ['approvals'], queryFn: api.approvals, refetchInterval: 4_000 })

/** Acompanha uma tarefa enquanto ela está ativa. */
export const useTask = (id: string | undefined) =>
  useQuery({
    queryKey: ['task', id],
    queryFn: () => api.task(id!),
    enabled: id !== undefined,
    refetchInterval: ({ state }) => (state.data && !isActive(state.data.status) ? false : 1_000),
  })

/** Mapa de identificador para nome. Cai no identificador se o agente foi removido. */
export function useAgentName(): (slug: string) => string {
  const { data } = useAgents()
  return (slug) => data?.find((agent) => agent.slug === slug)?.name ?? slug
}

export function useDecision(taskId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, approve }: { id: string; approve: boolean }) => api.decide(id, approve),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ['task', taskId] }),
        client.invalidateQueries({ queryKey: ['approvals'] }),
      ]),
  })
}

export function useLogout() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: api.logout,
    // Apaga tudo o que ficou em memória antes de outra pessoa entrar.
    onSuccess: () => {
      client.clear()
      location.assign('/')
    },
  })
}
