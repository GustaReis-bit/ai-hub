import type * as T from '../types/api'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message)
  }
}

async function request<R>(method: string, path: string, body?: unknown): Promise<R> {
  const isForm = body instanceof FormData
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined || isForm ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'offline', 'Não foi possível falar com o servidor do AI Hub.')
  }
  if (response.status === 204) return undefined as R
  const data: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const error = (data as { error?: { code: string; message: string } } | null)?.error
    throw new ApiError(
      response.status,
      error?.code ?? 'unavailable',
      error?.message ?? 'O servidor do AI Hub não respondeu como esperado. Ele está em execução?',
    )
  }
  return data as R
}

const get = <R>(path: string) => request<R>('GET', path)
const post = <R>(path: string, body?: unknown) => request<R>('POST', path, body)
const patch = <R>(path: string, body: unknown) => request<R>('PATCH', path, body)

export const api = {
  authStatus: () => get<{ setup_required: boolean }>('/auth/status'),
  me: () =>
    get<T.User>('/me').catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 401) return null
      throw error
    }),
  setup: (data: { name: string; email: string; password: string }) => post<T.User>('/auth/setup', data),
  login: (data: { email: string; password: string }) => post<T.User>('/auth/login', data),
  logout: () => post<void>('/auth/logout'),
  changePassword: (data: { current_password: string; new_password: string }) =>
    post<T.User>('/auth/password', data),
  updateMe: (data: { name?: string; preferences?: T.Preferences }) => patch<T.User>('/me', data),

  dashboard: () => get<T.Dashboard>('/dashboard'),
  agents: () => get<T.Agent[]>('/agents'),
  updateAgent: (slug: string, data: { enabled?: boolean; model?: string | null }) =>
    patch<T.Agent>(`/agents/${slug}`, data),

  sendMessage: (data: { message: string; agent: string; conversation_id?: string; model?: string }) =>
    post<{ conversation_id: string; task_id: string }>('/chat', data),
  conversations: () => get<T.Conversation[]>('/conversations'),
  conversation: (id: string) => get<T.ConversationDetail>(`/conversations/${id}`),
  deleteConversation: (id: string) => request<void>('DELETE', `/conversations/${id}`),

  tasks: (params: { status?: string; agent?: string; limit: number; offset: number }) => {
    const query = new URLSearchParams({ limit: String(params.limit), offset: String(params.offset) })
    if (params.status) query.set('status', params.status)
    if (params.agent) query.set('agent', params.agent)
    return get<{ items: T.TaskSummary[]; total: number }>(`/tasks?${query}`)
  },
  task: (id: string) => get<T.Task>(`/tasks/${id}`),
  taskLogs: (id: string) => get<T.TaskLog[]>(`/tasks/${id}/logs`),
  cancelTask: (id: string) => post<void>(`/tasks/${id}/cancel`),
  approvals: () => get<T.Approval[]>('/approvals'),
  decide: (id: string, approve: boolean) => post<void>(`/approvals/${id}`, { approve }),

  ollama: () => get<T.OllamaStatus>('/ollama/status'),
  settings: () => get<T.AppSettings>('/settings'),
  updateSettings: (data: Partial<T.AppSettings>) => patch<T.AppSettings>('/settings', data),
  database: () => get<T.DatabaseInfo>('/settings/database'),

  files: () => get<T.WorkspaceFiles>('/files'),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return post<{ path: string; size_bytes: number }>('/files', form)
  },
}
