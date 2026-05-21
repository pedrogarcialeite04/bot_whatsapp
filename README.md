# Assistente Financeiro WhatsApp

Bot financeiro pessoal no **WhatsApp**: o usuário envia texto ou áudio; um **agente** interpreta a mensagem, grava gastos/receitas no **PostgreSQL** e responde no chat com confirmação, relatórios e alertas de orçamento.

**Stack:** Python 3.11 · FastAPI · arq + Redis · PostgreSQL · Groq (Llama 3.3 + Whisper) · Meta WhatsApp Cloud API

---

## Como o agente funciona

O sistema não é um único script: é um **pipeline em duas fases** — recepção instantânea (API) e processamento inteligente (worker). Isso garante que a Meta sempre receba HTTP 200 rápido, enquanto IA e banco rodam em segundo plano.

```mermaid
sequenceDiagram
    participant U as Usuário WhatsApp
    participant M as Meta Cloud API
    participant API as FastAPI (app)
    participant R as Redis (fila arq)
    participant W as Worker (arq)
    participant G as Groq (LLM / Whisper)
    participant DB as PostgreSQL

    U->>M: Mensagem texto/áudio/botão
    M->>API: POST /webhook
    API->>API: Valida HMAC (produção)
    API->>R: Enfileira job
    API->>M: 200 OK (queued)
    R->>W: process_incoming_message_task
    W->>DB: Idempotência + lock
    alt Áudio
        W->>M: Download mídia
        W->>G: Whisper (transcrição)
    end
    W->>W: message_router (comando?)
    alt Comando rápido
        W->>DB: relatório / apagar / limite
    else Linguagem natural
        W->>G: Llama (JSON estruturado)
        W->>DB: INSERT transação
    end
    W->>M: Resposta WhatsApp
    M->>U: Confirmação / relatório / erro
```

### Fase 1 — Webhook (`app/routes/webhook.py`)

1. A Meta envia `POST /webhook` com o evento da mensagem.
2. Se `WEBHOOK_SIGNATURE_REQUIRED=true`, o corpo é validado com **HMAC SHA-256** (`app/security/webhook.py`).
3. O payload é parseado: `wamid`, telefone, texto, áudio ou botão interativo.
4. Tipos suportados: **text**, **audio**, **interactive** (botões). Imagem, vídeo etc. geram resposta educativa, sem IA.
5. Um job é enfileirado no Redis: `process_incoming_message_task`.
6. A API responde **imediatamente** `{ "status": "queued" }` — sem esperar Groq nem banco.

### Fase 2 — Worker (`app/workers/message_processor.py`)

O worker arq (`app/workers/arq_worker.py`) consome a fila e executa, **nesta ordem**:

| Etapa | O que faz | Módulo |
|-------|-----------|--------|
| 1 | Mensagem já processada? (`processed_messages`) | `database.py` |
| 2 | Lock Redis por `wamid` (evita duplo processamento) | `locks.py` |
| 3 | Marca como lida + indicador "digitando" | `whatsapp.py` |
| 4 | Rate limit por telefone | `rate_limit.py` |
| 5 | Se áudio → download Meta + **Whisper** → texto | `media.py` |
| 6 | **Roteador** decide o tipo de reação | `message_router.py` |
| 7a | Comando/botão → ação direta (sem LLM) | `commands.py`, `database.py` |
| 7b | Finanças → **Llama 3.3** extrai JSON | `ai.py` |
| 8 | Persiste transação ou gera relatório | `database.py` |
| 9 | Alerta de orçamento (despesas) | `database.py` |
| 10 | Envia resposta formatada (+ botões opcionais) | `whatsapp.py` |

---

## O “cérebro” do agente: roteador vs IA

Antes de chamar a LLM (custo + latência), o **`message_router`** classifica a entrada:

```
Mensagem recebida
       │
       ▼
┌──────────────────┐
│ message_router   │
└────────┬─────────┘
         │
    ┌────┴────┬──────────┬────────────┬─────────────┐
    ▼         ▼          ▼            ▼             ▼
 Botão    ajuda/     oi/bom dia   limite 5000   gastei 50...
 Desfazer relatório              SET_BUDGET   FINANCIAL_LLM
    │         │          │            │             │
    └─────────┴──────────┴────────────┘             │
              SEM LLM                                 ▼
                                            Groq → ExtractionResult
                                            → persist / relatório
```

**Sem LLM (fast-path):** `ajuda`, `relatório`, `desfazer`, `corrigir [texto]`, `limite N`, saudações, botões *Desfazer / Corrigir / Relatório*.

