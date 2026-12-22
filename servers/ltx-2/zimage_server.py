# zimage_server.py
import asyncio
import sys
import httpx
import uvicorn
from typing import Optional
from pydantic import BaseModel
from fastapi import FastAPI, BackgroundTasks, Request

from zimage_turbo import ZImageTurboGenerator, send_progress_to_tts

app_zimage = FastAPI(title="Z-Image-Turbo Service")

_zimage_generator = None

class ZimageGenerateRequest(BaseModel):
    prompt: str
    client_id: str
    width: int = 1024
    height: int = 1024
    seed: int = 42
    
    
def get_zimage_generator():
    """
    Get the generator instance.
    If not yet created, create and load the model (time-consuming operation).
    If already created, return it directly.
    """
    global _zimage_generator
    
    if _zimage_generator is None:
        print("Loading ZImageTurbo model...")
        try:
            _zimage_generator = ZImageTurboGenerator()
            print("Model loaded successfully.")
        except Exception as e:
            print(f"Failed to load model: {e}")
            _zimage_generator = None
            raise
    
    return _zimage_generator

def run_zimage_generator(req: ZimageGenerateRequest):
    
    prompt = req.prompt
    client_id = req.client_id
    width = req.width
    height = req.height
    seed = req.seed
    
    if prompt == "quit":
        cleanup_zimage_generator()
        return
    
    try:
        success = send_progress_to_tts(
                        text="⏳ Model initialization in progress...",
                        client_id=client_id,
                        source="zimage_server",
                        filename=""
                    )
        
        generator = get_zimage_generator()
        image = generator.generate(
            prompt=prompt,
            client_id=client_id,
            width=width,
            height=height,
            seed=seed
        )
        
    except Exception as e:
        print(f"Zimage Exception: {e}")

def cleanup_zimage_generator():
    """Clear global VRAM (called on window close or app exit)"""
    global _zimage_generator
    if _zimage_generator is not None:
        del _zimage_generator
        _zimage_generator = None
        #torch.cuda.empty_cache()
        print("ZImageTurbo generator cleared from VRAM.")

@app_zimage.get("/health", tags=["Health Check"])
async def health_check(request: Request):
    status = {
        "status": "healthy",
        "service": "zimage-generation",
        "timestamp": asyncio.get_event_loop().time(),
        "checks": {}
    }

    return status

@app_zimage.post("/img_generate")
async def generate_picture(req: ZimageGenerateRequest, background_tasks: BackgroundTasks):
    """
    Z-Image_Turbo generation endpoint
    """
    
    # Wrap synchronous logic with background tasks
    background_tasks.add_task(run_zimage_generator, req)
    
    return {"status": "processing", "msg": "Picture generation started", "client_id": req.client_id}


if __name__ == "__main__":
    PORT = 8606 
    
    print(f"🚀 Starting Z-Image-Turbo Service on port {PORT}...")
    
    uvicorn.run(
        "zimage_server:app_zimage",
        host="0.0.0.0",
        port=PORT,
        log_level="info"
    )
