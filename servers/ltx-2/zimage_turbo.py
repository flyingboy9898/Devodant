# zimage_turbo.py
import os
import time
import uuid
import logging
import httpx
import torch
from diffusers import ZImagePipeline

logger = logging.getLogger("zimage_server")


# ===== Configuration Section =====
# Change <user> to your path and make sure the full path is correct.
ZIMAGE_MODE_DIR = "/home/<user>/model/Tongyi-MAI--Z-Image-Turbo/"
ZIMAGE_OUTPUT_DIR = "/home/<user>/Qwen3-TTS/server/tts_files/zimage_pics/"

TTS_HTTP_URL = "http://localhost:8602/tts/media-pushed" 

class ZImageTurboGenerator:
    def __init__(self, model_path: str = ZIMAGE_MODE_DIR, device: str = "cuda"):

        self.pipe = ZImagePipeline.from_pretrained(
            model_path,
            torch_dtype=torch.bfloat16,
            low_cpu_mem_usage=False,
        ).to(device)

        # Compile Transformer to improve inference speed (only supports PyTorch 2.0+)
        #try:
            #self.pipe.transformer.compile()
        #except Exception as e:
            #print(f"[!] Transformer compilation failed: {e}. Skipping compilation.")

    def generate(
        self,
        prompt: str,
        client_id: str,
        height: int = 1024,
        width: int = 1024,
        num_inference_steps: int = 9,
        guidance_scale: float = 0.0,
        seed: int = 42,
    ):
        try:
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            uuid_suffix = uuid.uuid4().hex[:8]
            filename = f"{timestamp}_{uuid_suffix}.png"
            output_path = os.path.join(ZIMAGE_OUTPUT_DIR, filename)
            
            generator = torch.Generator(device="cuda").manual_seed(seed)
            
            success = send_progress_to_tts(
                            text="→ Starting image generation...",
                            client_id=client_id,
                            source="zimage_server",
                            filename=""
                        )
            
            image = self.pipe(
                prompt=prompt,
                height=height,
                width=width,
                num_inference_steps=num_inference_steps,
                guidance_scale=guidance_scale,
                generator=generator,
            ).images[0]
            
            success = send_progress_to_tts(
                            text="✅ Generation completed! Auto-previewing...",
                            client_id=client_id,
                            source="zimage_server",
                            filename=""
                        )
            
            image.save(output_path)
            
            success = send_progress_to_tts(
                            text="100",
                            client_id=client_id,
                            source="zimage_server",
                            filename=os.path.basename(output_path)
                        )
            
            print(f"✅ Image saved to: {output_path}")
            return image
        except Exception as e:
            print(f"[zimage_server] ❌ Error: generation failed: {e}")
            success = send_progress_to_tts(
                            text="error",
                            client_id=client_id,
                            source="zimage_server",
                            filename=""
                        )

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
