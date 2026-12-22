# book_db.py
import sqlite3
import hashlib
from typing import List, Tuple, Optional
from pathlib import Path
import threading
import sys

from book_split import _split_into_paragraphs_by_length

_db_lock = threading.Lock()
DB_PATH = Path(__file__).parent / "books.db"


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='books'"
        )
        has_books = cur.fetchone()

        if has_books:
            cur = conn.execute("PRAGMA table_info(books)")
            columns = {row[1] for row in cur.fetchall()}
            if "title" not in columns:
                try:
                    conn.execute("ALTER TABLE books ADD COLUMN title TEXT DEFAULT 'Untitled'")
                    conn.execute("UPDATE books SET title = 'Untitled' WHERE title IS NULL")
                    conn.commit()
                except sqlite3.OperationalError as e:
                    if "duplicate column name" not in str(e).lower():
                        print(f"[DB] ⚠️ Upgrade failed (title might already exist): {e}")
            conn.execute("UPDATE books SET title = 'Untitled' WHERE title IS NULL OR title = ''")
        else:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS books (
                    md5 TEXT NOT NULL,
                    seg_index INTEGER NOT NULL,
                    title TEXT NOT NULL DEFAULT 'Untitled',
                    text TEXT NOT NULL,
                    PRIMARY KEY (md5, seg_index)
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_md5 ON books(md5)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_title ON books(title)")

        conn.commit()


def get_md5(text: str) -> str:
    """Compute MD5 hash (after stripping whitespace)"""
    return hashlib.md5(text.strip().encode('utf-8')).hexdigest()


def book_exists(md5: str) -> bool:
    """Check if MD5 already exists in database"""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("SELECT 1 FROM books WHERE md5 = ? LIMIT 1", (md5,))
        return cur.fetchone() is not None


def get_segments(md5: str) -> List[str]:
    """Return all segments ordered by seg_index ascending"""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "SELECT text FROM books WHERE md5 = ? ORDER BY seg_index",
            (md5,)
        )
        return [row[0] for row in cur.fetchall()]


def insert_segment(md5: str, seg_index: int, text: str, title: Optional[str] = None):
    """
    Insert a single segment
    """
    if title is None:
        title = "Untitled"
    # Clean title (avoid illegal characters or overly long strings)
    title = "".join(c if c not in '<>:"/\\|?*' else '_' for c in title).strip()[:100]
    if not title:
        title = "Untitled"

    with sqlite3.connect(DB_PATH) as conn:
        try:
            conn.execute(
                "INSERT OR IGNORE INTO books (md5, seg_index, title, text) VALUES (?, ?, ?, ?)",
                (md5, seg_index, title, text.strip())
            )
            conn.commit()
        except sqlite3.Error as e:
            print(f"[DB] 🚨 Insert failed: {e}")


def insert_book(text: str, md5: Optional[str] = None, title: Optional[str] = None) -> Tuple[str, List[str]]:
    """
    Main entry point: split + write to DB (thread-safe)
    """
    init_db()
    if md5 is None:
        md5 = get_md5(text)

    # Default title logic: prefer provided title; otherwise extract from text
    if not title:
        # Extract first non-empty line
        for line in text.split('\n'):
            stripped = line.strip()
            if stripped:
                title = stripped[:100]
                break
        else:
            title = "Untitled"

    # Clean title
    title = "".join(c if c not in '<>:"/\\|?*' else '_' for c in title).strip()[:100]
    if not title:
        title = "Untitled"

    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            # Fast check (avoid unnecessary splitting)
            cur = conn.execute("SELECT 1 FROM books WHERE md5 = ? LIMIT 1", (md5,))
            if cur.fetchone():
                segments = [row[0] for row in conn.execute(
                    "SELECT text FROM books WHERE md5 = ? ORDER BY seg_index", (md5,)
                )]
                return md5, segments

            # Split (using original text)
            segments = _split_into_paragraphs_by_length(text)
            if not segments:
                raise ValueError("Splitting produced empty segments! Check text content")

            # Insert (each segment with title)
            for i, seg in enumerate(segments):
                try:
                    conn.execute(
                        "INSERT OR IGNORE INTO books (md5, seg_index, title, text) VALUES (?, ?, ?, ?)",
                        (md5, i, title.strip(), seg.strip())
                    )
                except sqlite3.Error as e:
                    conn.rollback()
                    raise RuntimeError(f"Failed to insert segment {i} : {e}") 
            conn.commit()

            # Validation
            stored = get_segments(md5)
            if len(stored) != len(segments):
                raise RuntimeError(
                    f"Insertion incomplete! Expected {len(segments)} segments, found {len(stored)}."
                    f" Missing {len(segments) - len(stored)} segments."
                )
        return md5, segments


