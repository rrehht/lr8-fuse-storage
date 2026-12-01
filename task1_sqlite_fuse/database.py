import sqlite3
import time
import os
import stat
from contextlib import contextmanager


class Database:
    def __init__(self, db_path):
        self.db_path = db_path
        self._init_db()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        with self.connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    mode INTEGER NOT NULL,
                    uid INTEGER NOT NULL,
                    gid INTEGER NOT NULL,
                    size INTEGER DEFAULT 0,
                    atime REAL NOT NULL,
                    mtime REAL NOT NULL,
                    ctime REAL NOT NULL,
                    nlink INTEGER DEFAULT 1
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS file_data (
                    file_id INTEGER PRIMARY KEY,
                    data BLOB NOT NULL,
                    FOREIGN KEY (file_id)
                        REFERENCES files(id) ON DELETE CASCADE
                )
            """)

            now = time.time()
            conn.execute("""
                INSERT OR IGNORE INTO files
                (path, mode, uid, gid, size, atime, mtime, ctime, nlink)
                VALUES (?, ?, ?, ?, 0, ?, ?, ?, 2)
            """, (
                "/",
                stat.S_IFDIR | 0o755,
                os.getuid(),
                os.getgid(),
                now, now, now
            ))
