#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
reminders-persistent.py - Persistent reminder service (managed by systemd)
-- Supports one-time reminders (ISO second-precision timestamp)
-- Supports cron-style recurring reminders (e.g., monthly payment on 1st)
-- No CLI operations: server-only, loads tasks from DB only
"""

import sys
import stat
import logging
import sqlite3
import requests
from pathlib import Path
from datetime import datetime, timezone
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.cron import CronTrigger


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

TTS_HTTP_URL = "http://localhost:8602/tts/message"
DB_PATH = Path('reminders.db')

def _send_to_tts(message: str, client_id: str) -> bool:
    """
    发送消息到 TTS HTTP 服务
    """
    try:
        # Construct JSON Payload as required by server
        payload = {"text": message, "client_id": client_id, "source": "reminders"}
        
        response = requests.post(
            TTS_HTTP_URL,
            json=payload,
            timeout=10.0
        )
        
        if response.status_code == 200:
            logger.info(f"✅ TTS HTTP request success for: '{message}'")
            return True
        else:
            logger.error(f"❌ TTS HTTP request failed: {response.status_code} - {response.text}")
            return False

    except requests.exceptions.ConnectionError as e:
        logger.error(f"Failed to connect to TTS service ({TTS_HTTP_URL}): {e}")
        return False
    except requests.exceptions.Timeout as e:
        logger.error(f"TTS service timeout: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error while sending TTS: {e}")
        return False

def delete_reminder(db_path: Path, message: str, run_at: str) -> bool:
    """
    Precisely delete one-time reminder using (message, run_at) as composite key
    """
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM reminders 
            WHERE message = ? 
            AND run_at = ? 
            AND repeat_type IS NULL
        """, (message, run_at))
        
        deleted = cursor.rowcount
        conn.commit()
        conn.close()
        
        if deleted > 0:
            logger.info(f"🗑️ Deleted reminder: '{message[:30]}...' at {run_at}")
            return True
        else:
            logger.warning(f"⚠️ Reminder not found for deletion: '{message}' @ {run_at}")
            return False
    except Exception as e:
        logger.error(f"❌ Failed to delete reminder: {e}")
        return False

def show_reminder(message: str, run_at: str, is_cron: bool, client_id: str) -> None:
    """
    Synchronous wrapper for APScheduler invocation
    """
    logger.info(f"🔔 Reminder triggered: {message}")
    success = _send_to_tts(message, client_id)
    
    if not is_cron:
        delete_reminder(DB_PATH, message, run_at)
    else:
        logger.debug("Cron task: keeping record for next trigger.")
        
    if not success:
        logger.error("❌ Failed to trigger TTS reminder")

def init_db(db_path: Path = DB_PATH):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT,              -- ISO string for one-time; NULL for recurring
            message TEXT NOT NULL,
            repeat_type TEXT,         -- e.g., 'cron'; NULL for one-time
            repeat_spec TEXT,         -- e.g., '0 0 1 * *'
            client_id TEXT NOT NULL
        )
    """)
    
    conn.commit()
    conn.close()
    db_path.chmod(stat.S_IRUSR | stat.S_IWUSR)

def load_from_db(db_path: Path = DB_PATH):
    """Load all tasks"""
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    now_utc = datetime.now(timezone.utc).isoformat()
    query = """
        SELECT run_at, message, repeat_type, repeat_spec, client_id 
        FROM reminders 
        WHERE 
            (repeat_type = 'cron' AND repeat_spec IS NOT NULL)
            OR 
            (repeat_type IS NULL AND run_at >= ?)
        ORDER BY run_at
    """
    cursor.execute(query, (now_utc,))
    rows = cursor.fetchall()
    conn.close()
    return rows

def create_job(scheduler, run_at: str, message: str, repeat_type=None, repeat_spec=None, client_id=None):
    """Create job: one-time (run_at) or recurring (cron)"""
    try:
        if repeat_type == 'cron' and repeat_spec:
            job_id = f"rem_cron_{repeat_spec.replace(' ', '_').replace('*', 'ALL')}"
            trigger = CronTrigger.from_crontab(repeat_spec)
            scheduler.add_job(
                show_reminder, trigger,
                args=[message, run_at, True, client_id], id=job_id,
                replace_existing=True,
                misfire_grace_time=None
            )
            print(f"✅ Cron job added: {repeat_spec} → {message}")
        elif run_at is not None:
            dt = datetime.fromisoformat(run_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            job_id = f"rem_{run_at.replace(':', '_').replace('-', '_').replace('+', '_')}"
            scheduler.add_job(
                show_reminder, DateTrigger(run_date=dt),
                args=[message, run_at, False, client_id],
                id=job_id,
                replace_existing=True,
                misfire_grace_time=None
            )
            print(f"✅ Job added: {run_at} → {message}")
        else:
            print("[WARN] Skipping reminder: both run_at and repeat_spec are NULL")
    except Exception as e:
        sys.stderr.write(f"[WARN] Add job failed: {e}\n")

def main():
    
    scheduler = BlockingScheduler()
    
    for run_at, msg, repeat_type, repeat_spec, client_id in load_from_db():
        create_job(scheduler, run_at, msg, repeat_type, repeat_spec, client_id)

    print("✅ Persistent reminders service started (with GUI & cron support)")

    scheduler.start()

if __name__ == "__main__":
    main()
