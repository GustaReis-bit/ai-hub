import type { TaskStatus } from '../types/api'

export const STATUS_LABEL: Record<TaskStatus, string> = {
  queued: 'Na fila',
  running: 'Em execução',
  waiting_approval: 'Aguardando você',
  succeeded: 'Concluída',
  partial: 'Parcial',
  failed: 'Falhou',
  cancelled: 'Cancelada',
}

export const isActive = (status: TaskStatus) =>
  status === 'queued' || status === 'running' || status === 'waiting_approval'

const dateTime = new Intl.DateTimeFormat('pt-BR', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

export const formatDate = (iso: string) => dateTime.format(new Date(iso))

export function formatDuration(start: string | null, end: string | null): string {
  if (!start || !end) return ''
  const seconds = Math.max(0, Math.round((Date.parse(end) - Date.parse(start)) / 1000))
  if (seconds < 60) return `${seconds} s`
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`
}

export function formatBytes(bytes: number): string {
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = bytes
  let unit = 0
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000
    unit++
  }
  return `${value.toLocaleString('pt-BR', { maximumFractionDigits: value < 10 ? 1 : 0 })} ${units[unit]}`
}

const LINES: Record<string, string> = {
  orchestrator: 'var(--line-orchestrator)',
  developer: 'var(--line-1)',
  finance: 'var(--line-2)',
  educator: 'var(--line-3)',
  researcher: 'var(--line-4)',
  code_reviewer: 'var(--line-5)',
}

/** Cor da linha de cada agente. Agentes novos recebem uma cor estável pelo identificador. */
export function agentColor(slug: string): string {
  const known = LINES[slug]
  if (known) return known
  const sum = [...slug].reduce((total, char) => total + char.charCodeAt(0), 0)
  return `var(--line-${(sum % 6) + 1})`
}
