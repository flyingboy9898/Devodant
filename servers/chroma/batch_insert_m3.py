#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Batch embed .txt files in a specified folder (chunked by paragraph, preserving semantic integrity + prefer longer chunks)
   - chapter_no extracted from filename (e.g., 001.txt → '001')
   - paragraph_no starts from 1 per chapter independently
   - section_id = title + chapter_no + paragraph_no (no separator)
   - content field stores raw text
   - paragraph_range: paragraph range within chapter (e.g., "p01-05")
"""

import os
import re
import sqlite3
import argparse
import hashlib
import shutil
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any

import chromadb
import torch
from transformers import AutoTokenizer, AutoModel

# ==============================
# Configuration (adjustable)
# ==============================
DB_DIR = "./data"
CHROMA_PATH = os.path.join(DB_DIR, "chroma_db")
SQLITE_PATH = os.path.join(DB_DIR, "kb.db")
MODEL_NAME = "/home/<user>/model/BAAI--bge-m3"
MAX_MODEL_LENGTH = 8192  # Maximum supported model length (safe upper bound)
DEFAULT_CHUNK_TOKENS = 256
BOOK_TITLE = ""
BOOK_AUTHOR = ""


# ===== Model loading (global reuse) =====
tokenizer: Optional[AutoTokenizer] = None
model: Optional[AutoModel] = None


def load_m3_model():
    global tokenizer, model
    if tokenizer is None or model is None:
        tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, trust_remote_code=True)
        model = AutoModel.from_pretrained(MODEL_NAME, trust_remote_code=True)
        if torch.cuda.is_available():
            model = model.cuda()
        model.eval()
        print("✅ BGE-M3 model loaded (global reuse)")
    return tokenizer, model


def embed_full_document(text: str) -> List[List[float]]:
    """✅ BGE-M3 embed full single text (requires text length <= MAX_MODEL_LENGTH)"""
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

        # ✅ Officially recommended mean pooling
        mask = attention_mask.unsqueeze(-1).expand(last_hidden.size()).float()
        summed = torch.sum(last_hidden * mask, dim=1)
        counts = torch.clamp(mask.sum(dim=1), min=1e-9)
        emb = summed / counts

        # L2 normalization (required for BGE-M3)
        emb = torch.nn.functional.normalize(emb, p=2, dim=1)

    return emb.cpu().numpy().tolist()


def sanitize_str(s: str) -> str:
    """Sanitize string (keep letters, digits, underscores, hyphens, spaces only)"""
    return re.sub(r'[^\w\- ]', '', s).strip()


def chunk_text_by_tokens(text: str, max_tokens: int = DEFAULT_CHUNK_TOKENS) -> List[Tuple[str, int]]:
    """
    ✅ Minimal chunking logic:
       1. Split text into “complete sentences” — only cut when encountering sentence-ending punctuation AND all quotes/brackets are closed
       2. Merge sentences into a chunk until token count approaches limit (prefer longer over cutting)
       3. If a single sentence is extremely long (rare), fallback to truncating at nearest sentence boundary (never mid-sentence)
    """
    load_m3_model()

    # Step 1: Split by paragraphs (empty lines)
    paragraphs = re.split(r'\n\s*\n', text)

    chunks: List[Tuple[str, int]] = []
    current_chunk = ""
    current_tokens = 0
    start_pos = 0

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        # 🔑 Core: simple regex + state machine to split sentences (cut only at 。！？ when all quotes/brackets closed)
        sentences = _split_into_complete_sentences_simple(para)

        for sent in sentences:
            sent = sent.strip()
            if not sent:
                continue

            sent_tokens = len(tokenizer.tokenize(sent))

            # 🛑 Fallback: single sentence exceeds model limit (very rare)
            if sent_tokens > MAX_MODEL_LENGTH:
                print(f"⚠️ Warning: Single sentence too long ({sent_tokens} tokens > {MAX_MODEL_LENGTH}) → force truncate to nearest full stop")
                try:
                    tokens_enc = tokenizer.encode(sent, max_length=MAX_MODEL_LENGTH, truncation=True)
                    decoded = tokenizer.decode(tokens_enc, skip_special_tokens=True)
                    last_punct_idx = max((i for i, c in enumerate(decoded) if c in "。！？"), default=-1)
                    if last_punct_idx > 0:
                        sent = decoded[:last_punct_idx + 1].strip()
                    else:
                        sent = decoded.strip()
                except Exception:
                    sent = sent[:MAX_MODEL_LENGTH * 4]
                sent_tokens = min(len(tokenizer.tokenize(sent)), MAX_MODEL_LENGTH)

            # Step 2: Should current chunk accept this sentence?
            new_total_tokens = current_tokens + sent_tokens

            # ✅ Rule: Prefer longer chunks — submit only when current chunk is non-empty AND adding this sentence exceeds max_tokens
            if current_chunk and new_total_tokens > max_tokens:
                chunks.append((current_chunk, start_pos))
                current_chunk = ""
                current_tokens = 0
                start_pos += len(current_chunk)

            # Safely append sentence (even if long, only if within max_tokens)
            if current_chunk:
                current_chunk += "\n" + sent
            else:
                current_chunk = sent
                pos = para.find(sent, start_pos)
                start_pos = pos if pos >= 0 else start_pos

            current_tokens = len(tokenizer.tokenize(current_chunk))

    if current_chunk:
        chunks.append((current_chunk, start_pos))

    return chunks


# ===== Core: minimal sentence splitting (cut only at 。！？ when all quotes/brackets closed) =====
def _split_into_complete_sentences_simple(text: str) -> List[str]:
    """
    Minimal logic:
    - Use stacks to track quote and bracket nesting
    - Cut only when encountering sentence-ending punctuation (。！？) AND stacks empty (no unclosed quotes/brackets)
    - Trim trailing punctuation + whitespace/quotes (e.g., ”” after ? → attach to sentence)
    """
    if not text:
        return []

    sentences = []
    i = 0
    n = len(text)

    quote_stack = []
    paren_stack = []

    start = 0

    while i < n:
        c = text[i]

        if c in "“‘\"'":
            quote_stack.append(c)
        elif c in "”’\"'":
            if quote_stack:
                open_c = quote_stack[-1]
                if (open_c == '“' and c == '”') or (open_c == '‘' and c == '’') or \
                   (open_c in '"\'' and open_c == c):
                    quote_stack.pop()

        elif c in "（【［(":
            paren_stack.append(c)
        elif c in "）】］)":
            if paren_stack:
                open_c = paren_stack[-1]
                if (open_c == '（' and c == '）') or \
                   (open_c in '([{' and c in ')]}'):
                    paren_stack.pop()

        elif c in "。！？":
            if not quote_stack and not paren_stack:
                j = i + 1
                while j < n and text[j] in "”’\"'，,;；:： \n\t":
                    j += 1
                sentence = text[start:j].strip()
                if sentence:
                    sentences.append(sentence)
                start = j
                i = j - 1
        i += 1

    if start < n:
        tail = text[start:].strip()
        if tail:
            sentences.append(tail)

    return sentences


def extract_chapter_no(filename: str) -> str:
    """
    Extract chapter_no from filename (e.g., '001.txt' → '001')
    """
    return Path(filename).stem


def write_to_database(
    text: str,
    filename_with_ext: str,
    book_title: str,
    book_author: str,
    collection: Any,
    cursor: sqlite3.Cursor,
    max_chunk_tokens: int = DEFAULT_CHUNK_TOKENS
) -> List[str]:
    """
    ✅ Chunk, embed, and insert into Chroma + SQLite
    """
    chapter_no = extract_chapter_no(filename_with_ext)
    chapter_title = Path(filename_with_ext).stem

    chunks = chunk_text_by_tokens(text, max_tokens=max_chunk_tokens)
    if not chunks:
        print("⚠️ No content after chunking")
        return []

    doc_ids = []

    print(f"   📦 Chunk count: {len(chunks)} | Original char count: {len(text):,} | Avg chars per chunk: {len(text) / len(chunks):,.0f}")

    for i, (chunk_text, _) in enumerate(chunks):
        paragraph_no = i + 1

        section_id = f"{book_title}{chapter_no}{paragraph_no}"

        doc_id = f"{section_id}_{hashlib.md5(chunk_text.encode()).hexdigest()[:8]}"

        try:
            embeddings = embed_full_document(chunk_text)
        except Exception as e:
            print(f" ⚠️ Chunk {paragraph_no} embedding failed: {e}")
            continue

        collection.add(
            ids=[doc_id],
            embeddings=embeddings,
            documents=[chunk_text],
            metadatas=[{
                "source": book_title,
                "section_id": section_id,
                "chapter_no": chapter_no,
                "paragraph_no": paragraph_no,
                "text_length": len(chunk_text),
                "text_preview": chunk_text[:80].replace("\n", " ") + ("..." if len(chunk_text) > 80 else ""),
                "doc_type": "paragraph",
            }]
        )

        cursor.execute("""
            INSERT INTO books 
                (title, author, chapter_no, paragraph_no, section_id, paragraph_range, content, embedding_ref)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            book_title,
            book_author,
            chapter_no,
            paragraph_no,
            section_id,
            f"p{paragraph_no:02d}",
            chunk_text,
            doc_id
        ))

        doc_ids.append(doc_id)
        print(f"      ✅ Chunk {paragraph_no}/{len(chunks)} ({len(chunk_text):,} chars / {len(tokenizer.tokenize(chunk_text))} tokens) → {section_id}")

    return doc_ids


