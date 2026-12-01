import json
import time
import shutil
import hashlib
import threading
import shlex
from pathlib import Path
from dataclasses import dataclass, asdict
from enum import Enum


class StorageTier(Enum):
    HOT = "hot"
    WARM = "warm"
    COLD = "cold"


@dataclass
class FileMetadata:
    filename: str
    tier: str
    size: int
    created_at: float
    last_accessed: float
    access_count: int
    checksum: str


class HybridStorageManager:
    def __init__(self):
        self.paths = {
            StorageTier.HOT.value: Path("/data/hot"),
            StorageTier.WARM.value: Path("/data/warm"),
            StorageTier.COLD.value: Path("/data/cold"),
        }
        self.state_file = Path("/data/state/metadata.json")
        self.lock = threading.RLock()

        for path in self.paths.values():
            path.mkdir(parents=True, exist_ok=True)

        if self.state_file.exists():
            raw = json.loads(self.state_file.read_text())
            self.metadata = {
                name: FileMetadata(**value)
                for name, value in raw.items()
            }
        else:
            self.metadata = {}

    def _save(self):
        data = {
            name: asdict(meta)
            for name, meta in self.metadata.items()
        }
        temp = self.state_file.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=2))
        temp.replace(self.state_file)

    def _path(self, filename, tier):
        if not filename or filename in (".", ".."):
            raise ValueError("Недопустимое имя файла")
        if Path(filename).name != filename:
            raise ValueError("Используйте имя без пути")
        return self.paths[tier] / filename

    def put(self, filename, data):
        with self.lock:
            now = time.time()
            path = self._path(filename, "hot")

            if filename in self.metadata:
                old_tier = self.metadata[filename].tier
                old_path = self._path(filename, old_tier)
                if old_path != path:
                    old_path.unlink()

            path.write_bytes(data)

            self.metadata[filename] = FileMetadata(
                filename=filename,
                tier="hot",
                size=len(data),
                created_at=now,
                last_accessed=now,
                access_count=1,
                checksum=hashlib.sha256(data).hexdigest()
            )
            self._save()
            print(f"Saved: {filename} -> HOT")

    def _move(self, filename, target):
        meta = self.metadata[filename]
        source = self._path(filename, meta.tier)
        destination = self._path(filename, target)

        shutil.copyfile(source, destination)

        checksum = hashlib.sha256(
            destination.read_bytes()
        ).hexdigest()

        if checksum != meta.checksum:
            destination.unlink()
            raise ValueError("Checksum mismatch")

        source.unlink()
        meta.tier = target
        self._save()
        print(f"Migrated: {filename} -> {target.upper()}")

    def get(self, filename):
        with self.lock:
            if filename not in self.metadata:
                print("File not found")
                return

            meta = self.metadata[filename]

            if meta.tier != "hot":
                self._move(filename, "hot")

            data = self._path(filename, "hot").read_bytes()
            meta.last_accessed = time.time()
            meta.access_count += 1
            self._save()

            print(data.decode("utf-8", errors="replace"))

    def migrate(self):
        with self.lock:
            now = time.time()

            for filename, meta in list(self.metadata.items()):
                age_days = (
                    now - meta.last_accessed
                ) / 86400

                if meta.tier == "hot" and age_days > 7:
                    self._move(filename, "warm")

                elif meta.tier == "warm" and age_days > 30:
                    self._move(filename, "cold")

    def status(self):
        with self.lock:
            print("\nFile              Tier     Size    Accesses")
            print("-" * 50)

            for meta in self.metadata.values():
                print(
                    f"{meta.filename:<17} "
                    f"{meta.tier:<8} "
                    f"{meta.size:<7} "
                    f"{meta.access_count}"
                )

            if not self.metadata:
                print("Storage is empty")

    def monitor(self):
        with self.lock:
            print("\nStorage Monitoring")
            print("Tier    Files    Size (bytes)")
            print("-" * 32)

            for tier in ("hot", "warm", "cold"):
                files = [
                    m for m in self.metadata.values()
                    if m.tier == tier
                ]
                total_size = sum(m.size for m in files)
                print(f"{tier.upper():<8}{len(files):<9}{total_size}")

            print("Total files:", len(self.metadata))

    def age(self, filename, days):
        # Ускоренная демонстрация политики миграции
        with self.lock:
            if filename not in self.metadata:
                print("File not found")
                return

            self.metadata[filename].last_accessed = (
                time.time() - days * 86400
            )
            self._save()
            print(f"Simulated inactivity: {days} days")


def main():
    manager = HybridStorageManager()

    # Автоматическая проверка миграции каждые 30 секунд
    def migration_worker():
        while True:
            try:
                manager.migrate()
            except Exception as e:
                print("Migration error:", e)
            time.sleep(30)

    threading.Thread(
        target=migration_worker, daemon=True
    ).start()

    print("Hybrid Storage Ready")
    print("Commands: put, get, status, monitor, migrate, age, exit")

    while True:
        try:
            line = input("> ").strip()
            if not line:
                continue

            parts = shlex.split(line)
            command = parts[0]

            if command == "put" and len(parts) >= 3:
                manager.put(
                    parts[1],
                    " ".join(parts[2:]).encode()
                )

            elif command == "get" and len(parts) == 2:
                manager.get(parts[1])

            elif command == "status":
                manager.status()

            elif command == "monitor":
                manager.monitor()

            elif command == "migrate":
                manager.migrate()
                print("Migration check completed")

            elif command == "age" and len(parts) == 3:
                manager.age(parts[1], float(parts[2]))

            elif command in ("exit", "quit"):
                break

            else:
                print("Unknown command")

        except (ValueError, OSError) as e:
            print("Error:", e)
        except (EOFError, KeyboardInterrupt):
            break


if __name__ == "__main__":
    main()
