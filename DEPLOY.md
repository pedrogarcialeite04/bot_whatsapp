# Deploy

Guia rápido. Detalhes do agente: [README.md](./README.md).

## Variáveis obrigatórias

Copie `.env.example` → `.env` e preencha tokens Meta, `GROQ_API_KEY` e `WHATSAPP_APP_SECRET` (produção).

## Stack

```bash
docker compose up --build -d
curl http://localhost:8000/health
```

## Meta for Developers

- **Callback URL:** `https://SEU_DOMINIO/webhook`
- **Verify token:** `WHATSAPP_VERIFY_TOKEN`
- **Field:** `messages`
- **Produção:** `WEBHOOK_SIGNATURE_REQUIRED=true`

## Testes manuais no WhatsApp

| Mensagem | Esperado |
|----------|----------|
| `Gastei 30 no uber` | Confirmação + botões |
| Botão **Desfazer** | Remove último lançamento |
| `corrigir gastei 50 no jantar` | Antes/Depois (≤ 30 min) |
| `relatório` | Balanço com insights |
| `limite 4000` | Orçamento salvo |
