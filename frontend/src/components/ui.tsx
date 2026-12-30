import type { ButtonHTMLAttributes, ReactNode } from 'react'

import { agentColor, isActive, STATUS_LABEL } from '../services/format'
import type { TaskStatus } from '../types/api'

const BUTTON = {
  primary: 'bg-accent text-on-accent hover:opacity-90',
  secondary: 'border border-field bg-panel text-ink hover:bg-sunken',
  danger: 'border border-bad bg-panel text-bad hover:bg-bad-tint',
  quiet: 'text-soft hover:bg-sunken hover:text-ink',
}

export function Button({
  variant = 'secondary',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof BUTTON }) {
  return (
    <button
      type="button"
      className={`inline-flex min-h-10 items-center justify-center gap-2 rounded-md px-4 py-2 font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-55 ${BUTTON[variant]} ${className}`}
      {...props}
    />
  )
}

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      {children}
    </header>
  )
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'warn' | 'bad'; children: ReactNode }) {
  const tones = { info: 'bg-tint', warn: 'bg-warn-tint text-warn', bad: 'bg-bad-tint text-bad' }
  return (
    <div role={tone === 'bad' ? 'alert' : 'status'} className={`rounded-md px-4 py-3 ${tones[tone]}`}>
      {children}
    </div>
  )
}

export function ErrorNotice({ error }: { error: Error | null }) {
  return error ? <Notice tone="bad">{error.message}</Notice> : null
}

export function Loading({ label = 'Carregando' }: { label?: string }) {
  return (
    <p role="status" className="py-8 text-soft">
      {label}…
    </p>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block font-medium">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-sm text-soft">{hint}</span>}
    </label>
  )
}

const STATUS_TONE: Record<TaskStatus, string> = {
  queued: 'text-soft',
  running: 'text-accent',
  waiting_approval: 'text-warn',
  succeeded: 'text-good',
  partial: 'text-warn',
  failed: 'text-bad',
  cancelled: 'text-soft',
}

export function StatusLabel({ status }: { status: TaskStatus }) {
  return (
    <span className={`inline-flex items-center gap-2 text-sm font-medium whitespace-nowrap ${STATUS_TONE[status]}`}>
      <span
        aria-hidden
        className={`size-2 rounded-full bg-current ${status === 'running' || status === 'waiting_approval' ? 'station-active' : ''}`}
      />
      {STATUS_LABEL[status]}
    </span>
  )
}

/** Estação: o marcador de um agente em toda a interface. Cheia quando terminou, vazada antes disso. */
export function Station({ slug, status }: { slug: string; status?: TaskStatus }) {
  const color = agentColor(slug)
  const running = status !== undefined && isActive(status)
  return (
    <span
      aria-hidden
      className={`inline-block size-3.5 shrink-0 rounded-full border-[3px] ${running ? 'station-active' : ''}`}
      style={{ color, borderColor: color, background: status === 'succeeded' ? color : 'var(--panel)' }}
    />
  )
}

export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean
  onChange: (value: boolean) => void
  label: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="relative h-11 w-12 shrink-0 disabled:cursor-not-allowed disabled:opacity-50"
    >
      <span
        className={`absolute inset-x-0 top-2.5 h-6 rounded-full border transition-colors ${checked ? 'border-accent bg-accent' : 'border-field bg-sunken'}`}
      />
      <span
        className={`absolute top-3.5 size-4 rounded-full transition-[left] ${checked ? 'left-7 bg-on-accent' : 'left-1 bg-field'}`}
      />
    </button>
  )
}
