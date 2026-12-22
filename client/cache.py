# cache.py —— In-memory cache version (high performance)
import json
import threading
import logging
import os
import atexit

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

CACHE_FILE = os.path.expanduser("~/.cache/tts_read_pos.json")

_CACHE_DATA = {}
_lock = threading.Lock()


def _load_cache():
    """Internal method: Load cache from disk into memory"""
    global _CACHE_DATA
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                _CACHE_DATA.update(data)
        except (json.JSONDecodeError, Exception) as e:
            logger.warning(f"[CACHE] Load failed, using empty cache: {e}")
            _CACHE_DATA = {}
    else:
        _CACHE_DATA = {}


def _save_cache_to_disk():
    """Internal method: Write memory data back to disk"""
    global _CACHE_DATA
    try:
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(_CACHE_DATA, f, ensure_ascii=False)
    except Exception as e:
        logger.error(f"[CACHE] Write failed: {e}")


def load_cache_pos(md5_code: str) -> int:
    """
    ✅ Read position (read from memory, extremely fast)
    """
    if not md5_code:
        return 0
    return int(_CACHE_DATA.get(md5_code, 0))


def save_cache_pos(md5_code: str, pos: int):
    """
    ✅ Save position (only modifies memory, no disk I/O)
    """
    if not md5_code:
        return
    _CACHE_DATA[md5_code] = int(pos)


def flush_cache():
    """
    ✅ Force persist memory data to disk
    Recommended to call before program exit or after critical operations
    """
    with _lock:
        _save_cache_to_disk()


def clear_cache_for_md5(md5_code: str):
    """
    ✅ Clear cache for a specific MD5 (only modifies memory)
    """
    if md5_code in _CACHE_DATA:
        del _CACHE_DATA[md5_code]


_load_cache()

# 🚀 Register exit callback to ensure data is not lost
atexit.register(flush_cache)
