"""Contrato de mensagem recebida do webhook Meta."""

from dataclasses import dataclass
from enum import Enum


class InboundKind(str, Enum):
    TEXT = "text"
    AUDIO = "audio"
    INTERACTIVE = "interactive"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class InboundMessage:
    wamid: str
    phone_number: str
    kind: InboundKind
    text: str = ""
    media_id: str | None = None
    mime_type: str | None = None
    display_name: str | None = None
    button_id: str | None = None
    unsupported_type: str | None = None
