import './styles/index.css'

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import { applySavedTheme } from './hooks/useTheme'
import { ApiError } from './services/api'

applySavedTheme()

// Sessão expirada em qualquer chamada leva de volta à tela de entrada.
function onError(error: Error) {
  if (error instanceof ApiError && error.code === 'not_authenticated') client.setQueryData(['me'], null)
}

const client: QueryClient = new QueryClient({
  queryCache: new QueryCache({ onError }),
  mutationCache: new MutationCache({ onError }),
  defaultOptions: {
    queries: { retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2 },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
)
