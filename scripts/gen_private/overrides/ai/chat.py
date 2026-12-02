"""Overrides merged into sesamehr/private/ai/chat.py."""

import base64
import json

from .._base import encode, parse


class AiChatModule:
    def messages(self, *args, **kwargs):
        # Same request as `messages_raw`; `data` is base64 of a UTF-8 JSON array
        # (TS: atob → TextDecoder → JSON.parse).
        raw = self._get(f"/chats/{encode(chat_id)}", _params)
        text = base64.b64decode(raw["data"]).decode("utf-8", errors="replace")
        return parse(list[AiChatMessage], json.loads(text))
