# server_base_clone.py
"""
Qwen3-TTS FastAPI Service: Streaming WebSocket TTS support
"""

import warnings
import asyncio
import datetime
import os
import json
import uuid
import uvicorn
from pathlib import Path
from typing import Optional, Dict
from functools import partial
from fastapi import FastAPI, Depends, WebSocket, BackgroundTasks, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager, contextmanager
import torch

from qwen3_tts_service_base_clone import Qwen3TTSService
from smart_sentence_split import smart_sentence_split


# ===== Configuration Section =====
# TODO: Change to your TTS model path(DIR)
TTS_MODEL_PATH = "/home/<user>/model/Qwen3-TTS-12Hz-1.7B/Qwen3-TTS-12Hz-1.7B-Base/"
# Relative path, no need to modify
TTS_FILES_DIR = Path("tts_files")
TTS_FILES_DIR.mkdir(exist_ok=True)
# === 🔒 Critical!!! Hardcoded allowed client UUID list (security whitelist) ===
ALLOWED_UUIDS = [
    "client-12345678-dead-beef-cafe-babef00d1234",  # Device1
    "client-11111111-aaaa-bbbb-cccc-ddddeeeeffff",  # Device2
    "client-22222222-aaaa-bbbb-cccc-ddddeeeeffff",  # Device3
]


class ClientContext:
    def __init__(self, websocket: WebSocket, client_id: str = None):
        self.websocket = websocket
        self.cancel_event = asyncio.Event()
        self.active_task: Optional[asyncio.Task] = None
        self.client_id = client_id

# === Global message subscribers (WebSocket) ===
subscribers: Dict[WebSocket, str] = {}  # ws → client_id
client_contexts: Dict[WebSocket, ClientContext] = {}

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_service()
    yield

    for ws in list(subscribers.keys()):
        await ws.close()

# Global service instance
tts_service: Optional[Qwen3TTSService] = None

def get_tts_service() -> Qwen3TTSService:
    global tts_service
    if tts_service is None:
        raise RuntimeError("TTS service not initialized. Call init_service() on startup.")
    return tts_service

def init_service():
    global tts_service
    if tts_service is None:
        tts_service = Qwen3TTSService(
            model_path=TTS_MODEL_PATH,
            device="cuda:0",
            torch_dtype=torch.bfloat16,
            compile=True,
            compile_mode="reduce-overhead",
            warmup=True,
        )
    print("✅ TTS service initialized (Base + Clone)")

app = FastAPI(lifespan=lifespan, title="Qwen3-TTS Streaming API + Message Pusher", version="1.0.0")

@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "service": "Qwen3-TTS",
        "version": "1.0.0",
        "port": 8602
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    init_service()

@app.get("/", response_class=HTMLResponse)
async def root():
    return """
    <html>
      <head><title>Qwen3-TTS Streaming</title></head>
      <body>
        <h1>🚀 Qwen3-TTS Streaming Service</h1>
        <ul>
          <li>WebSocket: <code>ws://localhost:8602/tts/stream</code></li>
        </ul>
      </body>
    </html>
    """

# === Background task function: Generate and save reminder audio, then push notification ===
async def background_reminder_task(payload: Dict[str, str]):
    """
    Background async task:
    1. Generate single-shot TTS audio (non-streaming, saved directly to fixed path)
    2. Push WebSocket notification to **only the target client** (if connected)
    """
    text = payload.get("text", "")
    if text.startswith("Error"):
        print(text)
        return
    
    now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = f"reminder_{uuid.uuid4().hex[:6]}_{now_str}.wav"
    file_path = TTS_FILES_DIR / filename
    
    try:
        service = get_tts_service()
        audio, sr = await asyncio.to_thread(
            service.generate,
            text=text,
            speaker="Vivian",
            instruct="Using clear and gentle tone to remind the user",
            save_path=str(file_path)
        )
        print(f"✅ Reminder audio saved to {file_path}")

        # 🔔 Push to **only the target client** (no broadcast)
        # Extract target client_id from payload
        target_client_id = payload.get("client_id")
        if not target_client_id:
            print(f"⚠️ No 'client_id' in payload; skipping push")
            return

        found = False
        for ws, cid in list(subscribers.items()):
            if cid == target_client_id:
                msg = {
                    "type": "reminder_ready",
                    "text": payload.get("text"),
                    "source": payload.get("source", ""),
                    "filename": filename,
                    "url": f"/tts_files/{filename}"
                }
                try:
                    await ws.send_json(msg)
                    print(f"📡 Pushed 'reminder_ready' to client {target_client_id}")
                    found = True
                except Exception as e:
                    print(f"❌ Failed to push to client {target_client_id}: {e}")
                break  # Only one match expected

        if not found:
            print(f"ℹ️ Client {target_client_id} not found; reminder not pushed")

    except Exception as e:
        print(f"❌ Background reminder task failed: {e}")

