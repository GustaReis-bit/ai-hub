import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'

import { Button, ErrorNotice, Field, Loading, Notice, PageTitle } from '../components/ui'
import { useAgents, useLogout, useOllama, useSettings } from '../hooks/queries'
import { Page } from '../layouts/AppLayout'
import { api } from '../services/api'
import { formatBytes } from '../services/format'
import type { AppSettings, Theme, User } from '../types/api'

const read = (form: HTMLFormElement, name: string) => new FormData(form).get(name) as string

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel p-5 sm:p-6">
      <h2 className="mb-4 text-lg font-semibold">{title}</h2>
      {children}
    </section>
  )
}

function Saved({ when }: { when: boolean }) {
  return (
    <span role="status" className="text-good">
      {when ? 'Salvo' : ''}
    </span>
  )
}

function OllamaSection({ settings, admin }: { settings: AppSettings; admin: boolean }) {
  const client = useQueryClient()
  const ollama = useOllama()
  const save = useMutation({
    mutationFn: api.updateSettings,
    onSuccess: async (saved) => {
      client.setQueryData(['settings'], saved)
      await Promise.all(['ollama', 'agents', 'dashboard'].map((key) => client.invalidateQueries({ queryKey: [key] })))
    },
  })
  const status = ollama.data
  const names = status?.models.map((model) => model.name) ?? []
  const missing = settings.default_model !== null && !names.includes(settings.default_model)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    save.mutate({
      ollama_base_url: read(form, 'url'),
      default_model: read(form, 'model') || null,
      num_ctx: Number(read(form, 'context')),
    })
  }

  return (
    <Section title="Ollama e modelo">
      <div className="mb-5 flex flex-wrap items-center gap-3">
        {status && (
          <p className={status.reachable ? 'text-good' : 'text-bad'}>
            {status.reachable ? `Conectado, versão ${status.version}` : status.error}
          </p>
        )}
        <Button disabled={ollama.isFetching} onClick={() => void ollama.refetch()}>
          Testar conexão
        </Button>
      </div>
      {status && !status.reachable && status.installed === false && (
        <div className="mb-5">
          <Notice tone="warn">
            O programa não foi encontrado neste computador. O passo a passo está em{' '}
            <code className="font-mono">docs/INSTALLATION.md</code>.
          </Notice>
        </div>
      )}
      {status?.reachable && names.length === 0 && (
        <div className="mb-5">
          <Notice tone="warn">
            Nenhum modelo instalado. No terminal, rode{' '}
            <code className="font-mono">bash scripts/pull-model.sh qwen3:1.7b</code>. O script mostra o espaço livre e
            pede confirmação.
          </Notice>
        </div>
      )}
      <form key={JSON.stringify(settings)} onSubmit={submit} className="space-y-4">
        <fieldset disabled={!admin || save.isPending} className="space-y-4">
          <Field label="Modelo padrão" hint={missing ? 'O modelo escolhido não está instalado.' : undefined}>
            <select name="model" defaultValue={settings.default_model ?? ''} className="field">
              <option value="">Nenhum</option>
              {missing && <option>{settings.default_model}</option>}
              {status?.models.map((model) => (
                <option key={model.name} value={model.name}>
                  {[model.name, model.parameters, formatBytes(model.size_bytes)].filter(Boolean).join(', ')}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Endereço do Ollama">
            <input name="url" type="url" required defaultValue={settings.ollama_base_url} className="field font-mono" />
          </Field>
          <Field
            label="Janela de contexto (tokens)"
            hint="Quanto da conversa e dos arquivos o modelo lê por vez. Valores maiores usam mais memória."
          >
            <select name="context" defaultValue={settings.num_ctx} className="field">
              {[...new Set([2048, 4096, 8192, 16384, 32768, settings.num_ctx])]
                .sort((a, b) => a - b)
                .map((size) => (
                  <option key={size} value={size}>
                    {size.toLocaleString('pt-BR')}
                  </option>
                ))}
            </select>
          </Field>
        </fieldset>
        <ErrorNotice error={save.error} />
        {admin ? (
          <div className="flex items-center gap-3">
            <Button type="submit" variant="primary" disabled={save.isPending}>
              Salvar
            </Button>
            <Saved when={save.isSuccess} />
          </div>
        ) : (
          <p className="text-soft">Só administradores alteram estas opções.</p>
        )}
      </form>
    </Section>
  )
}

function DatabaseSection() {
  const database = useQuery({ queryKey: ['database'], queryFn: api.database })
  const info = database.data
  return (
    <Section title="Banco de dados">
      {database.isPending && <Loading />}
      <ErrorNotice error={database.error} />
      {info && (
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {[
            ['Situação', `Conectado, PostgreSQL ${info.server_version ?? ''}`],
            ['Endereço', `${info.host}:${info.port}`],
            ['Banco e usuário', `${info.database}, ${info.user}`],
            ['Tamanho', formatBytes(info.size_bytes ?? 0)],
            ['Versão do esquema', info.migration ?? 'desconhecida'],
          ].map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm text-soft">{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <Button disabled={database.isFetching} onClick={() => void database.refetch()}>
          Testar conexão
        </Button>
        <p className="text-sm text-soft">
          Para trocar o banco, edite as variáveis <code className="font-mono">POSTGRES_*</code> no arquivo{' '}
          <code className="font-mono">.env</code> e reinicie.
        </p>
      </div>
    </Section>
  )
}

const THEMES: [Theme, string][] = [
  ['system', 'Igual ao sistema'],
  ['light', 'Claro'],
  ['dark', 'Escuro'],
]

function PreferencesSection({ user }: { user: User }) {
  const client = useQueryClient()
  const agents = useAgents()
  const save = useMutation({
    mutationFn: api.updateMe,
    onSuccess: (updated) => client.setQueryData(['me'], updated),
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    save.mutate({
      name: read(form, 'name'),
      preferences: { theme: read(form, 'theme') as Theme, default_agent: read(form, 'agent') },
    })
  }
  return (
    <Section title="Preferências">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Nome">
          <input name="name" required maxLength={100} defaultValue={user.name} className="field" />
        </Field>
        <Field label="Tema">
          <select name="theme" defaultValue={user.preferences.theme} className="field">
            {THEMES.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        {agents.data && (
          <Field label="Agente ao abrir o chat">
            <select name="agent" defaultValue={user.preferences.default_agent} className="field">
              {agents.data.map((agent) => (
                <option key={agent.slug} value={agent.slug}>
                  {agent.name}
                </option>
              ))}
            </select>
          </Field>
        )}
        <ErrorNotice error={save.error} />
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" disabled={save.isPending || !agents.data}>
            Salvar
          </Button>
          <Saved when={save.isSuccess} />
        </div>
      </form>
    </Section>
  )
}

function PasswordSection() {
  const save = useMutation({ mutationFn: api.changePassword })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    save.mutate(
      { current_password: read(form, 'current'), new_password: read(form, 'next') },
      { onSuccess: () => form.reset() },
    )
  }
  return (
    <Section title="Senha">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Senha atual">
          <input name="current" type="password" required autoComplete="current-password" className="field" />
        </Field>
        <Field label="Nova senha" hint="Pelo menos 10 caracteres. As outras sessões serão encerradas.">
          <input
            name="next"
            type="password"
            required
            minLength={10}
            maxLength={128}
            autoComplete="new-password"
            className="field"
          />
        </Field>
        <ErrorNotice error={save.error} />
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" disabled={save.isPending}>
            Trocar senha
          </Button>
          <Saved when={save.isSuccess} />
        </div>
      </form>
    </Section>
  )
}

function FilesSection() {
  const files = useQuery({ queryKey: ['files'], queryFn: api.files })
  return (
    <Section title="Pasta de trabalho">
      <p className="max-w-[65ch]">
        É a única pasta do computador que os agentes enxergam. Copie para ela os projetos e documentos que quiser
        analisar.
      </p>
      <ErrorNotice error={files.error} />
      {files.data && (
        <>
          <p className="mt-3 rounded-md bg-sunken px-3 py-2 font-mono text-sm break-all">{files.data.folder}</p>
          <p className="mt-2 text-sm text-soft">
            {files.data.truncated ? 'Mais de ' : ''}
            {files.data.files.length} {files.data.files.length === 1 ? 'arquivo' : 'arquivos'}
          </p>
        </>
      )}
    </Section>
  )
}

export function SettingsPage({ user }: { user: User }) {
  const settings = useSettings()
  const logout = useLogout()
  const admin = user.role === 'admin'
  return (
    <Page>
      <PageTitle title="Ajustes">
        <Button className="lg:hidden" disabled={logout.isPending} onClick={() => logout.mutate()}>
          Sair
        </Button>
      </PageTitle>
      <div className="max-w-3xl space-y-6">
        {settings.isPending && <Loading />}
        <ErrorNotice error={settings.error} />
        {settings.data && <OllamaSection settings={settings.data} admin={admin} />}
        {admin && <DatabaseSection />}
        <FilesSection />
        <PreferencesSection user={user} />
        <PasswordSection />
      </div>
    </Page>
  )
}
