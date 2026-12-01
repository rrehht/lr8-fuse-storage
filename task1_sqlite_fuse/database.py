import os
import sqlite3
import stat
import threading
import time
from contextlib import contextmanager

CHUNK_SIZE = 4096


class Database:
    def __init__(self, db_path):
        self.db_path = db_path
        self.lock = threading.RLock()
        self._init_db()

    @contextmanager
    def connect(self):
        with self.lock:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            conn.execute('PRAGMA foreign_keys = ON')
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_db(self):
        with self.connect() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS files (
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
            )''')
            columns = [row['name'] for row in conn.execute('PRAGMA table_info(file_data)')]
            if columns and 'chunk_index' not in columns:
                conn.execute('ALTER TABLE file_data RENAME TO old_file_data')

            conn.execute('''CREATE TABLE IF NOT EXISTS file_data (
                file_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                data BLOB NOT NULL,
                PRIMARY KEY (file_id, chunk_index),
                FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE
            )''')
            if columns and 'chunk_index' not in columns:
                for row in conn.execute('SELECT file_id, data FROM old_file_data'):
                    data = row['data'] or b''
                    for i in range(0, len(data), CHUNK_SIZE):
                        conn.execute('INSERT INTO file_data VALUES (?, ?, ?)',
                                     (row['file_id'], i // CHUNK_SIZE, data[i:i + CHUNK_SIZE]))
                conn.execute('DROP TABLE old_file_data')

            now = time.time()
            conn.execute('''INSERT OR IGNORE INTO files
                (path, mode, uid, gid, size, atime, mtime, ctime, nlink)
                VALUES ('/', ?, ?, ?, 0, ?, ?, ?, 2)''',
                (stat.S_IFDIR | 0o755, os.getuid(), os.getgid(), now, now, now))
