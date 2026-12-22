#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Single item insertion script
Run方式:
    python single_insert_item.py
Behavior:
    1. Prompts interactive input for item parameters (item_name / category / location / description)
    2. Automatically queries the maximum id in personal_items table → generates new_id = max_id + 1
    3. Embeds description → inserts into Chroma + SQLite (does not modify existing data)
    4. Outputs result (success/failure)
Note:
    - ❌ Does not support modification/deletion (write separate scripts for those)
    - ✅ Append-only
    - ✅ Empty values for optional fields are skipped (description is required)
"""

import sqlite3
import os
import sys
import traceback
from typing import Dict, Any

import chromadb
import torch
from transformers import AutoTokenizer, AutoModel
from pypinyin import lazy_pinyin, Style

# ==============================
# Configuration
# ==============================
MODEL_NAME = "/home/<user>/model/BAAI--bge-m3"
DB_DIR = "./data"
CHROMA_PATH = os.path.join(DB_DIR, "chroma_db")
SQLITE_PATH = os.path.join(DB_DIR, "kb.db")
MAX_MODEL_LENGTH = 8192

tokenizer: AutoTokenizer = None
model: AutoModel = None


def load_m3_model():
    """✅ Reuse BGE-M3 model"""
    global tokenizer, model
    if tokenizer is None or model is None:
        tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, trust_remote_code=True)
        model = AutoModel.from_pretrained(MODEL_NAME, trust_remote_code=True)
        if torch.cuda.is_available():
            model = model.cuda()
        model.eval()
        print("[Model] BGE-M3 loaded")
    return tokenizer, model

def bge_m3_embed(text: str) -> list:
    load_m3_model()
    inputs = tokenizer(
        [text],
        padding=True,
        truncation=True,
        max_length=MAX_MODEL_LENGTH,
        return_tensors="pt"
    )
    if torch.cuda.is_available():
        inputs = {k: v.cuda() for k, v in inputs.items()}

    with torch.no_grad():
        outputs = model(**inputs)
        last_hidden = outputs.last_hidden_state
        attention_mask = inputs['attention_mask']
        mask = attention_mask.unsqueeze(-1).expand(last_hidden.size()).float()
        summed = torch.sum(last_hidden * mask, dim=1)
        counts = torch.clamp(mask.sum(dim=1), min=1e-9)
        emb = summed / counts
        emb = torch.nn.functional.normalize(emb, p=2, dim=1)
    return emb.cpu().numpy().tolist()

def setup_sqlite():
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()

    # pinyin 
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS personal_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item_name TEXT NOT NULL,
        pinyin TEXT,
        category TEXT NOT NULL,
        location TEXT,
        description TEXT,
        chroma_doc_id TEXT UNIQUE
    );
    """)
    conn.commit()
    conn.close()


def get_next_item_id() -> int:
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT COALESCE(MAX(id), 0) FROM personal_items")
    result = cursor.fetchone()[0]
    conn.close()
    return result + 1

def setup_chroma() -> chromadb.Collection:
    os.makedirs(os.path.dirname(CHROMA_PATH), exist_ok=True)
    client = chromadb.PersistentClient(
        path=CHROMA_PATH,
        settings=chromadb.Settings(anonymized_telemetry=False)
    )
    collection = client.get_or_create_collection(
        name="knowledge_base",
        metadata={"hnsw:space": "cosine"}
    )
    return collection