# === /tts/message endpoint ===
@app.post("/tts/message")
async def post_reminder_message(payload: Dict[str, str], background_tasks: BackgroundTasks):
    """
    Accept reminder text (called by APScheduler), trigger TTS generation + WebSocket push to target client
    """
    text = payload.get("text", "").strip()
    print(f"✅ Message received，text={text}")
    if not text:
        return {"status": "error", "message": "Missing 'text' field"}

    background_tasks.add_task(background_reminder_task, payload)
    
    return {
        "status": "ok",
        "message": "Reminder queued for TTS generation and broadcast",
        "text_preview": text[:50] + "..." if len(text) > 50 else text
    }

# Long connection mode
@app.websocket("/tts/stream")
async def stream_tts_endpoint(websocket: WebSocket):
    await websocket.accept()

    # === 🔒 Authentication phase: Wait for client to send client_id ===
    try:
        auth_msg = await asyncio.wait_for(websocket.receive_json(), timeout=3.0)  # 3秒超时
    except asyncio.TimeoutError:
        print("⚠️ WebSocket auth timeout; closing connection")
        await websocket.close(code=4008, reason="Authentication timeout")
        return
    except WebSocketDisconnect:
        return

    # Validate authentication message
    if auth_msg.get("type") != "auth":
        print(f"⚠️ First message must be auth; got {auth_msg.get('type')}")
        await websocket.close(code=4003, reason="Expected auth message")
        return

    provided_client_id = auth_msg.get("client_id", "").strip()
    if not provided_client_id:
        await websocket.close(code=4003, reason="Missing client_id in auth")
        return

    # ✅ Validate against whitelist (security enhancement)
    if provided_client_id not in ALLOWED_UUIDS:
        print(f"❌ Rejected unknown client: {provided_client_id}")
        await websocket.close(code=4003, reason="Client not authorized")
        return

    # ✅ Use the fixed UUID provided by the client!
    client_id = provided_client_id
    print(f"✅ Authenticated client: {client_id}")

    # === Normal registration flow ===
    ctx = ClientContext(websocket, client_id=client_id)
    client_contexts[websocket] = ctx
    subscribers[websocket] = client_id

    try:
        while True:
            try:
                data = await websocket.receive_json()
            except WebSocketDisconnect:
                print(f"⚠️ Client {ctx.client_id} disconnected")
                break
            except Exception as e:
                print(f"⚠️ Client {ctx.client_id} error: {e}")
                break

            msg_type = data.get("type", "tts")

            if msg_type == "cancel":
                print(f"[CANCEL] Client {ctx.client_id} requested cancellation")
                ctx.cancel_event.set()

                if ctx.active_task and not ctx.active_task.done():
                    ctx.active_task.cancel()
                    try:
                        await ctx.active_task
                    except asyncio.CancelledError:
                        pass

                ctx.cancel_event.clear()
                try:
                    await websocket.send_json({"type": "canceled"})
                except:
                    pass
                continue

            elif msg_type == "tts":
                if ctx.active_task and not ctx.active_task.done():
                    print(f"[INTERRUPT] Client {ctx.client_id} sent new request → canceling previous task")
                    ctx.active_task.cancel()
                    try:
                        await ctx.active_task
                    except asyncio.CancelledError:
                        pass

                ctx.cancel_event.clear()

                task = asyncio.create_task(
                    _process_tts_request(ctx, data)
                )
                ctx.active_task = task
                task.add_done_callback(partial(_handle_task_done, ctx.client_id))
    except Exception as e:
        print(f"❌ WebSocket error for {ctx.client_id}: {e}")
    finally:
        print(f"🔍 [CLEANUP START] client_id={client_id}, subscribers before cleanup: {len(subscribers)}")
        if ctx.active_task:
            task_to_cancel = ctx.active_task
            ctx.active_task = None
            
            if not task_to_cancel.done():
                task_to_cancel.cancel()
                try:
                    await task_to_cancel
                except asyncio.CancelledError:
                    pass
        
        client_contexts.pop(websocket, None)

        async def delayed_cleanup():
            await asyncio.sleep(0.05)
            try:
                if websocket in subscribers:
                    try:
                        await websocket.send_json({"type": "cleanup_ack"})
                    except (WebSocketDisconnect, RuntimeError):
                        pass
                    subscribers.pop(websocket, None)
                    print(f"✅ [DELAYED CLEANUP] client_id={client_id}, subscribers now: {len(subscribers)}")
            except Exception as e:
                print(f"[DELAYED CLEANUP] Error: {e}")

        asyncio.create_task(delayed_cleanup())

        print(f"🔌 Client {client_id} marked for delayed cleanup (subscribers still valid)")
       
        print(f"🔌 Client {ctx.client_id} fully disconnected & cleaned up")
 

