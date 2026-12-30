import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Paperclip, Plus, SendHorizontal, Square, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'

import { Markdown } from '../components/Markdown'
import { TaskRoute } from '../components/TaskRoute'
import { Button, ErrorNotice, Loading, Notice, Station } from '../components/ui'
import { useAgentName, useAgents, useOllama, useSettings, useTask } from '../hooks/queries'
import { api } from '../services/api'
import { formatDate, isActive } from '../services/format'
import type { Message, Task, User } from '../types/api'

function ActiveTask({ initial }: { initial: Task }) {
  const client = useQueryClient()
  const { data: task = initial } = useTask(initial.id)
  const cancel = useMutation({
    mutationFn: () => api.cancelTask(task.id),
    onSettled: () => client.invalidateQueries({ queryKey: ['task', task.id] }),
  })
  const finished = !isActive(task.status)
  useEffect(() => {
    if (!finished) return
    for (const key of ['conversation', 'conversations', 'agents', 'dashboard'])
      void client.invalidateQueries({ queryKey: [key] })
  }, [finished, client])

  return (
    <div className="space-y-3">
      <p role="status" className="sr-only">
        {finished ? 'Resposta pronta' : 'Processando o pedido'}
      </p>
      {task.executions.length === 0 ? <p className="text-soft">Na fila…</p> : <TaskRoute task={task} />}
      {task.live?.text && (
        <div className="border-l-2 border-rule pl-4 opacity-80">
          <Markdown>{task.live.text}</Markdown>
        </div>
      )}
      {!finished && (
        <Button disabled={cancel.isPending} onClick={() => cancel.mutate()}>
          <Square aria-hidden className="size-4" /> Cancelar
        </Button>
      )}
      <ErrorNotice error={cancel.error} />
    </div>
  )
}

function FinishedTask({ task }: { task: Task }) {
  const steps = task.executions.length
  return (
    <div className="space-y-2">
      {task.error_message && <Notice tone={task.status === 'failed' ? 'bad' : 'info'}>{task.error_message}</Notice>}
      {task.warnings.map((warning) => (
        <p key={warning} className="text-sm text-warn">
          {warning}
        </p>
      ))}
      {steps > 0 && (
        <details className="text-sm">
          <summary className="text-soft hover:text-ink">
            Percurso ({steps} {steps === 1 ? 'etapa' : 'etapas'})
          </summary>
          <div className="mt-3">
            <TaskRoute task={task} showOutput />
          </div>
        </details>
      )}
    </div>
  )
}

function Thread({ messages, tasks }: { messages: Message[]; tasks: Task[] }) {
  const nameOf = useAgentName()
  const byId = new Map(tasks.map((task) => [task.id, task]))
  const answered = new Set(messages.filter((m) => m.role === 'assistant').map((m) => m.task_id))
  return (
    <ol className="space-y-6">
      {messages.map((message) => {
        const task = message.task_id ? byId.get(message.task_id) : undefined
        if (message.role === 'user')
          return (
            <li key={message.id} className="space-y-4">
              <p className="ml-auto w-fit max-w-[85%] rounded-lg bg-tint px-4 py-2.5 break-words whitespace-pre-wrap">
                {message.content}
              </p>
              {task && isActive(task.status) && <ActiveTask initial={task} />}
              {task && !isActive(task.status) && !answered.has(task.id) && <FinishedTask task={task} />}
            </li>
          )
        return (
          <li key={message.id} className="space-y-3">
            <p className="flex items-center gap-2 text-sm font-medium">
              <Station slug={message.agent_slug ?? 'orchestrator'} status="succeeded" />
              {nameOf(message.agent_slug ?? 'orchestrator')}
            </p>
            <Markdown>{message.content}</Markdown>
            {task && <FinishedTask task={task} />}
          </li>
        )
      })}
    </ol>
  )
}

