import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { App } from './App'
import { Markdown } from './components/Markdown'
import { agentColor, formatBytes, formatDuration } from './services/format'
import type { Agent, Task } from './types/api'

type Handler = (body: unknown) => unknown
const now = '2026-03-15T12:00:00Z'

const agent = (slug: string, name: string): Agent => ({
  slug, name, description: `${name} faz coisas.`, specialty: 'algo', capabilities: ['Uma'], tools: [],
  permissions: [], enabled: true, model: null, effective_model: 'fake:1b', executions: 0, running: 0,
})

const task = (extra: Partial<Task>): Task => ({
  id: 't1', conversation_id: 'c1', agent_slug: 'orchestrator', model: null, instruction: 'crie a.txt',
  status: 'succeeded', output: '', warnings: [], error_code: null, error_message: null, created_at: now,
  started_at: now, finished_at: null, executions: [], approvals: [], live: null, ...extra,
})

const user = {
  id: 1, name: 'Ana', email: 'ana@example.com', role: 'admin', is_active: true,
  preferences: { theme: 'light', default_agent: 'orchestrator' },
}
const ollama = { base_url: 'x', installed: true, reachable: true, version: '1', models: [], error: null }

let routes: Record<string, Handler>
let calls: { key: string; body: unknown }[]

beforeEach(() => {
  calls = []
  routes = {
    'GET /me': () => user,
    'GET /agents': () => [agent('orchestrator', 'Orquestrador'), agent('finance', 'Financeiro')],
    'GET /ollama/status': () => ollama,
    'GET /settings': () => ({ ollama_base_url: 'http://localhost:11434', default_model: 'fake:1b', num_ctx: 8192 }),
    'GET /approvals': () => [],
    'GET /conversations': () => [],
  }
  vi.stubGlobal('fetch', (url: string, init: RequestInit = {}) => {
    const key = `${init.method} ${url.replace('/api', '').split('?')[0]}`
    const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    calls.push({ key, body })
    const handler = routes[key]
    if (!handler) return Promise.resolve(new Response('{"error":{"code":"x","message":"sem rota"}}', { status: 404 }))
    const result = handler(body)
    if (result instanceof Response) return Promise.resolve(result)
    return Promise.resolve(new Response(result === undefined ? null : JSON.stringify(result), { status: result === undefined ? 204 : 200 }))
  })
})
afterEach(cleanup)

function open(path: string) {
  history.pushState(null, '', path)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><App /></QueryClientProvider>)
}

test('primeira visita pede a criação do administrador', async () => {
  let logged = false
  routes['GET /me'] = () =>
    logged ? user : new Response('{"error":{"code":"not_authenticated","message":"Entre"}}', { status: 401 })
  routes['GET /auth/status'] = () => ({ setup_required: true })
  routes['POST /auth/setup'] = () => ((logged = true), user)
  open('/agentes')
  await userEvent.type(await screen.findByLabelText('Nome'), 'Ana')
  await userEvent.type(screen.getByLabelText('E-mail'), 'ana@example.com')
  await userEvent.type(screen.getByLabelText(/Senha/), 'senha-de-teste')
  await userEvent.click(screen.getByRole('button', { name: 'Criar conta' }))
  expect(await screen.findByRole('heading', { name: 'Central de agentes' })).toBeVisible()
})

test('o painel explica o que falta quando o Ollama não está instalado', async () => {
  const offline = { ...ollama, installed: false, reachable: false, error: 'fora' }
  routes['GET /dashboard'] = () => ({
    agents_total: 6, agents_enabled: 5, tasks_active: 0, tasks_total: 0, tasks_failed: 0,
    pending_approvals: 0, recent: [], ollama: offline, default_model: null,
  })
  open('/')
  expect(await screen.findByText(/O Ollama não está instalado/)).toBeVisible()
  expect(screen.getByText('5 de 6')).toBeVisible()
})

test('desativar um agente envia a mudança; o orquestrador fica travado', async () => {
  routes['PATCH /agents/finance'] = () => agent('finance', 'Financeiro')
  open('/agentes')
  await userEvent.click(await screen.findByRole('switch', { name: 'Desativar Financeiro' }))
  expect(calls).toContainEqual({ key: 'PATCH /agents/finance', body: { enabled: false } })
  expect(screen.getByRole('switch', { name: 'Desativar Orquestrador' })).toBeDisabled()
})

test('enviar com Enter cria a tarefa e mostra o pedido de aprovação com a diferença', async () => {
  const waiting = task({
    status: 'waiting_approval',
    executions: [{
      id: 'e1', parent_id: null, agent_slug: 'finance', model: 'm', instruction: 'x', status: 'running', output: '',
      tools: [], warnings: [], error_message: null, started_at: now, finished_at: null,
    }],
    approvals: [{
      id: 'a1', task_id: 't1', execution_id: 'e1', tool: 'write_file', summary: 'Criar o arquivo a.txt',
      detail: '+novo', status: 'pending', created_at: now, decided_at: null,
    }],
  })
  routes['POST /chat'] = () => ({ conversation_id: 'c1', task_id: 't1' })
  routes['GET /conversations/c1'] = () => ({
    id: 'c1', title: 'crie a.txt', updated_at: now, tasks: [waiting],
    messages: [{ id: 1, task_id: 't1', role: 'user', agent_slug: null, content: 'crie a.txt', created_at: now }],
  })
  routes['GET /tasks/t1'] = () => waiting
  routes['POST /approvals/a1'] = () => undefined
  open('/chat')
  await userEvent.type(await screen.findByLabelText('Mensagem'), 'crie a.txt{Enter}')
  expect(calls).toContainEqual({ key: 'POST /chat', body: { message: 'crie a.txt', agent: 'orchestrator' } })

  const card = await screen.findByRole('region', { name: 'Pedido de aprovação' })
  expect(within(card).getByText('+novo')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Enviar' })).toBeDisabled()
  await userEvent.click(within(card).getByRole('button', { name: 'Recusar' }))
  await waitFor(() => expect(calls).toContainEqual({ key: 'POST /approvals/a1', body: { approve: false } }))
})

test('a falha de uma tarefa aparece na conversa', async () => {
  routes['GET /conversations/c1'] = () => ({
    id: 'c1', title: 'oi', updated_at: now,
    tasks: [task({ status: 'failed', error_message: 'Não foi possível conectar ao Ollama.' })],
    messages: [{ id: 1, task_id: 't1', role: 'user', agent_slug: null, content: 'oi', created_at: now }],
  })
  open('/chat/c1')
  expect(await screen.findByRole('alert')).toHaveTextContent('Não foi possível conectar ao Ollama.')
})

test('a resposta do modelo não injeta HTML, script nem imagem externa', () => {
  const { container } = render(
    <Markdown>{'<script>x</script>\n\n![a](https://fora.example/?d=1) [l](javascript:alert(1)) **ok**'}</Markdown>,
  )
  expect(container.querySelector('script, img')).toBeNull()
  expect(container.querySelector('a')?.getAttribute('href') ?? '').not.toContain('javascript')
  expect(container.querySelector('strong')).toHaveTextContent('ok')
})

test('formatação', () => {
  expect(formatBytes(1_400_000_000)).toBe('1,4 GB')
  expect(formatDuration(now, '2026-03-15T12:01:05Z')).toBe('1 min 5 s')
  expect(formatDuration(now, null)).toBe('')
  expect(agentColor('agente_novo')).toMatch(/^var\(--line-[1-6]\)$/)
})
