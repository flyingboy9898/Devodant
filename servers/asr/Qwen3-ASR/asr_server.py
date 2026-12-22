# server.py
# 模型：Qwen3-ASR-0.6B(can be replaced with 1.7B directly)

import os
import sys
import time
import asyncio
import httpx
import io
import wave
import json
import subprocess
import concurrent.futures
from functools import wraps
from typing import Optional, Dict, Any
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, File, UploadFile, Form
from fastapi.responses import StreamingResponse
import uvicorn
import soundfile as sf
import numpy as np
import requests
import logging
logging.basicConfig(level=logging.ERROR, format="[%(asctime)s] %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


# ===== Configuration Section =====
# Change <user> to your path and make sure the full path is correct.
ASR_MODEL_PATH = "/home/<user>/model/Qwen3-ASR-0.6B/"
ASR_MAX_NEW_TOKENS = 256
ASR_MAX_BATCH = 32
LLAMA_WRAPPER_PATH = "/home/<user>/tool-wrapper/llama_server_wrapper.py"
# No need to be changed
LLM_API_URL = "http://localhost:8080/v1/chat/completions"
LTX_SERVICE_URL= "http://localhost:8605/generate"

ASR_SERVER_DIR = Path(__file__).resolve().parent
ROOT_DIR = ASR_SERVER_DIR.parent
TOOL_WRAPPER_DIR = ROOT_DIR / "tool-wrapper"

# Add tool-wrapper to PYTHONPATH
if str(TOOL_WRAPPER_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_WRAPPER_DIR))
    
# ===== Import TTS media notification module (common utility)=====
from tts_notifier.tts_notifier import (
    init_tts_client,
    close_tts_client,
    push_message_ready
)

# 🔥 Critical: Must be set BEFORE importing torch!
os.environ["TORCHDYNAMO_VERBOSE"] = "0"
os.environ["TORCHINDUCTOR_FORCE_FALLBACKS"] = "1"
os.environ["TORCH_COMPILE"] = "0"

executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)

# ===== ASR Model Loading (Singleton) =====
import torch
from qwen_asr import Qwen3ASRModel

print("⏳ Loading Qwen3-ASR-0.6B ...")

asr_model = Qwen3ASRModel.from_pretrained(
    ASR_MODEL_PATH,
    dtype=torch.bfloat16,
    device_map="cuda:0",
    attn_implementation="flash_attention_2",
    max_inference_batch_size=ASR_MAX_BATCH,
    max_new_tokens=ASR_MAX_NEW_TOKENS,
)

# ===== Initialize TTS media notification client (must be after model load, before startup) =====
def startup_tts_notifier():
    try:
        init_tts_client()
    except Exception as e:
        logger.warning(f"⚠️ Failed to init TTS notifier: {e}")

async def shutdown_tts_notifier():
    try:
        await close_tts_client()
    except Exception as e:
        logger.error(f"❌ Failed to close TTS notifier: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("🚀 Initializing TTS notifier...")
    startup_tts_notifier()

    yield
    
    print("🛑 Shutting down TTS notifier...")
    await shutdown_tts_notifier()

# ===== FastAPI App =====
app = FastAPI(title="Qwen3 ASR-LLM-TTS Pipeline Server", lifespan=lifespan)

@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "service": "Qwen3-ASR",
        "port": 8601
    }

# ===== ASR Inference Wrapper =====
def run_asr(audio_bytes: bytes, context: str = "") -> str:
    """
    Convert WAV bytes → text (uses audio=(ndarray, sr) input directly, no disk I/O)
    """
    start = time.time()
    try:
        # Step 1: Parse audio into numpy (float32, 16kHz, mono)
        audio_io = io.BytesIO(audio_bytes)
        audio, sr = sf.read(audio_io, dtype='float32')

        # Force resampling to 16kHz (ASR requirement)
        if sr != 16000:
            import librosa
            audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
            sr = 16000

        # Convert to mono (avoid multi-channel issues)
        if len(audio.shape) > 1:
            audio = audio.mean(axis=1)

        # Step 2: Pass (audio, sr) tuple directly → zero I/O!
        results = asr_model.transcribe(
            audio=(audio, sr),
            context=context,
            language=None,
            return_time_stamps=False
        )
        print(f"✅ [ASR_SERVER] inference completed! Time: {time.time() - start:.2f}s")
        text = results[0].text.strip()
        return text

    except Exception as e:
        raise RuntimeError(f"ASR failed: {e}")

def run_in_executor(f):
    @wraps(f)
    async def wrapper(*args, **kwargs):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(executor, lambda: f(*args, **kwargs))
    return wrapper

