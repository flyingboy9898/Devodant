#add_media.py
import os
import shutil
import sqlite3
import re
from pathlib import Path
from pypinyin import pinyin, Style

# ======== Global Configuration ========
DB_PATH = os.path.expanduser("~/chroma-env/chroma/data/kb.db")
MEDIA_BASE = Path(__file__).parent

# Media type to target directory mapping (relative to MEDIA_BASE)
MEDIA_DIRS = {
    "music":  MEDIA_BASE / "audio" / "music",
    "book":   MEDIA_BASE / "book",
    "photo":  MEDIA_BASE / "photo",
    "movie":  MEDIA_BASE / "video" / "movie",
}

# Valid extensions mapping (expandable)
MEDIA_EXTS = {
    "music": {'.mp3', '.wav', '.flac', '.aac', '.ogg', '.wma'},
    "book":  {'.pdf', '.epub', '.mobi', '.azw3', '.txt'},
    "photo": {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'},
    "movie": {'.mp4', '.avi', '.mkv', '.mov', '.wmv', '.flv'},
}

# Database table name and field mapping (for insertion)
TABLE_MAP = {
    "music":  ("music",  ["title", "artist", "path", "pinyin"]),
    "book":   ("book",   None),  # No corresponding table → skip insertion
    "photo":  ("photo",  ["title", "era", "path", "pinyin"]),
    "movie":  ("movie",  ["title", "artist", "era", "path", "pinyin"]),
}


def text_to_pinyin_str(text):
    """Convert Chinese text to space-separated pinyin string (e.g., 'zhōu jié lún' → 'zhou jie lun')"""
    if not text:
        return ""
    try:
        py_list = pinyin(text.strip(), style=Style.NORMAL)
        return " ".join(item[0] for item in py_list if item[0].strip())
    except Exception:
        return ""


def parse_music_filename(filename):
    """
    Parse music filename: artist - title.ext
    Example: 'Zhou Xuan - Yuè Yuán Huā Hǎo.mp3' → {'title': 'Yuè Yuán Huā Hǎo', 'artist': 'Zhou Xuan'}
    """
    base = Path(filename).stem
    # Try matching "artist - title" format
    match = re.match(r"^(.+?)\s*[-—–]\s*(.+)$", base)
    if match:
        artist = match.group(1).strip()
        title = match.group(2).strip()
        return {"title": title, "artist": artist}
    else:
        # Fallback: no delimiter → entire base as title, artist is empty
        return {"title": base, "artist": ""}


def parse_movie_filename(filename):
    """
    Parse movie filename: title.year.ext
    Example: 'The Terminator.1984.mp4' → {'title': 'The Terminator', 'era': '1984'}
    """
    base = Path(filename).stem
    # Try matching "title.year" format (year is a 4-digit number)
    match = re.match(r"^(.+?)\.(\d{4})$", base)
    if match:
        title = match.group(1).strip()
        era = match.group(2).strip()
        return {"title": title, "era": era}
    else:
        return {"title": base, "era": ""}


def parse_photo_dirname(dirname):
    """
    Parse photo directory name: title.year
    Example: 'Huangshan.2023/' → {'title': 'Huangshan', 'era': '2023'}
    """
    base = Path(dirname).name
    match = re.match(r"^(.+?)\.(\d{4})$", base)
    if match:
        title = match.group(1).strip()
        era = match.group(2).strip()
        return {"title": title, "era": era}
    else:
        return {"title": base, "era": ""}


def insert_to_db(table_name, fields, record_dict):
    """
    Insert a record into the specified table (only supports defined fields)
    record_dict keys must be present in fields
    """
    if not table_name or not fields:
        return False

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Build column list and placeholders
        cols = ", ".join(fields)
        placeholders = ", ".join(["?"] * len(fields))
        
        # Retrieve values in field order (missing fields default to empty string)
        values = [record_dict.get(f, "") or "" for f in fields]
        
        sql = f"INSERT INTO {table_name} ({cols}) VALUES ({placeholders})"
        cursor.execute(sql, values)
        conn.commit()
        return True
    except sqlite3.Error as e:
        print(f"⚠️ Database insertion failed [{table_name}]: {e}")
        return False
    except Exception as e:
        print(f"⚠️ Unexpected error: {e}")
        return False
    finally:
        if 'conn' in locals():
            conn.close()


def main():
    print("=== Media Library Add Tool ===")
    print("Supported types: music, book, photo, movie")

    # Step 1: Select media type
    while True:
        med_type = input("Enter media type (music/book/photo/movie): ").strip().lower()
        if med_type in MEDIA_DIRS:
            break
        print("❌ Invalid type, please re-enter.")

    # Step 2: Input scan path
    default_path = str(MEDIA_DIRS[med_type])
    user_path = input(f"Enter scan path (default: {default_path}): ").strip()
    scan_path = Path(user_path or default_path)

    if not scan_path.exists():
        print(f"❌ Path does not exist: {scan_path}")
        return

    print(f"✅ Scan path: {scan_path.resolve()}")

    # Step 3: Input IP
    http_ip = input("Enter HTTP service IP (e.g., 192.168.1.100): ").strip()
    if not http_ip:
        print("❌ HTTP IP cannot be empty.")
        return
    print(f"✅ HTTP IP set to: {http_ip}")

    # Step 4: Scan and process files/folders
    processed = 0
    failed = 0
    skipped = 0

    # Determine whether to process files (music/movie/photo single files) or folders (photo)
    if med_type == "photo":
        # photo: process each subfolder (treated as an album)
        items = [d for d in scan_path.iterdir() if d.is_dir()]
        item_type = "album folders"
    else:
        # music/movie/book: process files
        exts = MEDIA_EXTS.get(med_type, set())
        items = [f for f in scan_path.iterdir() if f.is_file() and f.suffix.lower() in exts]
        item_type = "media files"

    print(f"\n🔍 Scanned {len(items)} {item_type}, starting processing...\n")

    for item in items:
        print(f"➡ Processing: {item.name}")

        try:
            # Parse metadata
            if med_type == "music":
                meta = parse_music_filename(item.name)
            elif med_type == "movie":
                meta = parse_movie_filename(item.name)
            elif med_type == "photo":
                meta = parse_photo_dirname(item.name)
            else:  # book
                meta = {"title": item.stem, "artist": ""}  # fallback

            # Ensure title is non-empty
            title = meta.get("title", "").strip()
            if not title:
                print(f"   ⚠️ Skipping (unable to parse title)")
                skipped += 1
                continue

            # Generate pinyin (title is required)
            pinyin_str = text_to_pinyin_str(title)
            if not pinyin_str:
                pinyin_str = ""

            # Build destination path & move file/folder
            dest_dir = MEDIA_DIRS[med_type]
            dest_dir.mkdir(parents=True, exist_ok=True)

            # photo path is folder; others are files
            if med_type == "photo":
                dest_path = dest_dir / item.name  # Move entire folder
            else:
                dest_path = dest_dir / item.name

            # Avoid name conflict: skip if exists
            if dest_path.exists():
                print(f"   ⚠️ Destination already exists: {dest_path}")
                skipped += 1
                continue

            # Perform move
            shutil.move(str(item), str(dest_path))
            print(f"   ✅ Moved successfully → {dest_path}")

            # Write to database (skip book)
            table_info = TABLE_MAP.get(med_type)
            if table_info[0] == "book":
                print(f"   ⚠️ Note: book type has no corresponding database table (requires book table structure)")
            elif table_info:
                table_name, fields = table_info
                # Build relative path from MEDIA_BASE to dest_path (for HTTP URL)
                try:
                    rel_path = dest_path.relative_to(MEDIA_BASE)
                    # e.g., 'audio/music/song.mp3'
                    http_path = f"http://{http_ip}/{rel_path.as_posix()}"
                except ValueError:
                    # dest_path not under MEDIA_BASE (shouldn't happen, but defensive)
                    print(f"   ⚠️ Warning: dest_path not under MEDIA_BASE, fallback to absolute path")
                    http_path = f"http://{http_ip}:8604/media/{dest_path.name}"
                    # Alternatively, skip or use str(dest_path) — but better to log & warn
                record = {
                    "title": title,
                    "artist": meta.get("artist", ""),
                    "era": meta.get("era", ""),
                    "path": http_path,
                    "pinyin": pinyin_str,
                }
                # Strictly insert using fields in TABLE_MAP (missing fields padded with "")
                if insert_to_db(table_name, fields, record):
                    print(f"   📝 Inserted into database [{table_name}]")
                else:
                    failed += 1
            else:
                print(f"   ❓ Unknown media type mapping")
                failed += 1

            processed += 1

        except Exception as e:
            print(f"   ❌ Processing failed: {e}")
            failed += 1
            # Attempt recovery (if move failed but not executed)
            continue

    # Summary
    print("\n=== Processing Complete ===")
    print(f"✅ Successful: {processed}")
    print(f"⚠️ Skipped: {skipped}")
    print(f"❌ Failed: {failed}")


if __name__ == "__main__":
    main()
