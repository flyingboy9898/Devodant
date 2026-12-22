# tools.py
# This script is primarily designed for Chinese; for the English version, please refer to tools_en.py.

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


# ===== 初始化 TTS 媒体通知客户端（必须在模型加载后、启动前）=====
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

def schedule_remind(run_at: str, message: str, repeat_type: str | None, repeat_spec: str | None, client_id: str) -> dict:
    """添加提醒（写库 + 重启服务）"""
    print(f"[TOOLS] 开始执行到时提醒任务...")
    print(run_at,message,repeat_type,repeat_spec)
    try:
        conn = sqlite3.connect(REMINDERS_DB)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT, message TEXT NOT NULL,
                repeat_type TEXT DEFAULT NULL,
                repeat_spec TEXT DEFAULT NULL,
                client_id TEXT NOT NULL
            )
        ''')
        
        if repeat_type == 'cron' and repeat_spec:
            cursor.execute(
                'INSERT INTO reminders (run_at, message, repeat_type, repeat_spec, client_id) VALUES (?, ?, ?, ?, ?)',
                (None, message, repeat_type, client_id)
            )
        else:
            cursor.execute('INSERT INTO reminders (run_at, message, client_id) VALUES (?, ?, ?)', (run_at, message, client_id))
        
        conn.commit()
        conn.close()
        print("添加数据成功。")

        result = subprocess.run(
            ["systemctl", "--user", "restart", SERVICE_NAME],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            return {"error": f"Service restart failed: {result.stderr.strip()}"}
        
        return_message = message+"已设置。"
        return {
            "status": "success",
            "message": return_message,
            "type": "周期提醒 (cron)" if repeat_type else "一次性提醒",
            "cron": repeat_spec if repeat_type else None
        }

    except Exception as e:
        return {"error": str(e)}

def query_book_content(query: str, doc_type: str) -> list:
    """
    ✅ 检索书籍相关内容
    """
    print(f"[TOOLS] 开始执行查询书籍内容任务...")
    response = requests.post(
        "http://localhost:8603/search",
        json={"query": query, "doc_type": "paragraph"},
        timeout=10
    )

    response.raise_for_status() 

    data = response.json()
    print("查询结果：",data)
    results_list = data.get("results", [])

    return results_list

def search_media(params: Dict[str, Any]) -> list:
    """搜索本地媒体"""
    print(f"[TOOLS] 开始执行搜索媒体任务...")
    if not isinstance(params, dict) or not params:
        print("⚠️ search_media 收到空参数，返回空结果")
        return []
    
    try:
        # 直接把整个 params 字典透传给后端（它期望的就是这个）
        resp = requests.post(
            "http://localhost:8603/search",
            json=params,
            timeout=10
        )
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.RequestException as e:
        print(f"❌ 请求后端服务失败: {e}")
        return []
    except Exception as e:
        print(f"❌ search_media 处理异常: {e}")
        return []

def search_item_location(query: str, doc_type: str = "item") -> list:
    """物品位置检索"""
    print(f"[TOOLS] 开始执行查询物品位置任务...")
    response = requests.post(
        "http://localhost:8603/search",
        json={"query": query, "doc_type": "item"},
        timeout=10
    )
    response.raise_for_status() 

    data = response.json()
    print("查询结果：",data)
    results_list = data.get("results", [])

    return results_list


