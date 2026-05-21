from app.routes.webhook import _extract_message_data


def test_extract_text_message():
    body = {
        "entry": [{
            "changes": [{
                "value": {
                    "contacts": [{"wa_id": "5511999999999", "profile": {"name": "Pedro"}}],
                    "messages": [{
                        "id": "wamid.abc123",
                        "from": "5511999999999",
                        "type": "text",
                        "text": {"body": "Gastei 30 no uber"},
                    }],
                },
            }],
        }],
    }
    data = _extract_message_data(body)
    assert data is not None
    assert data["wamid"] == "wamid.abc123"
    assert data["phone_number"] == "5511999999999"
    assert data["message_body"] == "Gastei 30 no uber"
    assert data["display_name"] == "Pedro"


def test_extract_audio_message():
    body = {
        "entry": [{
            "changes": [{
                "value": {
                    "contacts": [{"wa_id": "5511999999999"}],
                    "messages": [{
                        "id": "wamid.audio1",
                        "type": "audio",
                        "audio": {"id": "media123", "mime_type": "audio/ogg"},
                    }],
                },
            }],
        }],
    }
    data = _extract_message_data(body)
    assert data is not None
    assert data["media_id"] == "media123"
    assert data["mime_type"] == "audio/ogg"


def test_extract_unsupported_media():
    body = {
        "entry": [{
            "changes": [{
                "value": {
                    "contacts": [{"wa_id": "5511999999999"}],
                    "messages": [{"id": "wamid.img", "type": "image", "from": "5511999999999"}],
                },
            }],
        }],
    }
    data = _extract_message_data(body)
    assert data is not None
    assert data["message_kind"] == "unsupported"
    assert data["unsupported_type"] == "image"


def test_extract_interactive_button():
    body = {
        "entry": [{
            "changes": [{
                "value": {
                    "contacts": [{"wa_id": "5511999999999"}],
                    "messages": [{
                        "id": "wamid.btn1",
                        "from": "5511999999999",
                        "type": "interactive",
                        "interactive": {
                            "type": "button_reply",
                            "button_reply": {"id": "btn_undo", "title": "Desfazer"},
                        },
                    }],
                },
            }],
        }],
    }
    data = _extract_message_data(body)
    assert data is not None
    assert data["message_kind"] == "interactive"
    assert data["button_id"] == "btn_undo"
    assert data["message_body"] == "Desfazer"
