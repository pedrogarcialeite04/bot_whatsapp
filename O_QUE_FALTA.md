# O que falta — Assistente Financeiro WhatsApp

> Análise de maturidade (visão de programador sênior).  
> **Data:** maio/2026 · **Versão do app:** 2.0.0 (`app/main.py`)

Este arquivo é o seu **mapa de completude**: o que já está pronto, o que falta por prioridade e um plano de execução sugerido. Use como checklist até considerar o sistema “completo” para produção real.

---

## Resumo executivo

| Dimensão | Status | Nota |
|----------|--------|------|
| Arquitetura core | ✅ Forte | FastAPI + arq/Redis + PostgreSQL + Groq bem separados |
| Fluxo WhatsApp (MVP) | ✅ Funcional | Texto, áudio, botões, comandos, relatório avançado |
| Segurança básica | ✅ Boa | HMAC, idempotência, rate limit, locks |
| Spec `newadd.md` | ✅ Implementada | CTAs, `desfazer`, `corrigir`, relatório com insights |
| Produção “de verdade” | 🟡 Incompleta | Ops, testes de integração, LGPD, observabilidade |
| Produto avançado | 🔴 Não iniciado | Histórico, exportação, OCR, metas, multi-conta |

**Conclusão:** o núcleo do bot **já funciona como MVP robusto**. Para um sistema **completo e sustentável**, faltam sobretudo: qualidade de testes, operação em produção, conformidade legal e funcionalidades que usuários pedem depois do primeiro mês de uso.

---

## O que já está sólido (não refaça)

- [x] Webhook Meta com resposta rápida (200) e fila assíncrona
- [x] Worker com pipeline claro (`message_processor` + `message_router`)
- [x] Extração financeira via Groq (JSON) + Whisper para áudio
- [x] Persistência com idempotência (`wamid` único)
- [x] Comandos sem LLM: ajuda, relatório, desfazer, corrigir, limite mensal
- [x] Botões interativos WhatsApp (Desfazer / Corrigir / Relatório)
- [x] Relatório mensal com categorias, %, barras, insights e saldo receitas/despesas
- [x] Alertas de orçamento por categoria (lógica no código)
- [x] Docker Compose com health checks (app, worker, db, redis)
- [x] Migrações Alembic (`001`, `002`)
- [x] CI GitHub Actions rodando `pytest`
- [x] Documentação: `readme.md`, `DEPLOY.md`, `.env.example`

---

## Prioridade 1 — Bloqueadores para produção

Itens que, se ignorados, geram incidente, perda de dados ou rejeição em auditoria.

### 1.1 Repositório e secrets

