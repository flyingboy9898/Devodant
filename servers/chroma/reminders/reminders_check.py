#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
reminders_check.py - 检查/管理提醒数据库（支持重复提醒）
✅ 适配新字段：repeat_type (e.g., 'cron'), repeat_spec (cron 表达式)
用法：
  reminders_check.py               # 查看所有提醒（含重复规则）
  reminders_check.py --delete 3    # 删除 ID=3 的提醒
  reminders_check.py --all         # 查看所有（含已过期）
  reminders_check.py --export reminders.csv
  reminders_check.py --clear       # 清空所有提醒（⚠️ 二次确认）
  reminders_check.py --cron        # 添加 cron 规则（交互式）
"""

import argparse
import sqlite3
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Tuple, Optional

DB_PATH = 'reminders.db'

def get_conn(db_path: Path = DB_PATH):
    return sqlite3.connect(db_path)

def check_schema(conn) -> dict:
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(reminders)")
    cols = {row[1]: row[2] for row in cursor.fetchall()}
    
    has_repeat_type = 'repeat_type' in cols
    has_repeat_spec = 'repeat_spec' in cols
    has_run_at = 'run_at' in cols
    has_message = 'message' in cols

    if not (has_run_at and has_message):
        return {"status": "error", "cols": list(cols.keys())}
    
    if has_repeat_type and has_repeat_spec:
        return {"status": "new", "cols": cols}
    elif not has_repeat_type and not has_repeat_spec:
        return {"status": "old", "cols": cols}
    else:
        return {"status": "partial", "cols": cols}

def upgrade_schema_if_needed(conn) -> bool:
    """自动为旧表添加 repeat_type/repeat_spec（非破坏性升级）"""
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(reminders)")
    current_cols = {row[1] for row in cursor.fetchall()}
    
    if 'repeat_type' not in current_cols:
        try:
            cursor.execute("ALTER TABLE reminders ADD COLUMN repeat_type TEXT")
        except Exception as e:
            if "duplicate column" not in str(e).lower():
                print(f"⚠️ 添加 repeat_type 失败: {e}")
    
    if 'repeat_spec' not in current_cols:
        try:
            cursor.execute("ALTER TABLE reminders ADD COLUMN repeat_spec TEXT")
        except Exception as e:
            if "duplicate column" not in str(e).lower():
                print(f"⚠️ 添加 repeat_spec 失败: {e}")
    
    conn.commit()
    return True

def list_reminders(
    conn, 
    only_future: bool = True,
    include_cron: bool = True
) -> List[Tuple[int, Optional[str], str, Optional[str], Optional[str]]]:
    """返回 (id, run_at, message, repeat_type, repeat_spec)"""
    cursor = conn.cursor()
    
    schema_info = check_schema(conn)
    if schema_info["status"] in ("old", "partial"):
        upgrade_schema_if_needed(conn)
        conn.commit()
    
    now = datetime.now().isoformat()
    
    if only_future:
        if include_cron:
            cursor.execute("""
                SELECT id, run_at, message, repeat_type, repeat_spec 
                FROM reminders 
                WHERE 
                    run_at >= ? 
                    OR (repeat_type = 'cron' AND repeat_spec IS NOT NULL)
                ORDER BY 
                    CASE WHEN run_at IS NOT NULL THEN run_at ELSE '9999-12-31T00:00:00' END,
                    id
            """, (now,))
        else:
            cursor.execute("""
                SELECT id, run_at, message, NULL, NULL 
                FROM reminders 
                WHERE run_at >= ? 
                ORDER BY run_at
            """, (now,))
    else:
        cursor.execute("""
            SELECT id, run_at, message, repeat_type, repeat_spec 
            FROM reminders 
            ORDER BY 
                CASE WHEN run_at IS NOT NULL THEN run_at ELSE '9999-12-31T00:00:00' END,
                id
        """)
    return cursor.fetchall()

def delete_reminder(conn, reminder_id: int) -> bool:
    cursor = conn.cursor()
    cursor.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
    conn.commit()
    return cursor.rowcount > 0

def clear_all_reminders(conn) -> int:
    cursor = conn.cursor()
    cursor.execute("DELETE FROM reminders")
    conn.commit()
    return cursor.rowcount

def export_to_csv(conn, output_path: str, only_future: bool = True) -> int:
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    
    if only_future:
        cursor.execute("""
            SELECT run_at, message, repeat_type, repeat_spec 
            FROM reminders 
            WHERE 
                run_at >= ? 
                OR (repeat_type = 'cron' AND repeat_spec IS NOT NULL)
            ORDER BY 
                CASE WHEN run_at IS NOT NULL THEN run_at ELSE '9999-12-31T00:00:00' END,
                id
        """, (now,))
    else:
        cursor.execute("""
            SELECT run_at, message, repeat_type, repeat_spec 
            FROM reminders 
            ORDER BY 
                CASE WHEN run_at IS NOT NULL THEN run_at ELSE '9999-12-31T00:00:00' END,
                id
        """)
    
    rows = cursor.fetchall()
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("run_at,message,repeat_type,repeat_spec\n")
        for run_at, msg, rtype, rspec in rows:
            msg_escaped = msg.replace('"', '""')
            rtype_val = f'"{rtype}"' if rtype else ""
            rspec_val = f'"{rspec}"' if rspec else ""
            f.write(f'{run_at},{msg_escaped},{rtype_val},{rspec_val}\n')
    return len(rows)

def add_cron_reminder(conn, cron_expr: str, message: str) -> bool:
    """添加 cron 重复提醒（使用新字段 repeat_type/repeat_spec）"""
    cursor = conn.cursor()
    
    # 验证 Cron 表达式（标准 5 字段：分 时 日 月 周）
    parts = cron_expr.strip().split()
    if len(parts) != 5 or not all(re.match(r"^\*|([0-9]|[1-5][0-9])$", p) for p in parts):
        print("❌ Cron 表达式必须是 5 个数字或 '*' 的组合（分 时 日 月 周）")
        print("   示例: 0 9 1 * * → 每月1日 09:00")
        return False

    cursor.execute("""
        INSERT INTO reminders (run_at, message, repeat_type, repeat_spec)
        VALUES (?, ?, 'cron', ?)
    """, (None, message, cron_expr))
    conn.commit()
    
    print(f"✅ 已插入重复任务:")
    print(f"   Cron:  {cron_expr}")
    print(f"   消息:  {message}")
    print("💡 下次触发时间由服务端自动计算（首次将在 cron 规则匹配时触发）")
    return True

def main():
    import re

    parser = argparse.ArgumentParser(
        description="检查/管理提醒数据库（支持重复提醒）"
    )
    parser.add_argument("--db", "-d", type=Path, default=DB_PATH,
                        help=f"数据库路径 (默认: {DB_PATH})")
    parser.add_argument("--all", action="store_true",
                        help="包含已过期提醒")
    parser.add_argument("--delete", type=int, metavar="ID",
                        help="删除指定 ID 的提醒")
    parser.add_argument("--clear", action="store_true",
                        help="清空所有提醒（⚠️ 二次确认）")
    parser.add_argument("--export", "-e", metavar="FILE",
                        help="导出为 CSV 文件")
    parser.add_argument("--check-schema", action="store_true",
                        help="仅检查表结构")
    parser.add_argument("--cron", action="store_true",
                        help="添加重复提醒（交互式）")
    
    args = parser.parse_args()

    try:
        conn = get_conn(args.db)

        # 1️⃣ 检查表结构
        schema_info = check_schema(conn)
        if schema_info["status"] == "error":
            print(f"❌ 表结构错误！当前列: {', '.join(schema_info['cols'])}")
            print("👉 解决方案：运行以下命令升级表结构（保留数据）：")
            print("   sqlite3 ~/reminders.db 'ALTER TABLE reminders ADD COLUMN repeat_type TEXT;'")
            print("   sqlite3 ~/reminders.db 'ALTER TABLE reminders ADD COLUMN repeat_spec TEXT;'")
            return 1
        
        # 2️⃣ 仅检查结构？
        if args.check_schema:
            print(f"✅ 表结构: {', '.join(schema_info['cols'].keys())}")
            if schema_info["status"] == "new":
                print("💡 支持重复提醒: repeat_type ('cron' 或 NULL), repeat_spec (cron 表达式)")
            elif schema_info["status"] == "old":
                print("⚠️ 旧表结构（仅一次性提醒）→ 请运行 --cron 或手动升级")
            return 0

        # 3️⃣ 添加重复提醒（交互式）
        if args.cron:
            print("📌 添加重复提醒（Cron 规则）")
            cron_expr = input("输入 Cron 表达式 (e.g., 0 9 1 * *): ").strip()
            message = input("输入提醒消息 (e.g., 每月缴费提醒): ").strip()
            if not cron_expr or not message:
                print("❌ 输入为空")
                return 1
            return 0 if add_cron_reminder(conn, cron_expr, message) else 1

        # 4️⃣ 清空数据库（危险！）
        if args.clear:
            print("⚠️ 危险操作！将清空所有提醒（含重复规则）！")
            confirm = input("输入 'YES' 确认: ").strip()
            if confirm.upper() == "YES":
                count = clear_all_reminders(conn)
                print(f"✅ 已清空 {count} 条提醒")
                return 0
            else:
                print("❌ 操作已取消")
                return 1

        # 5️⃣ 删除单条
        if args.delete:
            if delete_reminder(conn, args.delete):
                print(f"✅ 已删除提醒 ID={args.delete}")
            else:
                print(f"❌ 未找到 ID={args.delete} 的提醒")
            return 0

        # 6️⃣ 导出 CSV
        if args.export:
            count = export_to_csv(conn, args.export, only_future=not args.all)
            print(f"✅ 已导出 {count} 条提醒到 {args.export}")
            return 0

        # 7️⃣ 默认：列出提醒
        print(f"📁 数据库: {args.db}")
        reminders = list_reminders(conn, only_future=not args.all)
        print(f"📊 总记录数: {len(reminders)}")
        if args.all:
            print("⚠️ 显示所有记录（含已过期）")
        else:
            print("⚠️ 仅显示未来提醒（可加 --all 查看全部）")
        print("=" * 75)

        if not reminders:
            print("📝 无提醒")
        else:
            now = datetime.now()
            for row in reminders:
                # 兼容新表结构 (id, run_at, message, repeat_type, repeat_spec)
                reminder_id, run_at, msg, rtype, rspec = row
                
                # 解析时间差
                try:
                    if run_at:
                        dt = datetime.fromisoformat(run_at.replace("Z", "+00:00"))
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=now.tzinfo)
                    else:
                        dt = now  # 周期任务占位
                    diff = dt - now
                    if diff.total_seconds() < 0:
                        age = f" overdue by {abs(diff.total_seconds()):.0f}s"
                    elif diff.total_seconds() < 60:
                        age = " in <1s"
                    elif diff.total_seconds() < 3600:
                        age = f" in {diff.seconds // 60}m{diff.seconds % 60}s"
                    else:
                        age = f" in {diff.days}d{diff.seconds // 3600}h"
                except:
                    age = ""
                
                # 格式化输出
                status = "🔁" if rtype == 'cron' else "📌"
                cron_note = f" [Cron: {rspec}]" if rtype == 'cron' else ""
                
                print(f"{status} ID {reminder_id:>3} → {run_at or '周期任务'}{age}{cron_note}")
                print(f"   📝 {msg}")
                if rtype == 'cron':
                    print(f"   ⚙️  规则: 每月1日 09:00 = '0 9 1 * *'（分 时 日 月 周）")
                print()
        print("=" * 75)
        print("💡 使用:")
        print("  reminders_check.py --delete <ID>     # 删除单条")
        print("  reminders_check.py --export file.csv # 导出 CSV")
        print("  reminders_check.py --cron           # 添加重复提醒")
        print("  reminders_check.py --clear          # 清空所有（⚠️ 确认）")

    except sqlite3.OperationalError as e:
        print(f"❌ SQLite 错误: {e}")
        return 1
    except Exception as e:
        print(f"❌ 错误: {e}")
        return 1
    finally:
        try:
            conn.close()
        except:
            pass

if __name__ == "__main__":
    sys.exit(main())
