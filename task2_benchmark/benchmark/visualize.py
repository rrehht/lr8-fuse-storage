import json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path


OUTPUT = Path("results")
data = json.loads((OUTPUT / "results.json").read_text())

backends = ["s3fs", "goofys", "boto3"]
workloads = [
    "Sequential Write",
    "Sequential Read",
    "Random I/O",
    "Small Files"
]


def select(backend, workload, metric):
    return next(
        r[metric] for r in data
        if r["backend"] == backend
        and r["workload"] == workload
    )


def grouped_chart(metric, title, filename, ylabel):
    x = np.arange(len(workloads))
    width = 0.25

    plt.figure(figsize=(11, 6))

    for i, backend in enumerate(backends):
        values = [
            select(backend, w, metric)
            for w in workloads
        ]
        plt.bar(
            x + (i - 1) * width,
            values,
            width,
            label=backend
        )

    plt.xticks(x, workloads, rotation=15)
    plt.ylabel(ylabel)
    plt.title(title)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUTPUT / filename, dpi=150)
    plt.close()


grouped_chart(
    "throughput_mbps",
    "Throughput Comparison",
    "throughput.png",
    "MB/s"
)

grouped_chart(
    "iops",
    "IOPS Comparison",
    "iops.png",
    "Operations/sec"
)

# Latency avg, p95, p99 для каждого backend
fig, axes = plt.subplots(1, 3, figsize=(15, 5))
metrics = [
    ("latency_avg_ms", "Average"),
    ("latency_p95_ms", "P95"),
    ("latency_p99_ms", "P99")
]

for ax, (metric, title) in zip(axes, metrics):
    x = np.arange(len(workloads))
    for i, backend in enumerate(backends):
        values = [
            select(backend, w, metric)
            for w in workloads
        ]
        ax.bar(
            x + (i - 1) * 0.25,
            values, 0.25, label=backend
        )

    ax.set_xticks(x)
    ax.set_xticklabels(workloads, rotation=35, ha="right")
    ax.set_title(title)
    ax.set_ylabel("Milliseconds")
    ax.legend()

plt.tight_layout()
plt.savefig(OUTPUT / "latency.png", dpi=150)
plt.close()

# Отчёт с фактическими результатами
lines = [
    "# Задание 2. Сравнение производительности S3",
    "",
    "## 1. Введение",
    "Сравнение s3fs, goofys и native S3 API (boto3).",
    "",
    "## 2. Методология",
    "Стенд: GitHub Codespaces, локальный MinIO.",
    "Sequential Write/Read: 20 файлов по 1 MB.",
    "Random I/O: 100 случайных чтений блоков по 4 KB.",
    "Small Files: создание 100 файлов по 4 KB.",
    "Измеряются throughput, IOPS, latency avg/p95/p99.",
    "",
    "## 3. Результаты",
    "",
    "| Backend | Workload | MB/s | IOPS | Avg ms | P95 ms | P99 ms | Errors |",
    "|---|---|---:|---:|---:|---:|---:|---:|"
]

for r in data:
    lines.append(
        f"| {r['backend']} | {r['workload']} | "
        f"{r['throughput_mbps']} | {r['iops']} | "
        f"{r['latency_avg_ms']} | "
        f"{r['latency_p95_ms']} | "
        f"{r['latency_p99_ms']} | {r['errors']} |"
    )

lines += [
    "",
    "![Throughput](throughput.png)",
    "",
    "![IOPS](iops.png)",
    "",
    "![Latency](latency.png)",
    "",
    "## 4. Анализ",
    "Результаты зависят от накладных расходов FUSE, "
    "сетевых запросов, кэширования и особенностей API.",
]

for workload in workloads:
    subset = [
        r for r in data
        if r["workload"] == workload
    ]
    if all(r["errors"] == 0 for r in subset):
        metric = (
            "throughput_mbps"
            if workload.startswith("Sequential")
            else "iops"
        )
        best = max(subset, key=lambda r: r[metric])
        lines.append(
            f"- {workload}: лучший результат по "
            f"{metric} у {best['backend']} "
            f"({best[metric]})."
        )
    else:
        lines.append(
            f"- {workload}: есть ошибки, "
            "сравнение требует повторного запуска."
        )

lines += [
    "",
    "## 5. Рекомендации",
    "- boto3 — для приложений с прямой работой через S3 API.",
    "- s3fs — когда нужен файловый интерфейс и POSIX-функции.",
    "- goofys — когда важна производительность "
    "и допустима неполная POSIX-совместимость.",
    "",
    "Выводы по скорости основаны на измерениях выше."
]

(OUTPUT / "REPORT.md").write_text(
    "\n".join(lines), encoding="utf-8"
)

print("Готово: 3 графика и REPORT.md")
