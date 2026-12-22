"""
✅ TTS message notification module (for inter-service communication)
- Non-blocking asynchronous call
"""

import httpx
import asyncio
from typing import Optional, Dict, Any, Literal


TTS_MESSAGE_URL = "http://localhost:8602/tts/message"

_tts_client: Optional[httpx.AsyncClient] = None


def init_tts_client(
    tts_message_url: str = TTS_MESSAGE_URL,
    timeout: float = 10.0,
) -> None:
    global _tts_client
    if _tts_client is not None:
        return

    _tts_client = httpx.AsyncClient(
        timeout=httpx.Timeout(timeout),
        headers={
            "User-Agent": "Tool-Wrapper/TTS-Message-Notifier/1.0",
            "X-Client-Source": "tool-wrapper"
        }
    )
    print(f"✅ TTS Message Notifier initialized (url={tts_message_url})")

async def close_tts_client() -> None:
    if _tts_client:
        await _tts_client.aclose()
        _tts_client = None

def _ensure_client() -> httpx.AsyncClient:
    global _tts_client
    if _tts_client is None:
        init_tts_client()

    return _tts_client

# ============ Core API ============
async def push_message_ready(
    text: str,
    client_id: str,
    media_type: Literal["video", "audio", "book", "photo"] = "video",
    filename: Optional[str] = None,
    url: Optional[str] = None,
    source: str = "asr_server",
) -> bool:

    if not client_id.strip():
        print(f"[TTS-Message-Notifier] ⚠️ Skipping: empty client_id")
        return False

    # Construct payload (strictly matching the expected structure of /tts/message)
    payload: Dict[str, Any] = {
        "text": text,
        "client_id": client_id,
        "source": source,
    }

    if filename:
        payload["filename"] = filename
    if url:
        payload["url"] = url

    client = _ensure_client()
    try:
        resp = await client.post(TTS_MESSAGE_URL, json=payload)
        success = resp.status_code == 200
        if success:
            print(f"📡 [TTS-Message-Notifier] ✅ Pushed message to client {client_id}")
        else:
            print(f"📡 [TTS-Message-Notifier] ❌ Failed: {resp.status_code} - {resp.text[:50]}")
        return success
    except httpx.TimeoutException:
        print(f"📡 [TTS-Message-Notifier] ⏱️ TIMEOUT to {TTS_MESSAGE_URL}")
        return False
    except httpx.RequestError as e:
        print(f"📡 [TTS-Message-Notifier] 🌐 NETWORK ERROR: {e}")
        return False
    except Exception as e:
        print(f"📡 [TTS-Message-Notifier] ❌ Unexpected error: {e}")
        return False

