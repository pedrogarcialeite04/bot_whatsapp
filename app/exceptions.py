"""Exceções de domínio compartilhadas entre serviços."""


class AIRateLimitError(Exception):
    """Provedor de IA retornou HTTP 429 (limite de requisições excedido)."""

    def __init__(self, provider: str = "Groq") -> None:
        self.provider = provider
        super().__init__(f"Rate limit excedido no provedor {provider}")