function Composer({ conversationId, agent, onAgent, busy }: {
  conversationId: string | undefined
  agent: string
  onAgent: (slug: string) => void
  busy: boolean
}) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const agents = useAgents()
  const ollama = useOllama()
  const settings = useSettings()
  const [text, setText] = useState('')
  const [model, setModel] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  const picker = useRef<HTMLInputElement>(null)

  const send = useMutation({
    mutationFn: () =>
      api.sendMessage({
        message: text.trim(),
        agent,
        conversation_id: conversationId,
        model: model || undefined,
      }),
    onSuccess: async (created) => {
      setText('')
      await client.invalidateQueries({ queryKey: ['conversation', created.conversation_id] })
      void client.invalidateQueries({ queryKey: ['conversations'] })
      if (!conversationId) void navigate(`/chat/${created.conversation_id}`)
    },
  })
  const upload = useMutation({
    mutationFn: api.upload,
    onSuccess: (file) => {
      setText((current) => `${current}${current && !current.endsWith(' ') ? ' ' : ''}${file.path} `)
      input.current?.focus()
    },
  })

  const ready = text.trim() !== '' && !busy && !send.isPending
  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    if (ready) send.mutate()
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        if (ready) send.mutate()
      }}
      className="mx-auto w-full max-w-3xl space-y-2 px-4 pt-2 pb-4"
    >
      <ErrorNotice error={send.error ?? upload.error} />
      <div className="rounded-lg border border-field bg-panel focus-within:outline-2 focus-within:outline-accent">
        <textarea
          ref={input}
          aria-label="Mensagem"
          placeholder="Escreva o que você precisa"
          rows={3}
          maxLength={20_000}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          className="block w-full resize-none bg-transparent px-4 pt-3 placeholder:text-soft focus:outline-none"
        />
        <div className="flex flex-wrap items-center gap-2 p-2">
          <select
            aria-label="Agente"
            className="min-h-10 min-w-0 rounded-md border border-rule bg-panel px-2"
            value={agent}
            onChange={(event) => onAgent(event.target.value)}
          >
            {agents.data
              ?.filter((item) => item.enabled)
              .map((item) => (
                <option key={item.slug} value={item.slug}>
                  {item.slug === 'orchestrator' ? 'Orquestrador (escolhe por você)' : item.name}
                </option>
              ))}
          </select>
          <select
            aria-label="Modelo desta mensagem"
            className="min-h-10 max-w-44 min-w-0 rounded-md border border-rule bg-panel px-2"
            value={model}
            onChange={(event) => setModel(event.target.value)}
          >
            <option value="">{settings.data?.default_model ?? 'Modelo padrão'}</option>
            {ollama.data?.models
              .filter((item) => item.name !== settings.data?.default_model)
              .map((item) => <option key={item.name}>{item.name}</option>)}
          </select>
          <input
            ref={picker}
            type="file"
            hidden
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) upload.mutate(file)
              event.target.value = ''
            }}
          />
          <Button
            variant="quiet"
            className="ml-auto !px-3"
            aria-label="Enviar arquivo para a pasta de trabalho"
            title="Enviar arquivo"
            disabled={upload.isPending}
            onClick={() => picker.current?.click()}
          >
            <Paperclip aria-hidden className="size-5" />
          </Button>
          <Button type="submit" variant="primary" disabled={!ready}>
            <SendHorizontal aria-hidden className="size-4" /> Enviar
          </Button>
        </div>
      </div>
    </form>
  )
}

export function ChatPage({ user }: { user: User }) {
  const { id } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const agents = useAgents()
  const [chosen, setChosen] = useState(params.get('agente') ?? user.preferences.default_agent)
  // Um agente preferido pode ter sido desativado depois.
  const agent = agents.data?.some((a) => a.slug === chosen && a.enabled) === false ? 'orchestrator' : chosen

  const conversations = useQuery({ queryKey: ['conversations'], queryFn: api.conversations })
  const conversation = useQuery({
    queryKey: ['conversation', id],
    queryFn: () => api.conversation(id!),
    enabled: id !== undefined,
  })
  const remove = useMutation({
    mutationFn: api.deleteConversation,
    onSuccess: async (_, removed) => {
      if (removed === id) await navigate('/chat')
      await client.invalidateQueries({ queryKey: ['conversations'] })
    },
  })

  const busy = conversation.data?.tasks.some((task) => isActive(task.status)) ?? false
  const end = useRef<HTMLDivElement>(null)
  const count = conversation.data?.messages.length
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [id, count])

  return (
    <div className="flex h-full flex-col md:flex-row">
      <aside className="flex shrink-0 flex-col border-rule max-md:max-h-40 max-md:border-b md:w-64 md:border-r">
        <div className="p-3">
          <Link
            to="/chat"
            className="flex min-h-10 items-center justify-center gap-2 rounded-md border border-field bg-panel font-medium hover:bg-sunken"
          >
            <Plus aria-hidden className="size-4" /> Nova conversa
          </Link>
        </div>
        <ErrorNotice error={conversations.error ?? remove.error} />
        <nav aria-label="Conversas" className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
          <ul>
            {conversations.data?.map((item) => (
              <li key={item.id} className={`flex items-center rounded-md ${item.id === id ? 'bg-tint' : 'hover:bg-sunken'}`}>
                <Link
                  to={`/chat/${item.id}`}
                  aria-current={item.id === id ? 'page' : undefined}
                  className="min-w-0 flex-1 px-3 py-2"
                >
                  <span className="block truncate">{item.title}</span>
                  <time className="block text-xs text-soft tabular-nums">{formatDate(item.updated_at)}</time>
                </Link>
                <button
                  type="button"
                  aria-label={`Excluir a conversa ${item.title}`}
                  title="Excluir"
                  className="grid size-10 shrink-0 place-items-center text-soft hover:text-bad"
                  onClick={() => {
                    if (confirm('Excluir esta conversa e suas mensagens? Isso não pode ser desfeito.'))
                      remove.mutate(item.id)
                  }}
                >
                  <Trash2 className="size-4" />
                </button>
              </li>
            ))}
          </ul>
        </nav>
      </aside>
      <section aria-label="Conversa" className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl px-4 py-6">
            <h1 className="sr-only">{conversation.data?.title ?? 'Nova conversa'}</h1>
            <ErrorNotice error={conversation.error} />
            {id && conversation.isPending && <Loading />}
            {conversation.data && <Thread messages={conversation.data.messages} tasks={conversation.data.tasks} />}
            {!id && (
              <div className="pt-[10vh]">
                <p className="text-2xl font-semibold tracking-tight">O que vamos resolver?</p>
                <p className="mt-2 max-w-[55ch] text-soft">
                  O Orquestrador escolhe os especialistas e mostra cada etapa. Se preferir, fale direto com um agente.
                </p>
              </div>
            )}
            <div ref={end} />
          </div>
        </div>
        <Composer key={id ?? 'nova'} conversationId={id} agent={agent} onAgent={setChosen} busy={busy} />
      </section>
    </div>
  )
}
