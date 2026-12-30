export type TaskStatus =
  | 'queued'
  | 'running'
  | 'waiting_approval'
  | 'succeeded'
  | 'partial'
  | 'failed'
  | 'cancelled'

export type Theme = 'system' | 'light' | 'dark'

export interface Preferences {
  theme: Theme
  default_agent: string
}

export interface User {
  id: number
  name: string
  email: string
  role: 'admin' | 'user'
  is_active: boolean
  preferences: Preferences
}

export interface Agent {
  slug: string
  name: string
  description: string
  specialty: string
  capabilities: string[]
  tools: { name: string; description: string; sensitive: boolean }[]
  permissions: string[]
  enabled: boolean
  model: string | null
  effective_model: string | null
  executions: number
  running: number
}

export interface ToolRecord {
  tool: string
  ok: boolean
  approved: boolean | null
  output: string
}

export interface Execution {
  id: string
  parent_id: string | null
  agent_slug: string
  model: string
  instruction: string
  status: TaskStatus
  output: string
  tools: ToolRecord[]
  warnings: string[]
  error_message: string | null
  started_at: string
  finished_at: string | null
}

export interface Approval {
  id: string
  task_id: string
  execution_id: string
  tool: string
  summary: string
  detail: string
  status: 'pending' | 'approved' | 'rejected' | 'expired'
  created_at: string
  decided_at: string | null
}

export interface TaskSummary {
  id: string
  conversation_id: string | null
  agent_slug: string
  model: string | null
  instruction: string
  status: TaskStatus
  output: string
  warnings: string[]
  error_code: string | null
  error_message: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface Task extends TaskSummary {
  executions: Execution[]
  approvals: Approval[]
  live: { execution_id: string; text: string } | null
}

export interface TaskLog {
  id: number
  execution_id: string
  kind: string
  message: string
  data: Record<string, unknown>
  created_at: string
}

export interface Conversation {
  id: string
  title: string
  updated_at: string
}

export interface Message {
  id: number
  task_id: string | null
  role: 'user' | 'assistant'
  agent_slug: string | null
  content: string
  created_at: string
}

export interface ConversationDetail extends Conversation {
  messages: Message[]
  tasks: Task[]
}

export interface OllamaStatus {
  base_url: string
  installed: boolean | null
  reachable: boolean
  version: string | null
  models: { name: string; size_bytes: number; parameters: string | null; quantization: string | null }[]
  error: string | null
}

export interface AppSettings {
  ollama_base_url: string
  default_model: string | null
  num_ctx: number
}

export interface DatabaseInfo {
  connected: boolean
  host: string
  port: number
  database: string
  user: string
  server_version: string | null
  migration: string | null
  size_bytes: number | null
}

export interface Dashboard {
  agents_total: number
  agents_enabled: number
  tasks_active: number
  tasks_total: number
  tasks_failed: number
  pending_approvals: number
  recent: TaskSummary[]
  ollama: OllamaStatus
  default_model: string | null
}

export interface WorkspaceFiles {
  folder: string
  files: { path: string; size_bytes: number }[]
  truncated: boolean
}