# === CLI entry point (supports --file and --folder for batch import) ===
if __name__ == "__main__":
    import argparse
    from concurrent.futures import ThreadPoolExecutor, as_completed

    parser = argparse.ArgumentParser(
        description="Batch or single-book import into the book library database",
        epilog="""
示例：
  python book_db.py --file "Alice.txt"
  python book_db.py --file "book.txt" --title "My Book"
  python book_db.py --folder "./library"
  python book_db.py --folder "./books" --jobs 4
        """
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--file", help="Path to a single text file (UTF-8)")
    group.add_argument("--folder", help="Recursively scan this directory for matching files")

    parser.add_argument("--title", help="Specify title for single-file import (default: first line or 'Untitled')")
    parser.add_argument("--ext", default=".txt", help="File extension to scan for (e.g., '.txt','.md'); default: .txt")
    parser.add_argument("--jobs", type=int, default=1,
                        help="Number of parallel import threads (default: 1; recommend ≤ CPU cores)")

    args = parser.parse_args()

    def log(msg: str, end="\n"):
        print(f"[DB] {msg}", end=end, flush=True)

    def clean_title(raw_title: str) -> str:
        """Clean title of illegal characters and truncate to 100 chars"""
        cleaned = "".join(c if c not in '<>:"/\\|?*' else '_' for c in raw_title).strip()[:100]
        return cleaned or "Untitled"

    def import_single_file(file_path: Path, title_hint: str = None) -> tuple:
        """Import a single file"""
        try:
            text = file_path.read_text(encoding="utf-8")
            if not text.strip():
                return False, None, None, "File content is empty"

            # Decide title
            if title_hint:
                book_title = clean_title(title_hint)
            else:
                first_line = next((line.strip() for line in text.split('\n') if line.strip()), None)
                book_title = clean_title(first_line) if first_line else "Untitled"

            log(f"Processing：{book_title} ({file_path.name}) ... ", end="")
            md5, segments = insert_book(text, title=book_title)
            log(f"✅ Success!({len(segments)} segments)")
            return True, md5, book_title, None
        except UnicodeDecodeError:
            return False, None, None, "Encoding error（non UTF-8）"
        except Exception as e:
            return False, None, None, str(e)

    log("Initializing database...")
    init_db()
    log(f"Database path: {DB_PATH.resolve()}")

    if args.file:
        # === Single file mode ===
        file_path = Path(args.file)
        if not file_path.is_file():
            log(f"❌ Error: file not found → {file_path}")
            sys.exit(1)

        success, md5, title, err = import_single_file(file_path, args.title)
        if not success:
            log(f"❌ Failed：{err}")
            sys.exit(1)

    else:
        # === Folder batch mode ===
        folder = Path(args.folder)
        if not folder.is_dir():
            log(f"❌ Error: directory not found → {folder}")
            sys.exit(1)

        ext = args.ext.lower()
        files = [f for f in folder.rglob("*") if f.is_file() and f.suffix.lower() == ext]
        total = len(files)
        if total == 0:
            log(f"⚠️  Warning: no files with extension {ext} found in {folder}")
            sys.exit(0)

        log(f"Found {total} files, starting import ({args.jobs} threads)...")

        success_count = 0
        failed_files = []

        with ThreadPoolExecutor(max_workers=args.jobs) as executor:
            futures = {
                executor.submit(import_single_file, f, None): f
                for f in files
            }

            for future in as_completed(futures):
                f = futures[future]
                try:
                    ok, md5, title, err = future.result()
                    if ok:
                        success_count += 1
                    else:
                        failed_files.append((f.name, err))
                except Exception as e:
                    failed_files.append((f.name, f"Exception: {e}"))

        # Summary output
        log("=" * 50)
        log(f"✅ Success：{success_count}/{total}")
        if failed_files:
            log(f"❌ Failed：{len(failed_files)} files（details）:")
            for name, err in failed_files[:10]:
                log(f"   - {name}: {err}")
            if len(failed_files) > 10:
                log(f"   ... and {len(failed_files) - 10} more failures")

    log("All tasks completed!")
