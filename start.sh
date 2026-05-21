#!/usr/bin/env bash
set -e

echo "══════════════════════════════════════════════════"
echo " Assistente Financeiro WhatsApp — Inicialização"
echo "══════════════════════════════════════════════════"

echo "[1/2] Executando migrações do banco de dados..."
alembic upgrade head
echo "      Migrações aplicadas com sucesso."

echo "[2/2] Iniciando servidor Gunicorn + Uvicorn..."
exec gunicorn app.main:app \
    --worker-class uvicorn.workers.UvicornWorker \
    --workers "${GUNICORN_WORKERS:-2}" \
    --bind "0.0.0.0:${PORT:-8000}" \
    --timeout 120 \
    --graceful-timeout 30 \
    --keep-alive 5 \
    --access-logfile - \
    --error-logfile -
