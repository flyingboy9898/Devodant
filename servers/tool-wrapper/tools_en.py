# tools.py

import sqlite3
import subprocess
import requests
import logging
import json
import sys
from fastapi import FastAPI
from typing import Dict, Any, Union
from contextlib import asynccontextmanager

from datetime import datetime
from tts_notifier.tts_notifier import (
    init_tts_client,
    close_tts_client,
    push_message_ready
)

# ===== Configuration Section =====
# Change <user> to your path and make sure the full path is correct.
REMINDERS_DB = "/home/<user>/chroma-env/chroma/reminders/reminders.db"
SERVICE_NAME = "reminders-persistent.service"
TTS_HTTP_URL = "http://localhost:8602/tts/message"
logger = logging.getLogger(__name__)


# ===== Initialize TTS media notification client (must be after model loading, before startup) =====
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

app = FastAPI(lifespan=lifespan)

def schedule_remind(run_at: str, message: str, repeat_type: str | None, repeat_spec: str | None, client_id) -> dict:
    """Add a reminder (write to DB + restart service)"""
    print(f"[TOOLS] Start executing scheduled reminder task...")
    print(run_at, message, repeat_type, repeat_spec)
    try:
        conn = sqlite3.connect(REMINDERS_DB)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT, message TEXT NOT NULL,
                repeat_type TEXT DEFAULT NULL,
                repeat_spec TEXT DEFAULT NULL,
                client_id
            )
        ''')
        
        if repeat_type == 'cron' and repeat_spec:
            cursor.execute(
                'INSERT INTO reminders (run_at, message, repeat_type, repeat_spec, client_id) VALUES (?, ?, ?, ?, ?)',
                (None, message, repeat_type, repeat_spec, client_id)
            )
        else:
            cursor.execute('INSERT INTO reminders (run_at, message, client_id) VALUES (?, ?, ?)', (run_at, message, client_id))
        
        conn.commit()
        conn.close()
        print("Data inserted successfully.")

        result = subprocess.run(
            ["systemctl", "--user", "restart", SERVICE_NAME],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            return {"error": f"Service restart failed: {result.stderr.strip()}"}
        
        return_message = message + " has been set."
        return {
            "status": "success",
            "message": return_message,
            "type": "Recurring reminder (cron)" if repeat_type else "One-time reminder",
            "cron": repeat_spec if repeat_type else None
        }

    except Exception as e:
        return {"error": str(e)}

def query_book_content(query: str, doc_type: str) -> list:
    """
    ✅ Retrieve book-related content
    """
    print(f"[TOOLS] Start executing book content query task...")
    response = requests.post(
        "http://localhost:8603/search",
        json={"query": query, "doc_type": "paragraph"},
        timeout=10
    )

    response.raise_for_status() 

    data = response.json()
    print("Query results:", data)
    results_list = data.get("results", [])

    return results_list

def search_media(params: Dict[str, Any]) -> list:
    """Search local media"""
    print(f"[TOOLS] Start executing media search task...")
    if not isinstance(params, dict) or not params:
        print("⚠️ search_media received empty parameters, returning empty result")
        return []
    
    try:
        # Directly pass the entire params dict to the backend (it expects this)
        resp = requests.post(
            "http://localhost:8603/search",
            json=params,
            timeout=10
        )
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.RequestException as e:
        print(f"❌ Backend service request failed: {e}")
        return []
    except Exception as e:
        print(f"❌ search_media processing exception: {e}")
        return []

def search_item_location(query: str, doc_type: str = "item") -> list:
    """Item location retrieval"""
    print(f"[TOOLS] Start executing item location query task...")
    response = requests.post(
        "http://localhost:8603/search",
        json={"query": query, "doc_type": "item"},
        timeout=10
    )
    response.raise_for_status() 

    data = response.json()
    print("Query results:", data)
    results_list = data.get("results", [])

    return results_list
