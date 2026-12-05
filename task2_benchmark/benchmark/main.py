import json
import os
import time
import uuid
import numpy as np
from pathlib import Path

from benchmark.backends import FilesystemBackend, S3Backend


RESULTS = Path("results")
RESULTS.mkdir(exist_ok=True)


def measure(backend, workload, operations):
    latencies = []
    total_bytes = 0
    errors = 0

    start_total = time.perf_counter()

    for operation in operations:
        start = time.perf_counter()
        try:
            processed = operation()
            total_bytes += processed
            latencies.append(
                (time.perf_counter() - start) * 1000
            )
        except Exception as e:
            errors += 1
            print(f"Ошибка {backend.name}: {e}")

    elapsed = time.perf_counter() - start_total
    count = len(latencies)

    result = {
        "backend": backend.name,
        "workload": workload,
        "throughput_mbps": round(
            total_bytes / 1048576 / elapsed, 3
        ),
        "iops": round(count / elapsed, 3),
        "latency_avg_ms": round(
            float(np.mean(latencies)), 3
        ) if count else 0,
        "latency_p95_ms": round(
            float(np.percentile(latencies, 95)), 3
        ) if count else 0,
        "latency_p99_ms": round(
            float(np.percentile(latencies, 99)), 3
        ) if count else 0,
        "errors": errors,
        "completed": count
    }

    print(
        f"{backend.name:8} {workload:20} "
        f"{result['throughput_mbps']:8.2f} MB/s "
        f"{result['iops']:8.2f} IOPS "
        f"errors={errors}"
    )
    return result


def run_backend(backend):
    results = []
    prefix = "lab8-" + uuid.uuid4().hex
    data = os.urandom(1024 * 1024)
    small = os.urandom(4096)
    preparation = S3Backend()

    write_keys = [
        f"{prefix}/sequential/{i}.bin"
        for i in range(100)
    ]
    read_keys = [
        f"{prefix}-read/{i}.bin"
        for i in range(100)
    ]
    random_keys = [
        f"{prefix}-random/{i}.bin"
        for i in range(100)
    ]
    small_keys = [
        f"{prefix}/small/{i}.bin"
        for i in range(1000)
    ]

    rng = np.random.default_rng(42)
    offsets = rng.integers(0, 256, size=100) * 4096

    def write(key, payload):
        backend.put(key, payload)
        return len(payload)

    def checked_size(payload, expected):
        if len(payload) != expected:
            raise IOError(
                f"Expected {expected} bytes, got {len(payload)}"
            )
        return len(payload)

    try:
        # Подготовка объектов через S3 API вне замеров
        for key in read_keys + random_keys:
            preparation.put(key, data)

        # Sequential Write: 100 файлов по 1 MiB
        results.append(measure(
            backend, "Sequential Write",
            [
                lambda key=key: write(key, data)
                for key in write_keys
            ]
        ))

        # Sequential Read: чтение новых для клиента объектов
        results.append(measure(
            backend, "Sequential Read",
            [
                lambda key=key: checked_size(
                    backend.get(key), len(data)
                )
                for key in read_keys
            ]
        ))

        # Random I/O: один случайный блок из каждого объекта
        results.append(measure(
            backend, "Random I/O",
            [
                lambda key=key, offset=int(offset): checked_size(
                    backend.read_range(key, offset, 4096), 4096
                )
                for key, offset in zip(random_keys, offsets)
            ]
        ))

        # Small Files: 1000 файлов по 4 KiB
        results.append(measure(
            backend, "Small Files",
            [
                lambda key=key: write(key, small)
                for key in small_keys
            ]
        ))

    finally:
        # Очистка тестовых объектов вне замеров
        for key in write_keys + read_keys + random_keys + small_keys:
            try:
                preparation.delete(key)
            except Exception as e:
                print(f"Ошибка очистки {key}: {e}")

    return results


def main():
    backends = [
        FilesystemBackend(
            "s3fs", os.path.expanduser("~/s3fs_mount_new")
        ),
        FilesystemBackend(
            "goofys", os.path.expanduser("~/goofys_mount_new")
        ),
        S3Backend()
    ]

    all_results = []

    for backend in backends:
        print(f"\n=== {backend.name} ===")
        all_results.extend(run_backend(backend))

    with open(RESULTS / "results.json", "w") as f:
        json.dump(all_results, f, indent=2)

    print("\nРезультаты сохранены: results/results.json")


if __name__ == "__main__":
    main()
