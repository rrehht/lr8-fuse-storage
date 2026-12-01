import errno
import os
import sqlite3
import stat
import tempfile
import time
import unittest
from pathlib import Path

from database import Database, CHUNK_SIZE
from sqlitefs import SQLiteFS


class TestSQLiteFS(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, 'test.db')
        self.fs = SQLiteFS(Database(self.path))

    def tearDown(self):
        self.temp.cleanup()

    def test_root(self):
        root = self.fs.getattr('/')
        self.assertTrue(stat.S_ISDIR(root['st_mode']))
        self.assertEqual(root['st_nlink'], 2)

    def test_create_and_list(self):
        self.fs.create('/test', 0o644)
        self.assertTrue(stat.S_ISREG(self.fs.getattr('/test')['st_mode']))
        self.assertIn('test', self.fs.readdir('/', None))
        self.assertEqual(self.fs.open('/test', os.O_RDONLY), 0)

    def test_mkdir_nested_and_rmdir(self):
        self.fs.mkdir('/dir', 0o755)
        self.fs.create('/dir/file', 0o644)
        self.assertEqual(self.fs.readdir('/dir', None), ['.', '..', 'file'])
        with self.assertRaises(OSError) as exc:
            self.fs.rmdir('/dir')
        self.assertEqual(exc.exception.errno, errno.ENOTEMPTY)
        self.fs.unlink('/dir/file')
        self.fs.rmdir('/dir')
        self.assertNotIn('dir', self.fs.readdir('/', None))

    def test_write_and_read_offset(self):
        self.fs.create('/f', 0o644)
        self.assertEqual(self.fs.write('/f', b'abcdef', 0, None), 6)
        self.assertEqual(self.fs.read('/f', 2, 2, None), b'cd')
        self.fs.write('/f', b'XY', 2, None)
        self.assertEqual(self.fs.read('/f', 100, 0, None), b'abXYef')

    def test_chunks_and_boundary(self):
        self.fs.create('/large', 0o644)
        data = bytes(range(256)) * 40
        self.fs.write('/large', data, 0, None)
        self.assertEqual(self.fs.read('/large', len(data), 0, None), data)
        self.assertEqual(self.fs.read('/large', 40, CHUNK_SIZE - 20, None),
                         data[CHUNK_SIZE - 20:CHUNK_SIZE + 20])
        with sqlite3.connect(self.path) as conn:
            count = conn.execute('SELECT COUNT(*) FROM file_data').fetchone()[0]
        self.assertEqual(count, 3)

    def test_sparse_file(self):
        self.fs.create('/sparse', 0o644)
        self.fs.write('/sparse', b'hi', CHUNK_SIZE * 3, None)
        self.assertEqual(self.fs.getattr('/sparse')['st_size'], CHUNK_SIZE * 3 + 2)
        self.assertEqual(self.fs.read('/sparse', 4, CHUNK_SIZE * 3 - 2, None), b'\x00\x00hi')
        self.assertEqual(self.fs.read('/sparse', 3, 0, None), b'\x00' * 3)

    def test_truncate_shrink_extend(self):
        self.fs.create('/f', 0o644)
        self.fs.write('/f', b'x' * (CHUNK_SIZE + 100), 0, None)
        self.fs.truncate('/f', 3)
        self.fs.truncate('/f', CHUNK_SIZE + 5)
        self.assertEqual(self.fs.read('/f', 10, 0, None), b'xxx' + b'\x00' * 7)
        self.assertEqual(self.fs.read('/f', 5, CHUNK_SIZE, None), b'\x00' * 5)

    def test_chmod_chown_utimens(self):
        self.fs.create('/f', 0o644)
        self.fs.chmod('/f', 0o600)
        self.assertEqual(self.fs.getattr('/f')['st_mode'] & 0o777, 0o600)
        self.fs.chown('/f', 1234, 5678)
        self.assertEqual(self.fs.getattr('/f')['st_uid'], 1234)
        self.assertEqual(self.fs.getattr('/f')['st_gid'], 5678)
        self.fs.chown('/f', -1, -1)
        self.assertEqual(self.fs.getattr('/f')['st_uid'], 1234)
        self.fs.utimens('/f', (1000.0, 2000.0))
        self.assertEqual(self.fs.getattr('/f')['st_atime'], 1000.0)
        self.assertEqual(self.fs.getattr('/f')['st_mtime'], 2000.0)
        self.fs.utimens('/f')
        self.assertGreater(self.fs.getattr('/f')['st_mtime'], 2000.0)

    def test_rename_directory_with_child(self):
        self.fs.mkdir('/old', 0o755)
        self.fs.create('/old/a', 0o644)
        self.fs.write('/old/a', b'data', 0, None)
        self.fs.rename('/old', '/new')
        self.assertIn('a', self.fs.readdir('/new', None))
        self.assertEqual(self.fs.read('/new/a', 10, 0, None), b'data')
        with self.assertRaises(OSError):
            self.fs.getattr('/old')

    def test_rename_file_cross_directory(self):
        self.fs.mkdir('/a', 0o755)
        self.fs.mkdir('/b', 0o755)
        self.fs.create('/a/f', 0o644)
        self.fs.rename('/a/f', '/b/g')
        self.assertIn('g', self.fs.readdir('/b', None))
        self.fs.rename('/a', '/b/a')
        self.assertIn('a', self.fs.readdir('/b', None))

    def test_errors(self):
        with self.assertRaises(OSError) as cm:
            self.fs.getattr('/missing')
        self.assertEqual(cm.exception.errno, errno.ENOENT)
        self.fs.create('/f', 0o644)
        with self.assertRaises(OSError):
            self.fs.create('/f', 0o644)
        with self.assertRaises(OSError):
            self.fs.mkdir('/f', 0o755)
        with self.assertRaises(OSError):
            self.fs.mkdir('/f/sub', 0o755)
        with self.assertRaises(OSError):
            self.fs.read('/', 2, 0, None)
        with self.assertRaises(OSError):
            self.fs.write('/', b'x', 0, None)
        with self.assertRaises(OSError):
            self.fs.open('/', os.O_RDONLY)
        with self.assertRaises(OSError):
            self.fs.readdir('/f', None)
        with self.assertRaises(OSError):
            self.fs.unlink('/')
        with self.assertRaises(OSError):
            self.fs.rmdir('/')
        with self.assertRaises(OSError):
            self.fs.rename('/', '/new')
        with self.assertRaises(OSError):
            self.fs.rename('/f', '/')
        with self.assertRaises(OSError):
            self.fs.truncate('/f', -1)
        with self.assertRaises(OSError):
            self.fs.rmdir('/f')

    def test_rename_conflicts(self):
        self.fs.mkdir('/d', 0o755)
        self.fs.mkdir('/d/sub', 0o755)
        self.fs.create('/file', 0o644)
        with self.assertRaises(OSError):
            self.fs.rename('/d', '/d/sub/nested')
        with self.assertRaises(OSError):
            self.fs.rename('/file', '/d')

    def test_persistence(self):
        self.fs.create('/file', 0o644)
        self.fs.write('/file', b'persist', 0, None)
        again = SQLiteFS(Database(self.path))
        self.assertEqual(again.read('/file', 7, 0, None), b'persist')

    def test_upgrade_old_database(self):
        old = os.path.join(self.temp.name, 'old.db')
        conn = sqlite3.connect(old)
        conn.execute('''CREATE TABLE files (id INTEGER PRIMARY KEY, path TEXT UNIQUE,
            mode INTEGER, uid INTEGER, gid INTEGER, size INTEGER, atime REAL,
            mtime REAL, ctime REAL, nlink INTEGER)''')
        conn.execute('''CREATE TABLE file_data (file_id INTEGER PRIMARY KEY,
            data BLOB, FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE)''')
        conn.execute('INSERT INTO files VALUES (1, ?, ?, 1, 1, 5000, 0, 0, 0, 1)',
                     ('/legacy', stat.S_IFREG | 0o644))
        conn.execute('INSERT INTO file_data VALUES (1, ?)', (b'Z' * 5000,))
        conn.commit()
        conn.close()
        upgraded = SQLiteFS(Database(old))
        self.assertEqual(upgraded.read('/legacy', 5000, 0, None), b'Z' * 5000)
        self.assertTrue(upgraded.getattr('/legacy')['st_size'] == 5000)


if __name__ == '__main__':
    unittest.main()
