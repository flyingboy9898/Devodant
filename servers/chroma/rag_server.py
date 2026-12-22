#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hybrid Retrieval Server (Chroma + SQLite + BGE-M3)
"""

import os
import sqlite3
import sys
import json
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Optional, Literal, Union

from pinyin_query_module import PinyinQueryModule


# ===== Configuration Section =====
# Change <user> to your path and make sure the full path is correct.
CHROMA_MODEL_NAME = "/home/<user>/model/BAAI--bge-m3"
# Relative path; no modification needed
DB_DIR = "./data"
CHROMA_PATH = os.path.join(DB_DIR, "chroma_db")
SQLITE_PATH = os.path.join(DB_DIR, "kb.db")

pinyin_query = PinyinQueryModule(SQLITE_PATH)

try:
    from transformers import AutoTokenizer, AutoModel
    import torch

    MODEL_NAME = CHROMA_MODEL_NAME
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, trust_remote_code=True)
    model = AutoModel.from_pretrained(MODEL_NAME, trust_remote_code=True)
    if torch.cuda.is_available():
        model = model.cuda()
    model.eval()
    print("✅ BGE-M3 global model loaded (reused by server)")
except Exception as e:
    print(f"⚠️ Failed to load BGE-M3: {e}")
    model = None

import chromadb
from chromadb.utils import embedding_functions

chroma_client = None
chroma_collection = None


def get_chroma_collection():
    global chroma_client, chroma_collection
    if chroma_collection is None:
        try:
            chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
            chroma_collection = chroma_client.get_collection(
                name="knowledge_base",
                embedding_function=None
            )
            print("[Chroma] ✅ Chroma collection ready")
        except Exception as e:
            raise RuntimeError(f"[Chroma] Database not found: {e}")
    return chroma_collection

def get_sqlite_conn():
    if not os.path.exists(SQLITE_PATH):
        raise RuntimeError(f"[Chroma] Database not found: {SQLITE_PATH}")
    return sqlite3.connect(SQLITE_PATH)

def bge_m3_embed(texts: list[str]) -> list[list[float]]:
    
    if not texts:
        return [[]]

    if not model:
        ef = embedding_functions.DefaultEmbeddingFunction()
        return ef(texts)

    inputs = tokenizer(
        texts,
        padding=True,
        truncation=True,
        max_length=8192,
        return_tensors="pt"
    )

    if torch.cuda.is_available():
        inputs = {k: v.cuda() for k, v in inputs.items()}

    with torch.no_grad():
        outputs = model(**inputs)
        last_hidden_state = outputs.last_hidden_state
        attention_mask = inputs['attention_mask']

        mask = attention_mask.unsqueeze(-1).expand(last_hidden_state.size()).float()
        summed = torch.sum(last_hidden_state * mask, dim=1)
        counts = torch.clamp(mask.sum(dim=1), min=1e-9)
        emb = summed / counts
        emb = torch.nn.functional.normalize(emb, p=2, dim=1)

    return emb.cpu().numpy().tolist()


# ========================
# FastAPI Service Definition
# ========================
app = FastAPI(title="Hybrid RAG Server")


from pydantic import BaseModel, Field
from typing import Optional, Literal, Union

class QueryRequest(BaseModel):
    type: Optional[Literal["audio", "video", "photo", "book"]] = Field(
        None, description="Media type"
    )
    sub_type: Optional[Literal[
        "music", "xiangsheng", "jiangtan", "langdu",
        "movie", "tvshow", "variety", "myself", "other",
        "",
    ]] = Field(None, description="Subtype, e.g., music/tvshow")
    
    title: Optional[str] = Field(None, description="Title (supports fuzzy matching)")
    artist: Optional[str] = Field(None, description="Artist/Performer/Author (supports fuzzy matching)")
    author: Optional[str] = Field(None, description="艺术家/主演/作者（支持模糊匹配）")
    era: Optional[str] = Field(None, description="Era, e.g., '1983'")

    query: Optional[str] = Field(None, description="Pure text query (used for Chroma)")
    doc_type: Optional[Literal["paragraph", "item"]] = Field(None, description="Document type (used for Chroma)")

    model_config = {
        "validate_default": True
    }

    def validate_search_input(cls, v):
        type_ = v.get("type")
        sub_type = v.get("sub_type")
        title = v.get("title")
        artist = v.get("artist")
        author = v.get("author")
        query = v.get("query")
        doc_type = v.get("doc_type")

        if type_ in ("photo", "book") and sub_type is None:
            v["sub_type"] = ""

        has_title = bool(title)
        has_artist = bool(artist or author)
        has_query = bool(query and doc_type)

        if type_ and (has_title or has_artist):
            return v
        if has_query:
            return v

        raise ValueError("Needs type + (title or artist/author)，or query + doc_type")

@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "service": "Chroma+bge-m3",
        "version": "1.0.0",
        "port": 8603
    }

@app.post("/search")
async def search(request: QueryRequest):
    is_media_search = bool(
        request.type 
        and (
            request.title 
            or request.artist 
            or request.author
        )
    )
    
    if is_media_search:
        return await _sqlite_search(request)
    
    if request.query and request.doc_type:
        return await _chroma_search(
            keyword=request.query,
            doc_type=request.doc_type
        )

    raise HTTPException(
        status_code=400,
        detail=(
            "Invalid request. "
            "For media search, provide type and title; "
            "or provide query + doc_type for Chroma retrieval."
        )
    )

async def _chroma_search(keyword: str, doc_type: str):
    """Chroma vector search (reuses bge_m3_embed + get_collection)"""
    try:
        collection = get_chroma_collection()
        query_emb = bge_m3_embed([keyword])[0]
        if not query_emb:
            return JSONResponse(content={"result": "Embedding generation failed. Please check the model."})

        results = collection.query(
            where={"doc_type": doc_type},
            query_embeddings=[query_emb],
            n_results=5,
            include=['documents', 'metadatas']
        )

        docs = results.get('documents', [[]])[0]
        metas = results.get('metadatas', [[]])[0]
        ids = results.get('ids', [[]])[0]

        items = [
            {"id": rid, "doc": doc, "meta": meta or {}}
            for rid, doc, meta in zip(ids, docs, metas)
        ]

        return {"source": "chroma", "keyword": keyword, "results": items}
    except Exception as e:
        return JSONResponse(content={"error": f"Chroma Chroma search failed: {e}", "query": keyword}, status_code=500)


async def _sqlite_search(request: QueryRequest):
    """SQLite LIKE fuzzy search (supports structured parameters)"""
    data = get_clean_params(request)

    media_type = data.get("type")
    sub_type = data.get("sub_type")

    type_map = {
        "audio": ["music", "xiangsheng", "jiangtan", "langdu"],
        "video": ["movie", "tvshow", "variety", "myself", "other"],
        "photo": [""],
        "book": [""]
    }
    if media_type not in type_map:
        raise ValueError(f"Unsupported type: {media_type}")
    
    if media_type in ["photo", "book"]:
        sub_type = ""
    elif sub_type not in type_map[media_type]:
        raise ValueError(f"Unsupported sub_type '{sub_type}' for type '{media_type}'")

    if media_type == "photo":
        table_name = "photo"
    elif media_type == "book":
        table_name = "book"
    else:
        table_name = sub_type

    if media_type == "photo" and data.get("title") == "":
        title = "照片"
    else:
        title = data.get("title")
    artist = data.get("artist")
    era = data.get("era")

    conditions = []
    values = []

    if media_type == "book":
        if title:
            conditions.append("title LIKE ?")
            values.append(f"%{title}%")
        if author := data.get("author"):
            conditions.append("author = ?")
            values.append(author)
            
    elif media_type in ["audio", "video", "photo"]:
        if title:
            conditions.append("title LIKE ?")
            values.append(f"%{title}%")
        
        if media_type != "photo" and artist:
            conditions.append("artist LIKE ?")
            values.append(f"%{artist}%")
        
        if (media_type in ["video", "photo"]) and era:
            conditions.append("era = ?")
            values.append(era)
    else:
        raise ValueError(f"Unknown media_type: {media_type}")

    sql = f"SELECT path FROM {table_name}"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += ";"

    try:
        conn = get_sqlite_conn()
        cursor = conn.cursor()
        cursor.execute(sql, values)
        result_wenzi = [row[0] for row in cursor.fetchall()]
        if len(result_wenzi) > 0:
            return result_wenzi
        else:
            result_pinyin = pinyin_query.search(data, table_name, limit=100)
            return result_pinyin
    finally:
        conn.close()
        
def get_clean_params(request: QueryRequest) -> dict:
    params = request.model_dump(exclude_none=True)
    return {k: v for k, v in params.items() if v != ""}


if __name__ == "__main__":
    print("🚀 Starting hybrid retrieval server...")
    print(f"  - Chroma path: {CHROMA_PATH}")
    print(f"  - SQLite path: {SQLITE_PATH}")
    print("  - Port: 8603")

    if not os.path.exists(SQLITE_PATH):
        print(f"❌ Warning: SQLite database missing: {SQLITE_PATH} (Please run init_db.py first)")
    if not os.path.exists(CHROMA_PATH):
        print(f"❌ Warning: Chroma vector database missing: {CHROMA_PATH} (Please run init_db.py + batch_insert first)")

    uvicorn.run(app, host="0.0.0.0", port=8603)

