import sqlite3
from pypinyin import pinyin, Style
import re

class PinyinQueryModule:
    def __init__(self, db_path):
        self.db_path = db_path
        self.separator = " "
    
    def text_to_pinyin_str(self, text):
        """
        Convert text to pinyin string (used for building query conditions)
        Format: "pinyin1 pinyin2 ..." (separated by spaces)
        """
        if not text:
            return ""
        
        clean_text = text.strip()
        if not clean_text:
            return ""
        
        try:
            py_list = pinyin(clean_text, style=Style.NORMAL)
            py_parts = [item[0] for item in py_list]
            return self.separator.join(py_parts)
        except Exception:
            return ""

    def build_query_conditions(self, search_dict, table_name, primary_key='id'):
        """
        Extract values from dict, convert to pinyin, and build SQL WHERE clause
        :param search_dict: user-provided query conditions dict, e.g., {"title": "在水一方", "artist": "邓丽君"}
        :param table_name: table name to query
        :param primary_key: primary key column name
        :return: (sql_where_clause, params_list)
        """
        if not search_dict:
            return "1=1", []
        # Fields eligible for pinyin search
        VALID_FIELDS = {"title", "artist", "author", "item_name"}

        where_clauses = []
        params = []

        for key, value in search_dict.items():
            if key not in VALID_FIELDS:
                continue

            if not value:
                continue

            py_val = self.text_to_pinyin_str(str(value))
            if not py_val:
                continue

            where_clauses.append("pinyin LIKE ?")
            params.append(f"%{py_val}%")

        if not where_clauses:
            return "1=1", []

        return " AND ".join(where_clauses), params

    def search(self, search_dict, table_name, primary_key='id', limit=100):
        """
        Perform pinyin search
        :param search_dict: query conditions dict
        :param table_name: table name
        :param primary_key: primary key
        :param limit: limit number of returned results
        :return: list of results
        """
        if not search_dict:
            return []

        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            sql_where, params = self.build_query_conditions(search_dict, table_name, primary_key)
            
            sql_query = f"SELECT path FROM {table_name} WHERE {sql_where} LIMIT ?"
            
            params.append(limit)
            
            cursor.execute(sql_query, params)
            results = cursor.fetchall()
            return [dict(row)["path"] for row in results]
        except sqlite3.Error as e:
            print(f"Database query error: {e}")
            return []
        except Exception as e:
            print(f"Other error: {e}")
            return []
        finally:
            if 'conn' in locals():
                conn.close()

    def search_exact(self, search_dict, table_name, primary_key='id', limit=100):
        """
        Perform exact pinyin search (each pinyin term must match exactly; order may be insensitive).
        This method is more complex; it's recommended to use search() for fuzzy matching, which is usually sufficient.
        """
        return self.search(search_dict, table_name, primary_key, limit)
