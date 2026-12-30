import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent } from 'react'

import { Button, ErrorNotice, Field, Loading } from '../components/ui'
import { api } from '../services/api'

export function AuthPage() {
  const client = useQueryClient()
  const status = useQuery({ queryKey: ['auth-status'], queryFn: api.authStatus })
  const setup = status.data?.setup_required ?? false
  const enter = useMutation({
    mutationFn: (data: { name: string; email: string; password: string }) =>
      setup ? api.setup(data) : api.login({ email: data.email, password: data.password }),
    onSuccess: (user) => client.setQueryData(['me'], user),
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const read = (name: string) => (form.get(name) as string | null) ?? ''
    enter.mutate({ name: read('name'), email: read('email'), password: read('password') })
  }

  return (
    <main className="grid min-h-full place-items-center p-4">
      <div className="panel w-full max-w-md p-6 sm:p-8">
        <img src="/icon.svg" alt="" className="mb-4 size-11" />
        <h1 className="text-2xl font-semibold tracking-tight">{setup ? 'Configurar o AI Hub' : 'Entrar no AI Hub'}</h1>
        {setup && <p className="mt-1 text-soft">Crie a conta de administrador desta instalação.</p>}
        {status.isPending && <Loading />}
        <ErrorNotice error={status.error} />
        {status.data && (
          <form onSubmit={submit} className="mt-6 space-y-4">
            {setup && (
              <Field label="Nome">
                <input name="name" required maxLength={100} autoComplete="name" className="field" />
              </Field>
            )}
            <Field label="E-mail">
              <input name="email" type="email" required autoComplete="username" className="field" />
            </Field>
            <Field label="Senha" hint={setup ? 'Pelo menos 10 caracteres.' : undefined}>
              <input
                name="password"
                type="password"
                required
                minLength={setup ? 10 : 1}
                maxLength={128}
                autoComplete={setup ? 'new-password' : 'current-password'}
                className="field"
              />
            </Field>
            <ErrorNotice error={enter.error} />
            <Button type="submit" variant="primary" disabled={enter.isPending} className="w-full">
              {setup ? 'Criar conta' : 'Entrar'}
            </Button>
          </form>
        )}
      </div>
    </main>
  )
}
