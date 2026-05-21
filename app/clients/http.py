"""Cliente HTTP assíncrono compartilhado (Meta, mídia, etc.)."""

import httpx

_client: httpx.AsyncClient | None = None


async def init_http_client() -> None:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=30.0)


async def close_http_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def get_http_client() -> httpx.AsyncClient:
    """Retorna o cliente; cria um pool local se init não foi chamado (ex.: testes)."""
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=30.0)
    return _client