| Item | Situação | Ação |
|------|----------|------|
| Git inicializado | ✅ [bot_whatsapp](https://github.com/pedrogarcialeite04/bot_whatsapp) | Manter `.env` fora do repo; não commitar secrets |
| Secrets no repositório | ⚠️ Risco | Garantir que `.env` nunca seja commitado; usar secrets do provedor (Railway, Fly, etc.) |
| Rotação de tokens | ❌ Não documentado | Procedimento para rotacionar `WHATSAPP_ACCESS_TOKEN` e `GROQ_API_KEY` |

### 1.2 HTTPS e Meta em produção

| Item | Ação |
|------|------|
| Domínio HTTPS público | Expor `POST /webhook` com certificado válido |
| `WEBHOOK_SIGNATURE_REQUIRED=true` | Obrigatório fora de dev |
| `WHATSAPP_APP_SECRET` preenchido | Sem isso, webhook retorna 500 em prod |
| Campo **messages** assinado no app Meta | Conforme `DEPLOY.md` |
| Teste manual dos 7 cenários | Tabela em `DEPLOY.md` — marcar todos ✅ |

### 1.3 Backup e recuperação

| Item | Situação | Ação |
|------|----------|------|
| Backup PostgreSQL | ❌ Não configurado | Snapshot diário (provedor ou `pg_dump` cron) |
| Backup Redis | 🟡 Opcional | Fila é transitória; documentar que jobs perdidos exigem reenvio Meta |
| Runbook de restore | ❌ | 1 página: como restaurar DB e subir stack |

### 1.4 LGPD / privacidade (Brasil)

| Item | Situação | Ação |
|------|----------|------|
| Política de privacidade | ❌ | Texto curto: quais dados guarda (telefone, transações, áudio transcrito) |
| Base legal / consentimento | ❌ | Mensagem de boas-vindas mencionando uso dos dados |
| Direito de exclusão | ❌ | Comando ou processo manual: apagar todos os dados de um `phone_number` |
| Retenção de dados | ❌ | Definir prazo (ex.: 24 meses) e job de limpeza |

### 1.5 Observabilidade mínima

| Item | Situação | Ação |
|------|----------|------|
| Sentry | 🟡 Opcional (`SENTRY_DSN`) | Configurar em produção |
| Alertas | ❌ | Alerta se `/health` = 503 ou worker parado |
| Logs centralizados | ❌ | Railway logs, Loki, ou CloudWatch — não depender só de `docker logs` |

---

## Prioridade 2 — Qualidade e confiabilidade (antes de escalar usuários)

### 2.1 Testes (lacuna principal)

Hoje os testes cobrem **unidades isoladas** (parser, formatação, HMAC, AI sanitize). **Não há** testes de:

- [ ] `get_monthly_report()` / `correct_last_transaction()` / `delete_last_transaction()` com DB real
- [ ] Pipeline completo do worker (mock Groq + DB em memória ou Testcontainers)
- [ ] Webhook `POST` enfileirando job (FastAPI TestClient + Redis fake)
- [ ] Fluxo `corrigir` com janela de 30 minutos (expirado vs válido)
- [ ] Idempotência: mesmo `wamid` duas vezes

**Ação sugerida:**

```text
tests/
  integration/
    test_database_report.py      # Postgres de teste ou sqlite+async (se adaptar)
    test_correction_window.py
    test_webhook_enqueue.py
```

Meta: **≥ 70% de cobertura** em `app/services/database.py` e `app/workers/message_processor.py`.

### 2.2 CI mais rigoroso

| Item | Situação | Ação |
|------|----------|------|
| `pytest` | ✅ | Manter |
| Linter (`ruff`) | ❌ | Adicionar step no `.github/workflows/ci.yml` |
| Type check (`mypy` ou `pyright`) | ❌ | Opcional, começar por `app/services/` |
| Cobertura (`pytest-cov`) | ❌ | Falhar CI se cobertura < threshold |

### 2.3 Bugs / inconsistências técnicas conhecidas

| Problema | Onde | Impacto | Correção sugerida |
|----------|------|---------|-------------------|
| Relatório usa `extract(month/year, created_at)` sem converter ao fuso do usuário | `database.py` → `get_monthly_report` | Gastos no dia 1º às 22h BRT podem cair no mês errado | Filtrar com range `[início_mês, fim_mês]` em `ZoneInfo(user.timezone)` |
| `category_budget_limits` existe no modelo mas **sem comando** para o usuário definir | `user.py`, `database.py` | Campo morto; alertas usam só limite mensal global | Comando `limite alimentacao 800` ou API admin |
| Fuso do usuário não é configurável | `user.timezone` | Sempre `DEFAULT_TIMEZONE` | Comando `fuso America/Sao_Paulo` |
| Exclusão física (`delete`) | `delete_last_transaction` | Sem auditoria / desfazer desfazer | `deleted_at` (soft delete) + migração Alembic `003` |
| `queue_error` / `queue_unavailable` | `webhook.py` | Meta pode reenviar; usuário não recebe resposta | Retry interno ou dead-letter + alerta |
| Fail-open em Redis (rate limit / lock) | `rate_limit.py`, `locks.py` | Sob carga ou Redis down, duplicatas ou spam possíveis | Modo configurável: `FAIL_CLOSED` em produção |

---

## Prioridade 3 — Funcionalidades de produto (pós-MVP)

Recursos que usuários reais pedem depois de 2–4 semanas de uso.

### 3.1 Gestão de lançamentos

| Feature | Situação | Esforço |
|---------|----------|---------|
| Listar últimos N lançamentos (`extrato 10`) | ❌ | Médio |
| Apagar/corrigir por ID ou posição (`apagar 3`) | ❌ | Médio |
| Registrar data retroativa (“gastei ontem 50”) | ❌ | Médio (campo `transaction_date` + prompt IA) |
| Despesas recorrentes / lembretes | ❌ | Alto |
| Metas de economia (“quero guardar 500/mês”) | ❌ | Alto |

### 3.2 Orçamento avançado

| Feature | Situação |
|---------|----------|
| Limite mensal global (`limite 5000`) | ✅ |
| Limite por categoria via JSON no DB | 🟡 Só via código/SQL manual |
| Comando `limite alimentacao 800` | ❌ |
| Relatório comparando mês anterior | ❌ |

### 3.3 Mídia e canais

| Feature | Situação |
|---------|----------|
| Texto | ✅ |
| Áudio | ✅ |
| Imagem (OCR de nota fiscal) | ❌ |
| PDF / documento | ❌ |
| WhatsApp Template Messages (fora da janela 24h) | ❌ Não documentado |

### 3.4 Exportação e integrações

| Feature | Situação |
|---------|----------|
| Exportar CSV do mês (`exportar`) | ❌ |
| Integração Google Sheets | ❌ |
| API REST para dashboard web | ❌ |
| Painel admin web | ❌ |

---

## Prioridade 4 — Escala e operação avançada

Para centenas/milhares de usuários ativos.

| Item | Situação | Ação |
|------|----------|------|
| Métricas Prometheus (`/metrics`) | ❌ | Jobs processados, latência Groq, fila Redis |
| Dead Letter Queue (jobs falhos) | ❌ | arq retry + tabela `failed_jobs` |
| Horizontal scaling do worker | 🟡 | Aumentar `ARQ_MAX_JOBS` e réplicas worker |
| Connection pooling documentado | 🟡 | Limites Postgres vs número de workers |
| Custo Groq por usuário/dia | ❌ | Contador Redis + teto opcional |
| Rate limit Groq (429) | ✅ Mensagem amigável | Circuit breaker global |
| Staging environment | ❌ | Stack idêntica com tokens Meta de teste |
| Feature flags | ❌ | Ex.: desligar áudio sem deploy |

---

## Prioridade 5 — Documentação e DX

| Item | Situação | Ação |
|------|----------|------|
| `newadd.md` | ✅ Spec atendida | Mover para `docs/` ou marcar como concluída; evitar duplicar com `readme.md` |
| `O_QUE_FALTA.md` (este arquivo) | ✅ | Atualizar conforme itens forem fechados |
| CHANGELOG.md | ❌ | Versões e breaking changes |
| CONTRIBUTING.md | ❌ | Se projeto open source ou time > 1 |
| Diagrama de sequência atualizado | 🟡 | `readme.md` tem Mermaid — revisar após mudanças |
| Playbook de incidentes | ❌ | Groq down, Meta down, DB cheio |

---

## Plano de execução sugerido (8 semanas)

### Semana 1–2 — Produção segura
1. Inicializar Git + `.gitignore`
2. Deploy HTTPS + checklist `DEPLOY.md`
3. Backup Postgres + runbook
4. Sentry + alerta de health
5. Texto LGPD na boas-vindas + comando `excluir meus dados` (mínimo viável)

### Semana 3–4 — Confiabilidade
1. Corrigir filtro de relatório por fuso do usuário
2. Testes de integração (database + correção + relatório)
3. `ruff` + `pytest-cov` no CI
4. Soft delete (migração `003`)

### Semana 5–6 — Produto que retém usuário
1. `extrato` (últimos 10 lançamentos)
2. Comando `limite [categoria] [valor]`
3. Comando `fuso [timezone]`
4. Exportar CSV (link ou texto chunked no WhatsApp)

### Semana 7–8 — Escala e polish
1. Métricas + dashboard básico
2. DLQ / retry webhook
3. Staging + CHANGELOG
4. Avaliar OCR de imagens (Groq vision ou serviço dedicado)

---

## Checklist “pronto para produção”

Marque quando cada item estiver **feito e testado**:

### Infra
- [ ] `.env` de produção preenchido (sem secrets no Git)
- [ ] `docker compose up` estável 24h+
- [ ] `/health` monitorado externamente
- [ ] Backup automático do Postgres testado (restore 1x)

### Segurança
- [ ] HMAC ativo (`WEBHOOK_SIGNATURE_REQUIRED=true`)
- [ ] Tokens Meta e Groq válidos e com escopo mínimo
- [ ] Rate limit adequado (`RATE_LIMIT_PER_MINUTE`)

### Funcional (manual WhatsApp)
- [ ] Registrar gasto texto
- [ ] Registrar gasto áudio
- [ ] Relatório com insights
- [ ] Desfazer último
- [ ] Corrigir dentro de 30 min
- [ ] Limite mensal
- [ ] Botões interativos
- [ ] Mensagem duplicada (idempotência)

### Legal
- [ ] Política de privacidade publicada (link na ajuda)
- [ ] Fluxo de exclusão de dados

### Qualidade
- [ ] `pytest` verde no CI
- [ ] Testes de integração críticos
- [ ] Cobertura mínima acordada

---

## Referência rápida — arquivos-chave

| Área | Arquivo |
|------|---------|
| Entrada HTTP | `app/routes/webhook.py` |
| Pipeline | `app/workers/message_processor.py` |
| Roteamento sem LLM | `app/services/message_router.py` |
| Persistência | `app/services/database.py` |
| Respostas WhatsApp | `app/services/whatsapp.py` |
| IA | `app/services/ai.py` |
| Deploy | `DEPLOY.md`, `docker-compose.yml` |
| Spec já entregue | `newadd.md` |

---

## Como usar este documento

1. Trabalhe **sempre de cima para baixo** (Prioridade 1 antes de 4).
2. Ao concluir um item, marque `[x]` neste arquivo (ou mova para uma seção “Concluído” no final).
3. Quando o **Checklist “pronto para produção”** estiver 100%, o sistema pode ser considerado **completo para lançamento público controlado**.
4. Itens da **Prioridade 3+** são evolução contínua — não bloqueiam um lançamento beta fechado.

---

*Gerado por análise estática do repositório. Revisar após cada sprint.*
