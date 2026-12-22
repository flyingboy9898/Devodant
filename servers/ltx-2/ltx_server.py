# ltx_server.py
import asyncio
import argparse
import os
import sys
import time
import uuid
import shlex
import httpx
import uvicorn
import subprocess
import logging
from pathlib import Path
from typing import Optional
from pydantic import BaseModel
from fastapi import FastAPI, BackgroundTasks, Request

app_ltx = FastAPI(title="LTX-2 Service")
logger = logging.getLogger("ltx_server")

# ===== Configuration Section =====
# Change <user> to your path and make sure the full path is correct.
LTX_PROJECT_ROOT = Path("/home/<user>/LTX-2")
LTX_MODEL_PATH = "/home/<user>/LTX-2/model/ltx-2.3_distil_bf16.safetensors"
LTX_OUTPUT_DIR = "/home/<user>/Qwen3-TTS/server/tts_files/ltx_videos"
TEXT_ENCODER_PATH = "/home/<user>/model/Gemma-3-12B-It-V2/"
VIDEO_VAE_PATH = "/home/<user>/LTX-2/model/vae/ltx23_video_vae_bf16.safetensors"
AUDIO_VAE_PATH = "/home/<user>/LTX-2/model/vae/ltx23_audio_vae_bf16.safetensors"
SPATIAL_UPSAMPLER_PATH = "/home/<user>/LTX-2/model/latent_upscale_models/ltx-2.3-spatial-upscaler-x2-1.1.safetensors"

TTS_HTTP_URL = "http://localhost:8602/tts/media-pushed" 

os.makedirs(LTX_OUTPUT_DIR, exist_ok=True)

class VideoGenerateRequest(BaseModel):
    prompt: str
    client_id: str
    width: int = 1024
    height: int = 1024
    num_frames: int = 121
    seed: int = 42


def run_ltx_cli_command(args: dict, client_id: str) -> Optional[str]:
    """
    Execute CLI command to generate video, parse progress in real-time and send notifications (synchronous blocking execution)
    """
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--num-frames", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--prompt", type=str)
    
    cmd = [
        "uv", "run", "python", "-m", "ltx_pipelines.distilled",
        "--transformer-path", LTX_MODEL_PATH,
        "--text-encoder-path", TEXT_ENCODER_PATH,
        "--video-vae-path", VIDEO_VAE_PATH,
        "--audio-vae-path", AUDIO_VAE_PATH,
        "--spatial-upsampler-path", SPATIAL_UPSAMPLER_PATH,
    ]

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    uuid_suffix = uuid.uuid4().hex[:8]
    filename = f"{timestamp}_{uuid_suffix}.mp4"
    output_path = os.path.join(LTX_OUTPUT_DIR, filename)
    cmd.extend(["--output-path", output_path])

    w = args.get("width", 1024)
    h = args.get("height", 1024)
    nf = args.get("num_frames", 121)
    s = args.get("seed", 42)
    p = args.get("prompt", "")
    
    try:
        w = int(w)
        h = int(h)
        nf = int(nf)
        s = int(s)
    except (ValueError, TypeError) as e:
        raise ValueError(f"Invalid integer parameters: {e}")
    
    if not p:
        raise ValueError("Prompt is required for video generation.")

    cmd.extend(["--width", str(w)])
    cmd.extend(["--height", str(h)])
    cmd.extend(["--num-frames", str(nf)])
    cmd.extend(["--seed", str(s)])
    cmd.extend(["--prompt", shlex.quote(p)])
    
    logger.info(f"🎬 Executing LTX generation for client {client_id}")
    
    # Global progress phase mapping
    PROGRESS_PHASES = {
        "0": "→ Starting video generation...",
        "20": "⏳ Initializing model loading...",
        "33": "🔄 Denoising (keyframe extraction) in progress...",
        "75": "🎨 Rendering detail enhancement...",
        "80": "🔊 Audio synchronization...",
        "90": "🎬 Encoding generated video file...",
        "99": "✅ Generation complete! Auto-playing...",
    }

    denoising_count = 0
    current_pct = 0
    current_phase = "INITIALIZING"
    last_sent_pct = -1
    denoising_in_progress = False
    loader_phase_done = False
    
    try:
        process = subprocess.Popen(
            cmd,
            cwd=LTX_PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, 
            text=True,
            bufsize=1, 
            encoding='utf-8',
            errors='ignore'
        )
        
        while True:
            line = process.stdout.readline()
            if not line and process.poll() is not None:
                break
            
            if line:
                clean_line = line.strip().upper()
                old_pct = current_pct

                if any(kw in clean_line for kw in ["VIDEO SAVED"]):
                    current_pct = 99
                elif any(kw in clean_line for kw in ["AUDIO_DECODER"]):
                    current_pct = 90
                elif any(kw in clean_line for kw in ["VIDEO_DECODER"]):
                    current_pct = 80
                elif any(kw in clean_line for kw in ["UPSAMPLER"]):
                    current_pct = 75
                elif any(kw in clean_line for kw in ["VAE_DECODE", "VAE_ENCODE"]):
                    current_pct = 70
                elif any(kw in clean_line for kw in ["RUNNING DENOISING LOOP"]):
                    if not denoising_in_progress:
                        current_pct = min(30 + (denoising_count + 1) * 3, 89)
                        denoising_count += 1
                        denoising_in_progress = True
                elif any(kw in clean_line for kw in ["BUILDING TRANSFORMER", "SFT_LOADER", "PLANNER", "PROMPT_ENCODER"]):
                    matched_kw = next(kw for kw in ["BUILDING TRANSFORMER", "SFT_LOADER", "PLANNER", "PROMPT_ENCODER"] if kw in clean_line)
                    if not loader_phase_done:
                        current_pct = 20
                        loader_phase_done = True
                        print(f"✅ Matched progress 20% (keyword: {matched_kw})")
                        denoising_in_progress = False

                if current_pct != old_pct:
                    print(f"Progress {current_pct}%")
                    text = None
                    for k,v in PROGRESS_PHASES.items():
                        if str(current_pct) == k:
                            text = v
                            break

                    if text:
                        print(f"[ltx_server] Sending generation stage message：",text)
                        success = send_progress_to_tts(
                            text=text,
                            client_id=client_id,
                            source="ltx_server",
                            filename=""
                        )
                        if success:
                            logger.debug(f"✅ Sent progress {current_pct}% to client {client_id}")
                            last_sent_pct = current_pct
                        else:
                            logger.warning(f"⚠️ Failed to send progress {current_pct}% to client {client_id}")

            if process.poll() is None:
                time.sleep(0.1)

        if process.returncode != 0:
            logger.error(f"LTX CLI Error: exited with code {process.returncode}")
            send_progress_to_tts(
                text="error",
                client_id=client_id,
                source="ltx_server",
                filename=""
            )
            return None
            
        if not os.path.exists(output_path):
            logger.error(f"Output file not found: {output_path}")
            return None
        
        logger.info(f"🎬 Video generated successfully: {filename} for {client_id}")
        return filename
        
    except Exception as e:
        logger.exception(f"LTX CLI Exception: {e}")
        try:
            send_progress_to_tts(
                text="error",
                client_id=client_id,
                source="ltx_server",
                filename=""
            )
        except:
            pass
        return None