def insert_single_item(item: Dict[str, Any], collection, cursor):
    description = item.get("description", "").strip()
    if not description:
        raise ValueError("❌ description must be non-empty (item description cannot be empty)")

    item_id = item["id"]
    doc_id = f"item_{item_id}"

    print(f"[DEBUG] Embedding description: '{description[:50]}...'")

    try:
        embeddings = bge_m3_embed(description)
        if not isinstance(embeddings, list):
            raise TypeError(f"❌ embeddings must be list, got: {type(embeddings)}")
        if len(embeddings) != 1:
            raise ValueError(f"❌ embeddings length must be 1, got: {len(embeddings)} (expected embedding for single document)")
        if not isinstance(embeddings[0], list):
            raise TypeError(f"❌ embeddings[0] must be list, got: {type(embeddings[0])}")

        dim = len(embeddings[0])
        print(f"[DEBUG] embedding valid: 1 document × {dim} dimensions")
    except Exception as e:
        print(f"[ERROR] Embedding failed: {e}")
        raise e

    try:
        collection.add(
            ids=[doc_id],
            embeddings=embeddings,
            documents=[description],
            metadatas=[{
                "item_name": item.get("item_name", ""),
                "category": item.get("category", ""),
                "location": item.get("location", ""),
                "doc_type": "item",
            }]
        )
        print(f"[SUCCESS] Chroma insert successful")
    except Exception as chroma_e:
        print(f"[CHROMA ERROR] Chroma insert failed: {chroma_e}")
        print(f"[CHROMA ERROR] embeddings length: {len(embeddings)}, first dim: {len(embeddings[0]) if embeddings else 0}")
        raise chroma_e from chroma_e

    # ✅ 修改：插入语句增加 pinyin 字段
    cursor.execute("""
        INSERT INTO personal_items 
            (id, item_name, pinyin, category, location, description, chroma_doc_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(chroma_doc_id) DO NOTHING
    """, (
        item_id,
        item.get("item_name", ""),
        item.get("pinyin", ""),      # ✅ 新增
        item.get("category", ""),
        item.get("location", ""),
        description,
        doc_id
    ))

    return doc_id

def main():
    print("=" * 60)
    print("📌 Single Item Insertion (Append-only mode)")
    print("=" * 60)
    print("Note: This script never modifies existing data; only appends new items.\n")

    try:
        # 1️⃣ Initialization (ensure table and Chroma exist)
        setup_sqlite()
        collection = setup_chroma()

        # 2️⃣ Get next item ID
        new_id = get_next_item_id()
        print(f"[ID Generated] Automatically assigned new ID: ID = {new_id}\n")

        # 3️⃣ Interactive input
        print("Please enter item information (press Enter to finish, leave empty to skip optional fields):")

        item_name = input("  • Item name (required): ").strip()
        if not item_name:
            print("❌ Error: item name cannot be empty!")
            sys.exit(1)

        category = input("  • Category (required): ").strip()
        if not category:
            print("❌ Error: category cannot be empty!")
            sys.exit(1)

        location = input("  • Location (optional, leave empty to skip): ").strip() or None
        description = input("  • Description (required, used for vector search): ").strip()
        if not description:
            print("❌ Error: description cannot be empty!")
            sys.exit(1)

        pinyin = " ".join(lazy_pinyin(item_name, style=Style.NORMAL))
        print(f"[DEBUG] Generated pinyin for '{item_name}': '{pinyin}'")

        # 4️⃣ Construct item object
        item = {
            "id": new_id,
            "item_name": item_name,
            "pinyin": pinyin,
            "category": category,
            "location": location,
            "description": description
        }

        # 5️⃣ Execute insertion
        conn = sqlite3.connect(SQLITE_PATH)
        cursor = conn.cursor()
        try:
            doc_id = insert_single_item(item, collection, cursor)
            conn.commit()
            print("\n✅ Insertion successful!")
            print(f"   • Database ID: {new_id}")
            print(f"   • Chroma ID: {doc_id}")
            print(f"   • Item name: {item_name}")
            print(f"   • Pinyin: {pinyin}")
            print(f"   • Category: {category}")
            print(f"   • Location: {location or '(not set)'}")
            print(f"   • Description: {description[:30]}..." if len(description) > 30 else f"   • Description: {description}")
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

        # 6️⃣ Statistics
        conn = sqlite3.connect(SQLITE_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM personal_items")
        total = cursor.fetchone()[0]
        conn.close()

        print(f"\n📊 Current total items: {total}")
        print(f"Chroma collection size: {collection.count()}")
        print("=" * 60)

    except Exception as e:
        print(f"\n❌ Insertion failed: {e}")
        print("\nStack trace:")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
