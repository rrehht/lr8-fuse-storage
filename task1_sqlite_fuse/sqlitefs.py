#!/usr/bin/env python3
import os
import sys
import stat
import time
import errno
import argparse

from fuse import FUSE, FuseOSError, Operations
from database import Database


class SQLiteFS(Operations):
    def __init__(self, database):
        self.db = database

    def _get(self, conn, path):
        item = conn.execute(
            "SELECT * FROM files WHERE path = ?", (path,)
        ).fetchone()
        if item is None:
            raise FuseOSError(errno.ENOENT)
        return item

    def _check_parent(self, conn, path):
        parent = os.path.dirname(path) or "/"
        item = self._get(conn, parent)
        if not stat.S_ISDIR(item["mode"]):
            raise FuseOSError(errno.ENOTDIR)

    def getattr(self, path, fh=None):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            return {
                "st_mode": item["mode"],
                "st_nlink": item["nlink"],
                "st_uid": item["uid"],
                "st_gid": item["gid"],
                "st_size": item["size"],
                "st_atime": item["atime"],
                "st_mtime": item["mtime"],
                "st_ctime": item["ctime"],
            }

    def readdir(self, path, fh):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            if not stat.S_ISDIR(item["mode"]):
                raise FuseOSError(errno.ENOTDIR)

            paths = conn.execute(
                "SELECT path FROM files WHERE path != '/'"
            ).fetchall()

            names = [
                os.path.basename(row["path"])
                for row in paths
                if os.path.dirname(row["path"]) == path.rstrip("/")
                or (path == "/" and os.path.dirname(row["path"]) == "/")
            ]
            return [".", ".."] + names

    def create(self, path, mode, fi=None):
        with self.db.connect() as conn:
            self._check_parent(conn, path)
            now = time.time()
            try:
                cur = conn.execute("""
                    INSERT INTO files
                    (path, mode, uid, gid, size, atime, mtime, ctime)
                    VALUES (?, ?, ?, ?, 0, ?, ?, ?)
                """, (
                    path, stat.S_IFREG | (mode & 0o777),
                    os.getuid(), os.getgid(), now, now, now
                ))
            except Exception as e:
                if isinstance(e, __import__("sqlite3").IntegrityError):
                    raise FuseOSError(errno.EEXIST)
                raise

            conn.execute(
                "INSERT INTO file_data (file_id, data) VALUES (?, ?)",
                (cur.lastrowid, b"")
            )
        return 0

    def open(self, path, flags):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            if stat.S_ISDIR(item["mode"]):
                raise FuseOSError(errno.EISDIR)
        return 0

    def read(self, path, size, offset, fh):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            if stat.S_ISDIR(item["mode"]):
                raise FuseOSError(errno.EISDIR)

            row = conn.execute(
                "SELECT data FROM file_data WHERE file_id = ?",
                (item["id"],)
            ).fetchone()
            data = row["data"] if row else b""
            conn.execute(
                "UPDATE files SET atime = ? WHERE id = ?",
                (time.time(), item["id"])
            )
            return data[offset:offset + size]

    def write(self, path, data, offset, fh):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            if stat.S_ISDIR(item["mode"]):
                raise FuseOSError(errno.EISDIR)

            row = conn.execute(
                "SELECT data FROM file_data WHERE file_id = ?",
                (item["id"],)
            ).fetchone()
            old = row["data"] if row else b""
            if offset > len(old):
                old += b"\x00" * (offset - len(old))

            new = old[:offset] + data + old[offset + len(data):]
            conn.execute(
                "INSERT OR REPLACE INTO file_data (file_id, data) VALUES (?, ?)",
                (item["id"], new)
            )
            conn.execute("""
                UPDATE files SET size = ?, mtime = ?, ctime = ?
                WHERE id = ?
            """, (len(new), time.time(), time.time(), item["id"]))

        return len(data)

    def truncate(self, path, length, fh=None):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            if stat.S_ISDIR(item["mode"]):
                raise FuseOSError(errno.EISDIR)

            row = conn.execute(
                "SELECT data FROM file_data WHERE file_id = ?",
                (item["id"],)
            ).fetchone()
            old = row["data"] if row else b""
            new = old[:length].ljust(length, b"\x00")

            conn.execute(
                "INSERT OR REPLACE INTO file_data (file_id, data) VALUES (?, ?)",
                (item["id"], new)
            )
            conn.execute("""
                UPDATE files SET size = ?, mtime = ?, ctime = ?
                WHERE id = ?
            """, (length, time.time(), time.time(), item["id"]))

    def unlink(self, path):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            if stat.S_ISDIR(item["mode"]):
                raise FuseOSError(errno.EISDIR)
            conn.execute("DELETE FROM files WHERE path = ?", (path,))

    def mkdir(self, path, mode):
        with self.db.connect() as conn:
            self._check_parent(conn, path)
            now = time.time()
            try:
                conn.execute("""
                    INSERT INTO files
                    (path, mode, uid, gid, size, atime, mtime, ctime, nlink)
                    VALUES (?, ?, ?, ?, 0, ?, ?, ?, 2)
                """, (
                    path, stat.S_IFDIR | (mode & 0o777),
                    os.getuid(), os.getgid(), now, now, now
                ))
            except __import__("sqlite3").IntegrityError:
                raise FuseOSError(errno.EEXIST)

    def rmdir(self, path):
        with self.db.connect() as conn:
            item = self._get(conn, path)
            if not stat.S_ISDIR(item["mode"]):
                raise FuseOSError(errno.ENOTDIR)
            if path == "/":
                raise FuseOSError(errno.EBUSY)

            children = conn.execute(
                "SELECT path FROM files WHERE path LIKE ?",
                (path + "/%",)
            ).fetchone()
            if children:
                raise FuseOSError(errno.ENOTEMPTY)

            conn.execute("DELETE FROM files WHERE path = ?", (path,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mountpoint")
    parser.add_argument("--database", default="test.db")
    parser.add_argument("--foreground", action="store_true")
    args = parser.parse_args()

    db = Database(args.database)
    FUSE(
        SQLiteFS(db),
        args.mountpoint,
        foreground=args.foreground,
        nothreads=True
    )