**Com LLM:** frases como *"Gastei 45 no almoço"* ou *"Me mostra o extrato do mês"*.

### Contrato da IA (`ExtractionResult`)

A Groq devolve **apenas JSON**:

```json
{
  "is_transaction": true,
  "transaction_type": "expense",
  "value": 45.90,
  "category": "alimentacao",
  "description": "Almoço",
  "is_report_request": false
}
```

- `is_transaction` + `value > 0` → grava em `transactions` (idempotente por `wamid`).
- `is_report_request` → relatório mensal avançado (categorias, %, insights).
- Mensagem sem finanças → texto educativo, sem gravar nada.

Prompt completo: `app/services/ai.py` (`SYSTEM_PROMPT`).

---

## Funcionalidades para o usuário

| Entrada | Comportamento |
|---------|----------------|
| Texto/áudio de gasto ou receita | Confirmação + botões *Desfazer / Corrigir / Relatório* |
| `relatório` / `resumo` | Balanço do mês com categorias, barras e insights |
| `desfazer` / botão *Desfazer* | Remove o último lançamento |
| `corrigir gastei 50 no jantar` | Atualiza último lançamento (janela de 30 min) |
| `limite 5000` | Salva orçamento mensal do usuário |
| `ajuda` / `oi` | Ajuda ou boas-vindas (com botões) |
| Mesmo `wamid` reenviado | Mensagem de duplicata (idempotência) |

---

## Arquitetura de deploy

```text
┌─────────────┐     ┌─────────────┐     ┌──────────────┐
│   app       │     │   worker    │     │  PostgreSQL  │
│  FastAPI    │────▶│    arq      │────▶│  transações│
│  :8000      │     │             │     │  usuários    │
└──────┬──────┘     └──────┬──────┘     └──────────────┘
       │                   │
       └─────────┬─────────┘
                 ▼
           ┌──────────┐
           │  Redis   │
           │ fila+RL  │
           └──────────┘
```

| Serviço | Função |
|---------|--------|
| `app` | Webhook, `/health`, enfileira jobs |
| `worker` | Processa mensagens e chama Groq/Meta |
| `db` | PostgreSQL 16 |
| `redis` | Fila arq, rate limit, locks |

---

## Início rápido

### 1. Variáveis de ambiente

```bash
cp .env.example .env
```

Preencha no `.env` (nunca commite este arquivo):

- `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_APP_SECRET` (obrigatório em produção)
- `GROQ_API_KEY`
- `WEBHOOK_SIGNATURE_REQUIRED=true` em produção

### 2. Subir com Docker

```bash
docker compose up --build -d
curl http://localhost:8000/health
```

O container `app` roda `alembic upgrade head` e sobe o Gunicorn (`start.sh`).

### 3. Configurar webhook na Meta

| Campo | Valor |
|-------|--------|
| Callback URL | `https://SEU_DOMINIO/webhook` |
| Verify token | = `WHATSAPP_VERIFY_TOKEN` |
| Webhook fields | **messages** |

### 4. Testes

```bash
pip install -r requirements.txt
pytest -v
```

---

## Estrutura do código

```text
app/
├── main.py                 # FastAPI + lifespan
├── routes/webhook.py       # GET/POST /webhook
├── workers/
│   ├── arq_worker.py       # Configuração arq
│   └── message_processor.py # Pipeline do agente
├── services/
│   ├── message_router.py   # Decisão sem LLM
│   ├── commands.py         # Parser de comandos
│   ├── ai.py               # Extração Groq
│   ├── database.py         # CRUD, relatório, orçamento
│   ├── whatsapp.py         # Envio e formatação
│   └── media.py            # Áudio → Whisper
├── models/                 # SQLAlchemy
├── schemas/                # Pydantic (entrada + extração)
└── security/webhook.py     # HMAC
```

---

## Segurança e resiliência

- **HMAC** no webhook em produção
- **Idempotência** por `wamid` em `transactions` e `processed_messages`
- **Lock Redis** por mensagem (TTL 5 min)
- **Rate limit** por telefone (Redis, fail-open se Redis cair)
- **Retry** no envio WhatsApp (429/5xx) e na conexão do worker

---

## Roadmap

Itens pendentes para produção completa (backup, LGPD, testes de integração, etc.): ver **[O_QUE_FALTA.md](./O_QUE_FALTA.md)**.

---

## Licença

Uso privado — repositório [pedrogarcialeite04/bot_whatsapp](https://github.com/pedrogarcialeite04/bot_whatsapp).