# === New: Inter-service communication endpoint ===
@app.post("/tts/media-pushed")
async def media_pushed(payload: Dict[str, str]):
    """
    Accept notification from other services to push media/playlist ready to **only the specified client**
    """
    media_type = payload.get("media_type")
    client_id = payload.get("client_id")
    text = payload.get("text")
    print(f"✅ Received request for client ID '{client_id}'.")
    if not client_id:
        return {"status": "error", "message": "Missing client_id"}

    # ✅ Select message source
    # LTX-2 branch progress bar display
    if payload.get("source") == "ltx_server":
        if text != "100":
            print(f"[{payload.get('source')}] → Generation stage：{text}。")
            msg = {"type": "ltx_server",
                   "media_type": "video",
                   "text": text,
            }
        elif text == "100":
            msg = {"type": "ltx_server",
                   "media_type": "video",
                   "filename": payload.get("filename"),
            }
        elif text == "error":
            print(f"[ltx_server] ❌ Video generation failed.")
            return
    # Z-IMAGE-TURBO branch progress bar display
    elif payload.get("source") == "zimage_server":
        if text != "100":
            print(f"[{payload.get('source')}] → Generation stage：{text}。")
            msg = {"type": "zimage_server",
                   "media_type": "img",
                   "text": text,
            }
        elif text == "100":
            msg = {"type": "zimage_server",
                   "media_type": "img",
                   "filename": payload.get("filename"),
            }
        elif text == "error":
            print(f"[zimage_server] ❌ Image generation failed")
            return

    # Media search branch
    elif payload.get("source") == "media_search":
        print(f"✅ Notify client {client_id} to download media search results list file.")
        msg = {
            "type": "media_playlist_ready",
            "media_type": media_type,
            "filename": "playlist.txt",
            "url": "/tts_files/playlist.txt"
        }
    # 客户端分支
    elif payload.get("source") == "client":
        print(f"✅ Received notification to clean expired message files.")
        if payload.get("task_type") == "clean_file":
            clean_file_path = payload.get("file_path")
            clean_file(clean_file_path)
        return
    
    # 🔸 Push to **only the target client** (no broadcast)
    for ws, cid in list(subscribers.items()):
        if cid == client_id:
            try:
                await ws.send_json(msg)
                print(f"📡 Pushed playlist to client {client_id}")
                return {"status": "success", "pushed_to": client_id}
            except Exception as e:
                return {"status": "error", "message": str(e)}
    
    print(f"⚠️ Client {client_id} not found, broadcasting...")
    for ws in list(subscribers.keys()):
        try:
            await ws.send_json(msg)
        except:
            pass
    return {"status": "success", "broadcasted": True}

def clean_file(clean_file_path: str):
    
    pathlib_path = Path(clean_file_path)
    if pathlib_path.is_file():
        try:
            pathlib_path.unlink(missing_ok=True)
            print(f"✓ Successfully deleted：{pathlib_path}")
        except PermissionError:
            print(f"✗ Permission denied, cannot delete：{pathlib_path}")
        except OSError as e:
            print(f"✗ Deletion failed：{pathlib_path} - {e}")
    else:
        print(f"ℹ Target is not a file or does not exist：{pathlib_path}")

def _handle_task_done(client_id, task):
    try:
        if task.cancelled():
            print(f"[TASK] {client_id} task was cancelled")
        elif task.exception() is not None:
            exc = task.exception()
            print(f"[TASK] {client_id} task finished with exception: {exc}")
        else:
            print(f"[TASK] {client_id} task finished successfully")
    except ValueError:
        print(f"[TASK] {client_id} task in invalid state")

async def _process_tts_request(ctx: ClientContext, data: dict):
    text = data.get("text", "").strip()
    if not text:
        try:
            await ctx.websocket.send_json({"type": "error", "msg": "Missing 'text' field"})
        except:
            pass
        return

    sentences = smart_sentence_split(text)
    total = len(sentences)

    service = get_tts_service()
    try:
        for i, sent in enumerate(sentences):
            if ctx.cancel_event.is_set():
                print(f"[CANCEL] Generation interrupted at sentence {i+1}/{total}")
                try:
                    await ctx.websocket.send_json({
                        "type": "canceled",
                        "canceled_at": i + 1,
                        "total": total
                    })
                except:
                    pass
                return

            try:
                audio, sr = await asyncio.to_thread(
                    service.generate,
                    text=sent,
                    speaker=data.get("speaker", "Vivian"),
                    instruct=data.get("instruct", "Read with stable and consistent tone"),
                    save_path=None
                )
                audio_bytes = audio.tobytes()
                hex_data = audio_bytes.hex()
                payload = {
                    "index": i,
                    "total": total,
                    "sr": sr,
                    "duration": len(audio) / sr,
                    "data": hex_data,
                    "text": sent
                }
                await ctx.websocket.send_json({"type": "audio_chunk", **payload})
            except Exception as e:
                await ctx.websocket.send_json({"type": "error", "msg": f"Generation error at {i}: {str(e)}"})
                print(f"❌ Generation failed at sentence {i}: {e}")
                return

        # ✅ Normal completion
        if not ctx.cancel_event.is_set():
            await ctx.websocket.send_json({"type": "done", "total_chunks": total})
            print(f"✅ Generation completed for request #{i+1}/{total} → client {ctx.client_id}")

    except asyncio.CancelledError:
        print(f"[CANCELLED] Task for {ctx.client_id} was cancelled explicitly")
        try:
            await ctx.websocket.send_json({"type": "canceled", "reason": "task_cancelled"})
        except:
            pass
        raise


