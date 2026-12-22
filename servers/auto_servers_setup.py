#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auto_servers_setup.py v2.1
Automatically update server paths & add TTS speakers
"""

import os
import re
import shutil
import stat
from pathlib import Path

# ====================== Configuration Constants ======================
QWEN3_TTS_ROOT = Path.home() / "Qwen3-TTS"
VOICES_DIR = QWEN3_TTS_ROOT / "server" / "voices"
VOICE_PRESETS_FILE = QWEN3_TTS_ROOT / "server" / "qwen3_tts_service_base_clone.py"

# List of files whose paths need updating (relative paths start from user's home)
FILES_TO_UPDATE = [
    Path("Qwen3-ASR") / "asr_server.py",
    Path("chroma-env") / "chroma" / "batch_insert_m3.py",
    Path("chroma-env") / "chroma" / "rag_server.py",
    Path("chroma-env") / "chroma" / "reminders" / "reminders-persistent.service",
    Path("LTX-2") / "ltx_server.py",
    Path("LTX-2") / "zimage_turbo.py",
    Path("tool-wrapper") / "llama_server_wrapper.py",
    Path("tool-wrapper") / "tools.py",
    Path("Qwen3-TTS") / "server" / "server_base_clone.py",
    "start_services.sh",  # Note: start_services.sh is in the home directory root
]

RE_USER_PLACEHOLDER = re.compile(r'(?<!\w)/home/<user>(?=/|$)')

PATH_PATTERN = re.compile(r'/home/\w+/\S+')


def replace_in_file(file_path: Path, user: str, check_paths: bool = True):
    """
    Replace /home/<user>/ → /home/{user}/ in-place.
    If check_paths=True, warn if any generated paths don't exist.
    """
    if not file_path.exists():
        print(f"⚠️ File does not exist: {file_path}")
        return

    content = file_path.read_text(encoding='utf-8')
    new_content = RE_USER_PLACEHOLDER.sub(f"/home/{user}/", content)
    
    if check_paths:
        # Extract all newly generated paths and check existence
        found_paths = PATH_PATTERN.findall(new_content)
        # Filter to only paths starting with /home/ + (user or others) + /... (排除纯 /home/xxx 末尾）
        for match in set(found_paths):
            p = Path(match)
            if not p.exists():
                critical_patterns = [
                    "/model/", "/tts_files/", "/LTX-2/", "/chroma-env/", 
                    ".safetensors", ".py", ".service", ".db"
                ]
                if any(pat in match for pat in critical_patterns):
                    print(f"⚠️ WARNING: Path does not exist → {p}")
                else:
                    print(f"ℹ️ Note: Non-critical path does not exist → {p}")

    if new_content != content:
        file_path.write_text(new_content, encoding='utf-8')
        print(f"✅ Updated: {file_path}")
    else:
        print(f"⏭️ No update needed: {file_path}")


def update_start_services_sh(user: str):
    """Special handling for start_services.sh — fix paths + make executable"""
    sh_path = Path.home() / "start_services.sh"
    if not sh_path.exists():
        print(f"⚠️ start_services.sh does not exist, skipping.")
        return

    replace_in_file(sh_path, user)

    # Ensure executable permission
    try:
        st = sh_path.stat()
        os.chmod(sh_path, st.st_mode | stat.S_IXUSR)
        print(f"✅ Set executable permission: {sh_path}")
    except Exception as e:
        print(f"⚠️ Failed to set executable permission: {e}")


def setup_all_paths(user: str):
    """1. Automatic server configuration: batch path replacement"""
    print("\n" + "=" * 50)
    print("🚀 Starting automatic server path configuration...")
    print("=" * 50)

    for rel_path in FILES_TO_UPDATE:
        full_path = Path.home() / rel_path
        if full_path.name == "start_services.sh":
            # Handle start_services.sh separately (may not exist)
            update_start_services_sh(user)
        else:
            replace_in_file(full_path, user)

    print("\n✅ Path configuration completed! Verified files:")
    for f in FILES_TO_UPDATE:
        print(f"  - {f}")


def extract_speaker_names(preset_file: Path) -> list:
    """Extract list of existing speaker names from qwen3_tts_service_base_clone.py"""
    try:
        content = preset_file.read_text(encoding='utf-8')
    except Exception as e:
        print(f"⚠️ Failed to read file: {preset_file}: {e}")
        return []

    # Match keys in VOICE_PRESETS: "Name": { → extract "Name"
    pattern = r'"(\w+)"\s*:\s*\{'
    matches = re.findall(pattern, content)
    return matches


def add_tts_speaker():
    """2. Add TTS speaker (enhanced version)"""
    print("\n" + "=" * 50)
    print("🎤 Add TTS Speaker")
    print("=" * 50)

    # Step 1: Scan existing speakers
    existing_speakers = extract_speaker_names(VOICE_PRESETS_FILE)
    if existing_speakers:
        print(f"📋 Currently configured speakers: {', '.join(existing_speakers)}")
    else:
        print("📋 No speakers configured yet.")

    # Step 2: Input audio path
    ref_audio_path = input("\nPlease enter reference audio path (.wav): ").strip().strip("'\"")
    if not ref_audio_path:
        print("❌ Audio path cannot be empty!")
        return

    ref_audio = Path(ref_audio_path)
    if not ref_audio.exists() or ref_audio.suffix.lower() != '.wav':
        print(f"❌ File does not exist or is not a .wav file: {ref_audio}")
        return

    # Step 3: Input reference text
    ref_text = input("Please enter the text corresponding to the audio (Chinese/English): ").strip()
    if not ref_text:
        print("❌ Text content cannot be empty!")
        return

    # Step 4: Input/generate speaker name (with duplicate check)
    speaker_name = ""
    while not speaker_name or speaker_name in existing_speakers:
        if speaker_name:
            print(f"⚠️ Speaker name '{speaker_name}' already exists, please choose another.")
        # Recommend name based on count
        idx = len(existing_speakers) + 1
        default_name = f"Speaker{idx}"
        user_input = input(f"Enter new speaker name (recommended: {default_name}, letters/digits/underscore only): ").strip()
        if not user_input:
            speaker_name = default_name
        else:
            # Clean invalid characters (keep only [A-Za-z0-9_ ])
            cleaned = re.sub(r'[^A-Za-z0-9_]', '', user_input.replace(" ", "_"))
            if not cleaned:
                print("❌ Name must contain at least one valid character!")
                continue
            speaker_name = cleaned

    # Step 5: Copy audio file
    VOICES_DIR.mkdir(parents=True, exist_ok=True)
    dest_audio = VOICES_DIR / f"{speaker_name}.wav"
    try:
        shutil.copy2(ref_audio, dest_audio)
        print(f"✅ Audio copied to: {dest_audio}")
    except Exception as e:
        print(f"❌ Failed to copy audio: {e}")
        return

    # Step 6: Modify qwen3_tts_service_base_clone.py
    try:
        content = VOICE_PRESETS_FILE.read_text(encoding='utf-8')
    except Exception as e:
        print(f"❌ Failed to read file: {VOICE_PRESETS_FILE}: {e}")
        return

    # Build new entry
    new_entry = f'''    "{speaker_name}": {{
        "ref_audio": "voices/{speaker_name}.wav",
        "ref_text": {repr(ref_text)},
        "x_vector_only_mode": False,
    }},'''

    # Safe replacement: locate VOICE_PRESETS block
    start_marker = 'VOICE_PRESETS: Dict[str, Dict] = {'
    if start_marker not in content:
        print("❌ VOICE_PRESETS definition not found! Please verify file structure hasn't changed.")
        return

    start_idx = content.find(start_marker)
    # Find matching '}' using brace counting
    brace_count = 0
    i = start_idx + len(start_marker)
    end_idx = -1
    for i in range(i, len(content)):
        if content[i] == '{':
            brace_count += 1
        elif content[i] == '}':
            if brace_count == 0:
                end_idx = i + 1
                break
            brace_count -= 1

    if end_idx == -1:
        print("❌ Failed to locate VOICE_PRESETS dictionary closing brace!")
        return

    old_block = content[start_idx:end_idx]

    # Determine if dictionary is empty
    stripped = old_block.strip()
    if stripped.endswith('= {') or stripped == 'VOICE_PRESETS: Dict[str, Dict] = {':
        new_block = 'VOICE_PRESETS: Dict[str, Dict] = {\n' + new_entry + '\n}'
    elif stripped.endswith(','):
        # Existing entries; append new entry
        new_block = old_block[:-1] + '\n' + new_entry + '\n}'
    else:
        # Single entry; add comma
        new_block = old_block[:-1] + ',\n' + new_entry + '\n}'

    new_content = content[:start_idx] + new_block + content[end_idx:]

    try:
        VOICE_PRESETS_FILE.write_text(new_content, encoding='utf-8')
        print(f"\n✅ Successfully added speaker!")
        print(f"   Name: {speaker_name}")
        print(f"   Audio: voices/{speaker_name}.wav")
        print(f"   Text: {ref_text[:60]}{'...' if len(ref_text) > 60 else ''}")
    except Exception as e:
        print(f"❌ Failed to write file: {VOICE_PRESETS_FILE}: {e}")
        print("⚠️ Please manually edit the VOICE_PRESETS dictionary")


def main():
    print("=" * 50)
    print("🤖 Auto Server Setup Tool v2.1")
    print("=" * 50)
    print("1. Automatic server configuration (with path validation)")
    print("2. Add TTS speaker")
    print("0. Exit")
    choice = input("Select operation [0-2]: ").strip()

    if choice == '1':
        user = input("Enter current username (e.g., ubuntu / alice): ").strip()
        if not user:
            print("❌ Username cannot be empty!")
            return
        user = user.strip('/')
        setup_all_paths(user)
    elif choice == '2':
        add_tts_speaker()
    elif choice == '0':
        print("Exited.")
    else:
        print("❌ Invalid option!")

    print("\n" + "=" * 50)
    print("✅ Operation completed!")
    print("=" * 50)


if __name__ == '__main__':
    main()