def setup_sqlite():
    """Initialize SQLite (idempotent)"""
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()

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
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_books_ref ON books(embedding_ref);")
    conn.commit()
    conn.close()


def setup_chroma() -> Any:
    """Initialize Chroma (idempotent)"""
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Batch import .txt files (paragraph chunking and embedding)")
    parser.add_argument("--folder", type=str, required=True, help="Book folder path (e.g., book/红楼梦/)")
    parser.add_argument("--reset-chroma", action="store_true", help="Reset Chroma vector store")
    parser.add_argument("--reset-sqlite", action="store_true", help="Reset SQLite database")
    parser.add_argument("--max-chunk-tokens", type=int, default=DEFAULT_CHUNK_TOKENS,
                        help=f"Target token limit per chunk (default: {DEFAULT_CHUNK_TOKENS}, max: {MAX_MODEL_LENGTH})")
    args = parser.parse_args()

    if args.reset_chroma:
        if os.path.exists(CHROMA_PATH):
            shutil.rmtree(CHROMA_PATH)
            print("[Chroma] Vector store reset")

    if args.reset_sqlite:
        if os.path.exists(SQLITE_PATH):
            os.remove(SQLITE_PATH)
            print("[SQLite] Database reset")

    setup_sqlite()
    collection = setup_chroma()

    tokenizer, model = load_m3_model()

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        print(f"❌ Folder does not exist: {args.folder}")
        exit(1)

    if not (32 <= args.max_chunk_tokens <= MAX_MODEL_LENGTH):
        print(f"❌ max_chunk_tokens must be in range [32, {MAX_MODEL_LENGTH}]")
        exit(1)

    print(f"📚 Processing book: '{BOOK_TITLE}'")
    print(f"⚙️ Chunking strategy: ~{args.max_chunk_tokens} tokens per chunk (prefer longer, avoid mid-sentence cuts)\n")

    txt_files = sorted(folder.glob("*.txt"))
    if not txt_files:
        print("⚠️ No .txt files found")
        exit(0)

    print(f"📦 Found {len(txt_files)} .txt files, starting batch embedding...\n")

    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()

    success_count = 0
    fail_count = 0

    for txt_path in txt_files:
        filename_with_ext = txt_path.name
        try:
            with open(txt_path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
            if not text.strip():
                print(f"⚠️ Skip empty file: {filename_with_ext}")
                continue

            print(f"📖 Processing [{success_count + fail_count + 1}/{len(txt_files)}]: {filename_with_ext} (length: {len(text):,} chars)")

            doc_ids = write_to_database(
                text=text,
                filename_with_ext=filename_with_ext,
                book_title=BOOK_TITLE,
                book_author=BOOK_AUTHOR,
                collection=collection,
                cursor=cursor,
                max_chunk_tokens=args.max_chunk_tokens
            )

            if doc_ids:
                conn.commit()
                success_count += 1
                print(f"   ✅ Inserted {len(doc_ids)} chunks (section_id prefix: {BOOK_TITLE}11...)\n")
            else:
                fail_count += 1
                print("   ❌ No valid chunks inserted\n")

        except Exception as e:
            print(f"❌ Failed: {filename_with_ext} → {e}")
            fail_count += 1

    conn.close()

    # Aggregate stats
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            COUNT(*) AS total_paragraphs,
            SUM(LENGTH(content)) AS total_chars,
            COUNT(DISTINCT chapter_no) AS total_chapters
        FROM books
        WHERE title = ? AND author = ?;
    """, (BOOK_TITLE, BOOK_AUTHOR))
    row = cursor.fetchone()
    total_paragraphs, total_chars, total_chapters = row
    avg_chars_per_para = total_chars / total_paragraphs if total_paragraphs > 0 else 0
    avg_para_per_chapter = total_paragraphs / total_chapters if total_chapters > 0 else 0
    conn.close()

    print("\n" + "=" * 70)
    print(f"📊 Batch import completed!")
    print(f"   ✅ Successful files: {success_count}")
    print(f"   ❌ Failed files: {fail_count}")
    print(f"   📚 Book: '{BOOK_TITLE}'")
    print(f"   ⚙️ Chunking strategy: ~{args.max_chunk_tokens} tokens (prefer longer, avoid mid-sentence cuts)")
    print("-" * 70)
    print(f"   📄 Total chunks: {total_paragraphs:,}")
    print(f"   📝 Total characters: {total_chars:,}")
    print(f"   📐 Avg chars per chunk: {avg_chars_per_para:,.0f}")
    print(f"   📖 Total chapters: {total_chapters}")
    print(f"   📊 Avg chunks per chapter: {avg_para_per_chapter:.1f}")
    print("=" * 70)