def _do_generate_and_notify_sync(req: VideoGenerateRequest):
    send_progress_to_tts(
        text="→ Starting generation task...",
        client_id=req.client_id,
        source="ltx_server",
        filename=""
    )
    
    args = {
        "width": req.width,
        "height": req.height,
        "num_frames": req.num_frames,
        "seed": req.seed,
        "prompt": req.prompt
    }
    
    filename = run_ltx_cli_command(args, req.client_id)

    if filename:
        send_progress_to_tts(text="100", client_id=req.client_id, source="ltx_server", filename=filename)
    else:
        send_progress_to_tts(text="error", client_id=req.client_id, source="ltx_server", filename="")

def send_progress_to_tts(
    text: str, 
    client_id: str, 
    source: str, 
    filename: str
) -> bool:
    
    success = False
    
    payload = {
        "text": text,
        "client_id": client_id,
        "source": source,
        "filename": filename
    }
        
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(TTS_HTTP_URL, json=payload)
            if resp.status_code >= 200 and resp.status_code < 300:

                try:
                    resp.raise_for_status() 
                    logger.info(f"Sync TTS request succeeded for {text}")
                    success = True
                except httpx.HTTPStatusError as e:
                    logger.warning(f"Sync TTS request failed (HTTP Error): {e}")
                    raise
                except Exception as e:
                    logger.warning(f"Sync TTS request failed (Parse Error): {e}")
                    return False
            else:
                logger.warning(f"Sync TTS request failed: Invalid status code {resp.status_code}. Response: {resp.text}")
                
    except httpx.TimeoutException:
        logger.error(f"Sync TTS request timed out after 5.0s: {text}")
        return False
    except Exception as e:
        logger.warning(f"Sync TTS request failed: {e}")
        return False

    return success

@app_ltx.get("/health", tags=["Health Check"])
async def health_check(request: Request):

    status = {
        "status": "healthy",
        "service": "ltx2-video-generation",
        "timestamp": asyncio.get_event_loop().time(),
        "checks": {}
    }

    return status

@app_ltx.post("/generate")
async def generate_video(req: VideoGenerateRequest, background_tasks: BackgroundTasks):
    """
    LTX-2 generation endpoint
    """
    logger.info(f"🎬 Received generation request for client {req.client_id}")
    
    # Wrap synchronous logic in background task
    background_tasks.add_task(_do_generate_and_notify_sync, req)
    
    return {"status": "processing", "msg": "Video generation started", "client_id": req.client_id}


if __name__ == "__main__":
    PORT = 8605 
    
    print(f"🚀 Starting LTX-2 Service on port {PORT}...")
    
    uvicorn.run(
        "ltx_server:app_ltx",
        host="0.0.0.0",
        port=PORT,
        log_level="info"
    )
