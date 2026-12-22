import os
import sys
import json
import requests
import time
import base64
import re
from pathlib import Path

from config_manager import ConfigManager, ConfigValidationError

config_mgr = ConfigManager()

try:
    config_mgr.validate_required_keys()
except ConfigValidationError as e:
    print("\n" + "=" * 60)
    print(e)
    print("=" * 60)
    sys.exit(1)

server_url = config_mgr.get_server_url()
server_url = server_url.rstrip('/')
SERVER_URL = "http://" + server_url + ":8080/v1/chat/completions" 


def get_sorted_image_files(folder_path):
    """
    Get all image files in the folder and sort them by the number in filename.
    Supports formats like images_0.png, images_1.png, etc.
    """
    allowed_exts = {'.png', '.jpg', '.jpeg', '.bmp', '.tiff'}
    files = []
    
    if not os.path.exists(folder_path):
        print(f"Error: Image folder '{folder_path}' does not exist")
        return []

    for filename in os.listdir(folder_path):
        ext = os.path.splitext(filename)[1].lower()
        if ext in allowed_exts:
            files.append(os.path.join(folder_path, filename))
    # Sort files by extracted number
    def extract_number(fname):
        name = os.path.basename(fname)
        match = re.search(r'(\d+)', name)
        if match:
            return int(match.group(1))
        return 0
    
    files.sort(key=extract_number)
    return files

def encode_image_to_base64(image_path):
    """Encode image to Base64 string"""
    try:
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode('utf-8')
    except Exception as e:
        print(f"[Ocr_llama] ❌ Failed to read image: {image_path}, details: {e}")
        return None

def call_llama_server(base64_image, prompt_text):
    """
    Call llama.cpp API endpoint
    """
    headers = {
        "Content-Type": "application/json",
    }

    payload = {
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{base64_image}"
                        }
                    },
                    {
                        "type": "text",
                        "text": prompt_text
                    }
                ]
            }
        ],
        "temperature": 0.1,
        "max_tokens": 2048,
        "stream": False
    }

    try:
        response = requests.post(SERVER_URL, headers=headers, json=payload, timeout=180)
        response.raise_for_status()
        
        data = response.json()
        
        if "choices" in data and len(data["choices"]) > 0:
            content = data["choices"][0]["message"]["content"]
            return content
        else:
            print(f"[Ocr_llama] API returned no valid content: {data}")
            return None
            
    except requests.exceptions.ConnectionError:
        print(f"[Ocr_llama] Unable to connect to server {SERVER_URL}，Please check if llama-server is running.")
        return None
    except Exception as e:
        print(f"[Ocr_llama] API request failed: {e}")
        return None

def clean_ocr_text(text):
    """
    Clean OCR text by removing page number markers
    """
    if not text:
        return ""
    
    text = text.strip()
    
    # Define common page number regex patterns
    page_patterns = [
        r"^第\d+页\s*$",          # 第1页
        r"^Page\s+\d+\s*$",      # Page 1
        r"^\d+\.\s*$",           # 1.
        r"^\(\d+\)\s*$",         # (1)
        r"^页码[:：]?\s*\d+\s*$", # 页码: 1
        r"^P\d+\s*$",            # P1
    ]
    
    for pattern in page_patterns:
        if re.match(pattern, text):
            return ""
            
    return text

def main(img_path: str, output_path: str) -> bool:
    print("="*50)
    print("Starting OCR processing")
    print(f"Image directory：{img_path}")
    print(f"Output file：{output_path}")
    print(f"Server：  {SERVER_URL}")
    print("="*50)

    image_files = get_sorted_image_files(img_path)
    
    if not image_files:
        print("[Ocr_llama} No image files found. Please check the path: {img_path}")
        return False

    total_images = len(image_files)
    print(f"[Ocr_llama] Found {total_images} images. Processing...")

    prompt = """
    Please recognize the text content in this image.
    Requirements:
    1. Preserve the paragraph structure of the original text.
    2. Ignore page numbers, headers, sidebars, etc. Do not output them.
    3. Output only plain text content. Do not include any explanations, Markdown formatting (e.g., code blocks), or quotes.
    4. Start outputting text directly.
    """

    success_count = 0
    fail_count = 0

    for idx, img_path in enumerate(image_files, 1):
        img_name = os.path.basename(img_path)
        print(f"[{idx}/{total_images}] Processing: {img_name}")

        b64_img = encode_image_to_base64(img_path)
        if not b64_img:
            fail_count += 1
            continue

        ocr_result = call_llama_server(b64_img, prompt)

        if ocr_result:
            clean_text = clean_ocr_text(ocr_result)
            
            if clean_text:
                with open(output_path, "a", encoding="utf-8") as f:
                    f.write(clean_text + "\n\n")
                success_count += 1
                print(f"[Ocr_llama] Completed page {idx}页 (filename: {img_name})")
            else:
                print(f"[Ocr_llama] Content is page number or blank")
                fail_count += 1
        else:
            print(f"[Ocr_llama] No recognition result obtained")
            fail_count += 1

        if idx < total_images:
            time.sleep(0.5)

    print("\n" + "="*50)
    print(f"Processing completed!")
    print(f"Successful: {success_count} images")
    print(f"Failed/skipped: {fail_count} images")
    print(f"Results saved to: {output_path}")
    print("="*50)
    
    return success_count > 0

if __name__ == "__main__":
    main()