# ===== Async wrapper call =====
async def run_generate_wrapper_async(
    client_id: str, 
    generate_type: str,
    payload: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Generic generation task gateway
    """
    if generate_type == "ltx_video":
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(f"{LTX_SERVICE_URL}", json=payload)
                if response.status_code == 200:
                    return {"success": True, "type": "ltx_video", "msg": "Video generation started"}
                else:
                    return {"success": False, "error": f"LTX Service Error: {response.text}"}
        except Exception as e:
            logger.error(f"LTX Service Connection Error: {e}")
            return {"success": False, "error": f"Cannot connect to LTX service: {e}"}
            
    elif generate_type == "flux_image":
        # Example: future extension
        logger.info(f"Calling Flux Image Service for {client_id}...")
        # ... similar logic ...
        return {"success": True, "type": "flux_image", "msg": "Image generation started"}
        
    else:
        return {"success": False, "error": f"Unknown generate_type: {generate_type}"}

@run_in_executor
def run_llama_wrapper_async(prompt: str, client_id: str = "") -> Dict[str, str]:
    """
    🔥 Critical: Must use async subprocess call (avoid blocking ASR's async event loop)
    - Uses Popen + real-time stdout for debugging output
    """
    print("=" * 70)
    print(f"🔍 [WRAPPER ASYNC] Start execution：prompt='{prompt[:50]}...'")

    try:
        resp = requests.get("http://localhost:8080/health", timeout=2.0)
        if resp.status_code != 200:
            return {"success": False, "error": f"⚠️ LLM service health check failed：HTTP {resp.status_code}"}
    except Exception as e:
        return {"success": False, "error": f"⚠️ LLM service unresponsive（8080）：{e}"}

    if not Path(LLAMA_WRAPPER_PATH).exists():
        return {"success": False, "error": f"❌ Wrapper file not found：{LLAMA_WRAPPER_PATH}"}

    cmd = [
        sys.executable,
        LLAMA_WRAPPER_PATH,
        "--llama-server-url", "http://localhost:8080",
        "--prompt", prompt,
        "--client-id", client_id
    ]

    try:
        print(f"🚀 [WRAPPER] Starting subprocess：{' '.join(cmd)}")
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1
        )

        stdout_lines = []
        feedback = ""
        found_completion = False

        for line in proc.stdout:
            print(f"⚡ [WRAPPER STDOUT] {line.rstrip()}")
            stdout_lines.append(line)
            if "✅ Tool execution completed" in line:
                found_completion = True
            elif found_completion and not feedback:
                feedback = line.strip()
                break

        proc.stdout.close()

        stderr = proc.stderr.read()

        returncode = proc.wait()

        success = returncode == 0 and feedback

        if success:
            print(f"✅ [WRAPPER ASYNC] Execution successful! feedback='{feedback}'")

        return {
            "success": success,
            "feedback": feedback,
            "error": None if success else (stderr.strip() or "Subprocess exception")
        }

    except Exception as e:
        return {"success": False, "error": f"Subprocess call failed：{e}"}


@app.post("/asr-llm-text")
async def asr_llm_text_endpoint(
    file: Optional[UploadFile] = File(None),
    text: Optional[str] = Form(None),
    context: str = Form(default=""),
    client_id: str = Form(default="")
):

    logger.debug(
        "[ASR-EP] Request received | "
        f"file={bool(file)}, text={bool(text)}, "
        f"context={context[:20]!r}, client_id={client_id or '(empty)'}"
    )
    
    # Step 1: ASR or text input
    prompt = None
    generate_payload = {}
    if file and not text:
        audio_bytes = await file.read()
        print(f"✅ [Step 1] Received audio: {len(audio_bytes)} bytes")
        try:
            print("✅ Step 1: Start ASR audio parsing...")
            prompt = (run_asr(audio_bytes, context=context)).strip()
            print(f"✅ Step 1: ASR completed → '{prompt[:50]}...'")
        except Exception as e:
            return {"status": "error", "msg": f"ASR failed：{e}"}
    elif text:
        try:
            if text.strip().startswith('{'):
                parsed_json = json.loads(text)
                
                if "generate_type" in parsed_json:
                    generate_payload = parsed_json
                    prompt = parsed_json.get("prompt", "Default prompt")
                else:
                    prompt = text
            else:
                prompt = text.strip()
        except json.JSONDecodeError:
            prompt = text.strip()
    else:
        return {"status": "error", "msg": "Audio or text required"}

    # Step 2: Async wrapper call
    if generate_payload:
        generate_type = generate_payload.get("generate_type")
        generate_payload["client_id"] = client_id
        print(f"📝 Step 2: Detected generation task type: {generate_type}")

        wrapper_result = await run_generate_wrapper_async(
            client_id=client_id,
            generate_type=generate_type,
            payload=generate_payload
        )
        
        if wrapper_result["success"]:
            feedback = "✅ Generation task submitted"
            print(f"✅ Step 2: Generation service feedback: {feedback}")
        else:
            return {"status": "error", "msg": wrapper_result.get("error", "Generation failed")}
            
        print("✅ Full pipeline completed → Return success.")
        return {"status": "success", "msg": feedback}

    else:
        print("📝 Step 2: Start async LLM wrapper call...")
        wrapper_result = await run_llama_wrapper_async(prompt, client_id=client_id)
        
        if wrapper_result["success"]:
            feedback = wrapper_result.get("feedback", "✅ Task processed")
            print(f"✅ Step 2: LLM feedback: {feedback}")
        else:
            return {"status": "error", "msg": wrapper_result.get("error", "LLM processing failed")}

    # Step 3: Async TTS call
    print("📞 Step 3: Send TTS request asynchronously...")
    try:
        ok = await push_message_ready(text=feedback, client_id=client_id)
    except Exception as e:
        return {"status": "error", "msg": f"TTS send failed：{e}"}

    print("✅ Full pipeline completed → Return success")
    return {"status": "success", "msg": "✅ Voice generated"}


if __name__ == "__main__":
    uvicorn.run("asr_server:app", host="0.0.0.0", port=8601, reload=False)
