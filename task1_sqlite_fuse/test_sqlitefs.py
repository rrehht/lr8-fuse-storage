import unittest
import tempfile
import os
import stat
from database import Database
from sqlitefs import SQLiteFS


class TestSQLiteFS(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp.name, "test.db")
        self.fs = SQLiteFS(Database(self.db_path))

    def tearDown(self):
        self.temp.cleanup()

    def test_root(self):
        attr = self.fs.getattr("/")
        self.assertTrue(stat.S_ISDIR(attr["st_mode"]))

    def test_create(self):
        self.fs.create("/test.txt", 0o644)
        attr = self.fs.getattr("/test.txt")
        self.assertTrue(stat.S_ISREG(attr["st_mode"]))

    def test_write_read(self):
        self.fs.create("/test.txt", 0o644)
        self.fs.write("/test.txt", b"Hello FUSE", 0, 0)
        data = self.fs.read("/test.txt", 100, 0, 0)
        self.assertEqual(data, b"Hello FUSE")

    def test_offset(self):
        self.fs.create("/test.txt", 0o644)
        self.fs.write("/test.txt", b"Hello World", 0, 0)
        self.assertEqual(
            self.fs.read("/test.txt", 5, 6, 0),
            b"World"
        )

    def test_unlink(self):
        self.fs.create("/test.txt", 0o644)
        self.fs.unlink("/test.txt")
        self.assertNotIn("test.txt", self.fs.readdir("/", None))

    def test_mkdir(self):
        self.fs.mkdir("/folder", 0o755)
        self.assertTrue(
            stat.S_ISDIR(self.fs.getattr("/folder")["st_mode"])
        )

    def test_readdir(self):
        self.fs.mkdir("/folder", 0o755)
        self.fs.create("/folder/file.txt", 0o644)
        self.assertIn(
            "file.txt", self.fs.readdir("/folder", None)
        )
        self.assertNotIn(
            "file.txt", self.fs.readdir("/", None)
        )

    def test_rmdir(self):
        self.fs.mkdir("/folder", 0o755)
        self.fs.rmdir("/folder")
        self.assertNotIn("folder", self.fs.readdir("/", None))

    def test_truncate(self):
        self.fs.create("/test.txt", 0o644)
        self.fs.write("/test.txt", b"123456", 0, 0)
        self.fs.truncate("/test.txt", 3)
        self.assertEqual(
            self.fs.read("/test.txt", 100, 0, 0),
            b"123"
        )

    def test_persistence(self):
        self.fs.create("/saved.txt", 0o644)
        self.fs.write("/saved.txt", b"Saved data", 0, 0)

        new_fs = SQLiteFS(Database(self.db_path))
        self.assertEqual(
            new_fs.read("/saved.txt", 100, 0, 0),
            b"Saved data"
        )


if __name__ == "__main__":
    unittest.main()
