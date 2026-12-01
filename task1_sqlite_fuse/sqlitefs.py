#!/usr/bin/env python3
import argparse
import errno
import os
import sqlite3
import stat
import time

from fuse import FUSE, FuseOSError, Operations
from database import Database, CHUNK_SIZE


class SQLiteFS(Operations):
    def __init__(self, database):
        self.db = database

    def _get(self, conn, path):
        row = conn.execute('SELECT * FROM files WHERE path = ?', (path,)).fetchone()
        if row is None:
            raise FuseOSError(errno.ENOENT)
        return row

    def _parent(self, conn, path):
        parent = self._get(conn, os.path.dirname(path) or '/')
        if not stat.S_ISDIR(parent['mode']):
            raise FuseOSError(errno.ENOTDIR)
        return parent

    def _regular(self, conn, path):
        row = self._get(conn, path)
        if stat.S_ISDIR(row['mode']):
            raise FuseOSError(errno.EISDIR)
        return row

    def getattr(self, path, fh=None):
        with self.db.connect() as conn:
            row = self._get(conn, path)
            return {'st_' + name: row[name] for name in
                    ('mode', 'nlink', 'uid', 'gid', 'size', 'atime', 'mtime', 'ctime')}

    def readdir(self, path, fh):
        with self.db.connect() as conn:
            row = self._get(conn, path)
            if not stat.S_ISDIR(row['mode']):
                raise FuseOSError(errno.ENOTDIR)
            entries = conn.execute('SELECT path FROM files WHERE path != ?', ('/',))
            return ['.', '..'] + [os.path.basename(e['path']) for e in entries
                                if (os.path.dirname(e['path']) or '/') == path]

    def create(self, path, mode, fi=None):
        with self.db.connect() as conn:
            self._parent(conn, path)
            now = time.time()
            try:
                conn.execute('''INSERT INTO files
                    (path, mode, uid, gid, size, atime, mtime, ctime)
                    VALUES (?, ?, ?, ?, 0, ?, ?, ?)''',
                    (path, stat.S_IFREG | (mode & 0o7777), os.getuid(),
                     os.getgid(), now, now, now))
            except sqlite3.IntegrityError:
                raise FuseOSError(errno.EEXIST)
        return 0

    def open(self, path, flags):
        with self.db.connect() as conn:
            self._regular(conn, path)
        return 0

    def read(self, path, size, offset, fh):
        with self.db.connect() as conn:
            row = self._regular(conn, path)
            length = min(size, max(0, row['size'] - offset))
            if length <= 0:
                return b''
            result = bytearray(length)
            first = offset // CHUNK_SIZE
            last = (offset + length - 1) // CHUNK_SIZE
            chunks = conn.execute('''SELECT chunk_index, data FROM file_data
                WHERE file_id=? AND chunk_index BETWEEN ? AND ?''',
                (row['id'], first, last))
            for chunk in chunks:
                chunk_start = chunk['chunk_index'] * CHUNK_SIZE
                start = max(offset, chunk_start)
                end = min(offset + length, chunk_start + len(chunk['data']))
                if end > start:
                    result[start - offset:end - offset] = chunk['data'][
                        start - chunk_start:end - chunk_start]
            conn.execute('UPDATE files SET atime=? WHERE id=?', (time.time(), row['id']))
            return bytes(result)

    def write(self, path, data, offset, fh):
        with self.db.connect() as conn:
            row = self._regular(conn, path)
            position = 0
            while position < len(data):
                absolute = offset + position
                index, inside = divmod(absolute, CHUNK_SIZE)
                count = min(len(data) - position, CHUNK_SIZE - inside)
                old = conn.execute('''SELECT data FROM file_data
                    WHERE file_id=? AND chunk_index=?''', (row['id'], index)).fetchone()
                chunk = bytearray(old['data'] if old else b'')
                if len(chunk) < inside + count:
                    chunk.extend(b'\x00' * (inside + count - len(chunk)))
                chunk[inside:inside + count] = data[position:position + count]
                conn.execute('''INSERT OR REPLACE INTO file_data
                    (file_id, chunk_index, data) VALUES (?, ?, ?)''',
                    (row['id'], index, bytes(chunk)))
                position += count
            now = time.time()
            conn.execute('UPDATE files SET size=?, mtime=?, ctime=? WHERE id=?',
                         (max(row['size'], offset + len(data)), now, now, row['id']))
        return len(data)

    def truncate(self, path, length, fh=None):
        with self.db.connect() as conn:
            row = self._regular(conn, path)
            if length < 0:
                raise FuseOSError(errno.EINVAL)
            if length < row['size']:
                keep = (length + CHUNK_SIZE - 1) // CHUNK_SIZE
                conn.execute('DELETE FROM file_data WHERE file_id=? AND chunk_index>=?',
                             (row['id'], keep))
                if length % CHUNK_SIZE:
                    index = length // CHUNK_SIZE
                    chunk = conn.execute('''SELECT data FROM file_data
                        WHERE file_id=? AND chunk_index=?''', (row['id'], index)).fetchone()
                    if chunk:
                        conn.execute('''UPDATE file_data SET data=?
                            WHERE file_id=? AND chunk_index=?''',
                            (chunk['data'][:length % CHUNK_SIZE], row['id'], index))
            now = time.time()
            conn.execute('UPDATE files SET size=?, mtime=?, ctime=? WHERE id=?',
                         (length, now, now, row['id']))
        return 0

    def unlink(self, path):
        with self.db.connect() as conn:
            self._regular(conn, path)
            conn.execute('DELETE FROM files WHERE path=?', (path,))
        return 0

    def mkdir(self, path, mode):
        with self.db.connect() as conn:
            parent = self._parent(conn, path)
            now = time.time()
            try:
                conn.execute('''INSERT INTO files
                    (path, mode, uid, gid, size, atime, mtime, ctime, nlink)
                    VALUES (?, ?, ?, ?, 0, ?, ?, ?, 2)''',
                    (path, stat.S_IFDIR | (mode & 0o7777), os.getuid(),
                     os.getgid(), now, now, now))
            except sqlite3.IntegrityError:
                raise FuseOSError(errno.EEXIST)
            conn.execute('UPDATE files SET nlink=nlink+1 WHERE id=?', (parent['id'],))
        return 0

    def rmdir(self, path):
        with self.db.connect() as conn:
            row = self._get(conn, path)
            if not stat.S_ISDIR(row['mode']):
                raise FuseOSError(errno.ENOTDIR)
            if path == '/':
                raise FuseOSError(errno.EBUSY)
            if conn.execute('SELECT 1 FROM files WHERE path LIKE ? LIMIT 1',
                            (path + '/%',)).fetchone():
                raise FuseOSError(errno.ENOTEMPTY)
            parent = self._parent(conn, path)
            conn.execute('DELETE FROM files WHERE path=?', (path,))
            conn.execute('UPDATE files SET nlink=nlink-1 WHERE id=?', (parent['id'],))
        return 0

    def chmod(self, path, mode):
        with self.db.connect() as conn:
            row = self._get(conn, path)
            new_mode = stat.S_IFMT(row['mode']) | (mode & 0o7777)
            conn.execute('UPDATE files SET mode=?, ctime=? WHERE id=?',
                         (new_mode, time.time(), row['id']))
        return 0

    def chown(self, path, uid, gid):
        with self.db.connect() as conn:
            row = self._get(conn, path)
            conn.execute('UPDATE files SET uid=?, gid=?, ctime=? WHERE id=?',
                         (row['uid'] if uid == -1 else uid,
                          row['gid'] if gid == -1 else gid, time.time(), row['id']))
        return 0

    def utimens(self, path, times=None):
        with self.db.connect() as conn:
            row = self._get(conn, path)
            atime, mtime = times if times is not None else (time.time(), time.time())
            conn.execute('UPDATE files SET atime=?, mtime=?, ctime=? WHERE id=?',
                         (atime, mtime, time.time(), row['id']))
        return 0

    def rename(self, old, new):
        with self.db.connect() as conn:
            if old == '/' or new == '/':
                raise FuseOSError(errno.EBUSY)
            row = self._get(conn, old)
            if stat.S_ISDIR(row['mode']) and new.startswith(old + '/'):
                raise FuseOSError(errno.EINVAL)
            source_parent = self._parent(conn, old)
            target_parent = self._parent(conn, new)
            if conn.execute('SELECT 1 FROM files WHERE path=?', (new,)).fetchone():
                raise FuseOSError(errno.EEXIST)
            affected = conn.execute('SELECT id, path FROM files WHERE path=? OR path LIKE ?',
                                    (old, old + '/%')).fetchall()
            now = time.time()
            for item in affected:
                replacement = new + item['path'][len(old):]
                conn.execute('UPDATE files SET path=?, ctime=? WHERE id=?',
                             (replacement, now, item['id']))
            if stat.S_ISDIR(row['mode']) and source_parent['id'] != target_parent['id']:
                conn.execute('UPDATE files SET nlink=nlink-1 WHERE id=?',
                             (source_parent['id'],))
                conn.execute('UPDATE files SET nlink=nlink+1 WHERE id=?',
                             (target_parent['id'],))
        return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mountpoint')
    parser.add_argument('--database', default='test.db')
    parser.add_argument('--foreground', action='store_true')
    args = parser.parse_args()
    FUSE(SQLiteFS(Database(args.database)), args.mountpoint,
         foreground=args.foreground, nothreads=True)
