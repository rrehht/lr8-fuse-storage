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
    keys = []

    # Sequential Write: 20 файлов по 1 MB
    data = os.urandom(1024 * 1024)

    def sequential_write(i):
        key = f"{prefix}/sequential/{i}.bin"
        backend.put(key, data)
        keys.append(key)
        return len(data)

    results.append(measure(
        backend, "Sequential Write",
        [lambda i=i: sequential_write(i) for i in range(100)]
    ))

    # Sequential Read: те же файлы
    results.append(measure(
        backend, "Sequential Read",
        [
            lambda i=i: len(
                backend.get(f"{prefix}/sequential/{i}.bin")
            )
            for i in range(100)
        ]
    ))

    # Random I/O: случайное чтение блоков по 4 KB
    # Для всех решений используется одинаковый набор смещений
    rng = np.random.default_rng(42)
    offsets = rng.integers(0, 256, size=100) * 4096
    key = f"{prefix}/sequential/0.bin"

    results.append(measure(
        backend, "Random I/O",
        [
            lambda offset=int(offset): len(
                backend.read_range(key, offset, 4096)
            )
            for offset in offsets
        ]
    ))

    # Small Files: создание 100 файлов по 4 KB
    small = os.urandom(4096)

    def small_write(i):
        key = f"{prefix}/small/{i}.bin"
        backend.put(key, small)
        keys.append(key)
        return len(small)

    results.append(measure(
        backend, "Small Files",
        [lambda i=i: small_write(i) for i in range(1000)]
    ))

    # Очистка после теста
    for key in reversed(keys):
        try:
            backend.delete(key)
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
