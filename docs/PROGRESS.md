# Progresso

Última atualização: 13/12/2026.

## Fases

| Fase | Situação | Como foi verificada |
| --- | --- | --- |
| 1. Análise e planejamento | Concluída | |
| 2. Estrutura | Concluída | |
| 3. Infraestrutura | Concluída | Pilha com banco, API e interface construída e testada em Docker |
| 4. Sistema de agentes | Concluída | Testes com modelo roteirizado |
| 5. Ollama | Concluída | Ollama 0.40.22 com `qwen3:1.7b`, em CPU |
| 6. Backend | Concluída | Testes com PostgreSQL real |
| 7. Frontend | Concluída | Testes automatizados e uso no navegador |
| 8. Integração | Concluída | Fluxo com aprovação no navegador (servidor falso) e pedidos reais pela API |
| 9. Testes | Concluída | 167 testes no backend (93% de cobertura) e 7 na interface |
| 10. Documentação | Concluída | Exemplo de novo agente e scripts executados |

## Teste com modelo real

Pedidos isolados com `qwen3:1.7b` e contexto de 4096 levaram de 13 a 119 segundos em um computador sem GPU dedicada. Foi uma amostra pequena, não uma avaliação. Ela revelou problemas que o servidor falso escondia, corrigidos no código:

- pedido financeiro enviado ao agente Educacional;
- R$ 49,90 gravado como R$ 4.990,00 e um valor inventado;
- agentes afirmando ter lido ou criado arquivos sem usar ferramentas;
- contêiner da sandbox que sobrava quando o tempo acabava durante a criação.

Continua valendo: um modelo desse tamanho comete erros de conteúdo. Confira gabaritos, revisões e código.

## Ainda não verificado

- Modelos maiores que `qwen3:1.7b` e planos com várias etapas em um modelo real.
- Serviço `ollama` em Docker e o uso do Ollama do Ubuntu a partir dos contêineres.
- Execução de código Node na sandbox. Python foi testado, incluindo o isolamento.
- Leitor de tela e navegadores que não usam Chromium.

## Próximos passos possíveis

- Ajustar instruções e modelos depois dos primeiros usos reais.
- Tela para gerenciar usuários (hoje só pela API).
- Página com movimentações e metas do Financeiro (hoje pelo chat).
