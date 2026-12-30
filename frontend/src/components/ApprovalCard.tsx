import { useDecision } from '../hooks/queries'
import type { Approval } from '../types/api'
import { Button, ErrorNotice } from './ui'

const OUTCOME = { approved: 'Aprovado', rejected: 'Recusado', expired: 'Sem decisão a tempo' }

function lineTone(line: string): string {
  if (line.startsWith('+')) return 'text-good'
  if (line.startsWith('-')) return 'text-bad'
  return 'text-soft'
}

export function ApprovalCard({ approval }: { approval: Approval }) {
  const decision = useDecision(approval.task_id)
  if (approval.status !== 'pending') {
    return (
      <p className="text-sm text-soft">
        {OUTCOME[approval.status]}: {approval.summary}
      </p>
    )
  }
  const decide = (approve: boolean) => decision.mutate({ id: approval.id, approve })
  return (
    <section aria-label="Pedido de aprovação" className="rounded-lg border-2 border-warn bg-panel">
      <div className="px-4 pt-3 pb-2">
        <p className="text-sm text-warn">O agente precisa da sua aprovação</p>
        <h3 className="font-semibold break-words">{approval.summary}</h3>
      </div>
      <pre
        tabIndex={0}
        aria-label="Detalhes da ação"
        className="max-h-80 overflow-auto border-y border-rule bg-sunken px-4 py-3 font-mono text-sm"
      >
        {approval.detail.split('\n').map((line, index) => (
          <div key={index} className={lineTone(line)}>
            {line || ' '}
          </div>
        ))}
      </pre>
      <div className="flex flex-wrap gap-2 p-3">
        <Button variant="primary" disabled={decision.isPending} onClick={() => decide(true)}>
          Aprovar
        </Button>
        <Button disabled={decision.isPending} onClick={() => decide(false)}>
          Recusar
        </Button>
      </div>
      <ErrorNotice error={decision.error} />
    </section>
  )
}
