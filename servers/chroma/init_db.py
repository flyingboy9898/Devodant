#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Initialize Chroma + SQLite Hybrid Vector Retrieval System
Usage:
    python init_db.py [--reset]
"""

import argparse
import sqlite3
import os
import shutil
import time
from chromadb import PersistentClient, Settings

DB_DIR = "./data"
CHROMA_PATH = os.path.join(DB_DIR, "chroma_db")
SQLITE_PATH = os.path.join(DB_DIR, "kb.db")

def setup_sqlite(reset: bool = False):
    os.makedirs(DB_DIR, exist_ok=True)

    if reset and os.path.exists(SQLITE_PATH):
        os.remove(SQLITE_PATH)
        print(f"[SQLite] Old database deleted: {SQLITE_PATH}")

    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS personal_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_name TEXT NOT NULL,
            category TEXT NOT NULL,
            location TEXT,
            description TEXT,
            chroma_doc_id TEXT UNIQUE,
            pinyin TEXT
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            author TEXT,
            chapter_no TEXT,
            paragraph_no INTEGER,
            section_id TEXT,
            paragraph_range TEXT,
            content TEXT NOT NULL,
            embedding_ref TEXT UNIQUE
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS music (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            artist TEXT,
            path TEXT NOT NULL,
            pinyin TEXT
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS movie (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            artist TEXT,
            era TEXT,
            path TEXT NOT NULL,
            pinyin TEXT
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS photo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            era TEXT,
            path TEXT NOT NULL,
            pinyin TEXT
        );
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_input TEXT NOT NULL,
            event_time TEXT,
            status TEXT DEFAULT 'pending' CHECK(status IN ('pending', 'completed', 'expired')),
            embedding_ref TEXT UNIQUE
        );
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_items_category ON personal_items(category);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_items_name ON personal_items(item_name);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_ref ON books(embedding_ref);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reminders_time ON reminders(event_time);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reminders_status ON reminders(status);")

    conn.commit()
    conn.close()
    print(f"[SQLite] Database initialized (matching running system): {SQLITE_PATH}")

def setup_chroma(reset: bool = False):
    if reset:
        if os.path.exists(CHROMA_PATH):
            shutil.rmtree(CHROMA_PATH)
            print(f"[Chroma] Old vector database deleted: {CHROMA_PATH}")

    os.makedirs(os.path.dirname(CHROMA_PATH), exist_ok=True)

    client = PersistentClient(
        path=CHROMA_PATH,
        settings=Settings(anonymized_telemetry=False)
    )

    try:
        if reset:
            try:
                client.delete_collection("knowledge_base")
            except Exception:
                pass
            collection = client.create_collection(
                name="knowledge_base",
                metadata={"hnsw:space": "cosine"}
            )
            print("[Chroma] Collection 'knowledge_base' reset and rebuilt")
        else:
            collection = client.get_or_create_collection(
                name="knowledge_base",
                metadata={"hnsw:space": "cosine"}
            )
            print("[Chroma] Collection 'knowledge_base' exists or created")
    except Exception as e:
        time.sleep(0.3)
        collection = client.get_or_create_collection(
            name="knowledge_base",
            metadata={"hnsw:space": "cosine"}
        )

    print(f"[Chroma] Vector database path: {CHROMA_PATH}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize Chroma + SQLite vector retrieval system")
    parser.add_argument("--reset", action="store_true", help="Clear existing data and reinitialize")
    args = parser.parse_args()

    setup_sqlite(reset=args.reset)
    setup_chroma(reset=args.reset)
    print("\n✅ Initialization complete! Ready for bulk data import.")
