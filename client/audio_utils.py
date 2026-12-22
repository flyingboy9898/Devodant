# audio_utils.py used by mplayer_player.py
import subprocess
import json
import asyncio


def _get_audio_duration(file_path: str) -> float:
    """
    Synchronously get audio duration in seconds using ffprobe.
    """
    try:
        result = subprocess.run(
            [
                'ffprobe',
                '-v', 'error',
                '-show_entries', 'format=duration',
                '-of', 'json',
                file_path
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5
        )

        data = json.loads(result.stdout)
        duration = data.get("format", {}).get("duration")

        if duration is not None:
            return float(duration)

        # Fallback: check first audio stream (some formats store duration there)
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "audio":
                d = stream.get("duration")
                if d:
                    return float(d)

        print(f"[audio_utils] ⚠️ WARNING: ffprobe failed to parse duration; fallback to 1.0s")
        return 1.0

    except FileNotFoundError:
        print("[audio_utils] ❌ ffprobe not found. Please install ffmpeg (e.g., sudo apt install ffmpeg)")
        return 1.0
    except subprocess.TimeoutExpired:
        print(f"[audio_utils] ⚠️ ffprobe timed out; fallback to 1.0s")
        return 1.0
    except json.JSONDecodeError as e:
        print(f"[audio_utils] ⚠️ ffprobe output is not valid JSON: {e}")
        return 1.0
    except Exception as e:
        print(f"[audio_utils] ⚠️ Unexpected error while getting duration: {e}")
        return 1.0

# Async version — for optional use when blocking call is undesirable
async def async_get_audio_duration(file_path: str) -> float:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _get_audio_duration, file_path)

