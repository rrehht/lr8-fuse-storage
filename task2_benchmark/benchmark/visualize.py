import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

OUTPUT = Path("results")
data = json.loads((OUTPUT / "results.json").read_text(encoding="utf-8"))

backends = ["s3fs", "goofys", "boto3"]
workloads = [
    "Sequential Write",
    "Sequential Read",
    "Random I/O",
    "Small Files",
]

backend_colors = {
    "s3fs": "#4e79a7",
    "goofys": "#f28e2b",
    "boto3": "#59a14f",
}


def select(backend, workload, metric):
    return next(
        r[metric] for r in data
        if r["backend"] == backend and r["workload"] == workload
    )


def add_value_labels(ax, bars, fmt="{:.2f}", fontsize=8):
    ymax = ax.get_ylim()[1]
    offset = ymax * 0.02
    for bar in bars:
        h = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + offset,
            fmt.format(h),
            ha="center",
            va="bottom",
            fontsize=fontsize,
            rotation=0
        )


def draw_per_workload_panels(metric, title, filename, ylabel, fmt="{:.2f}"):
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    axes = axes.flatten()

    for ax, workload in zip(axes, workloads):
        values = [select(b, workload, metric) for b in backends]
        bars = ax.bar(
            backends,
            values,
            color=[backend_colors[b] for b in backends]
        )

        max_val = max(values)
        upper = max_val * 1.22 if max_val > 0 else 1
        ax.set_ylim(0, upper)
        ax.set_title(workload)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        add_value_labels(ax, bars, fmt=fmt)

    fig.suptitle(title, fontsize=14)
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(OUTPUT / filename, dpi=200)
    plt.close(fig)


def draw_latency_panels(filename):
    latency_metrics = [
        ("latency_avg_ms", "Average"),
        ("latency_p95_ms", "P95"),
        ("latency_p99_ms", "P99"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(16, 5))

    for ax, (metric, metric_title) in zip(axes, latency_metrics):
        x = list(range(len(workloads)))
        width = 0.22

        all_values = []
        bars_all = []

        for i, backend in enumerate(backends):
            values = [select(backend, w, metric) for w in workloads]
            all_values.extend(values)

            bars = ax.bar(
                [p + (i - 1) * width for p in x],
                values,
                width=width,
                label=backend,
                color=backend_colors[backend]
            )
            bars_all.extend(bars)

        ax.set_xticks(x)
        ax.set_xticklabels(workloads, rotation=20, ha="right")
        ax.set_title(metric_title)
        ax.set_ylabel("ms")
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        ax.legend()

        max_val = max(all_values)
        ax.set_ylim(0, max_val * 1.18 if max_val > 0 else 1)
        add_value_labels(ax, bars_all, fmt="{:.2f}", fontsize=7)

    fig.suptitle("Latency Comparison", fontsize=14)
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(OUTPUT / filename, dpi=200)
    plt.close(fig)


def write_report():
    lines = [
        "# Задание 2. Сравнение производительности S3",
        "",
        "## 1. Введение",
        "Сравнение s3fs, goofys и прямого S3 API (boto3).",
        "",
        "## 2. Методология",
        "Стенд: GitHub Codespaces, локальный MinIO.",
        'Sequential Write: запись 100 файлов по 1 MiB. Sequential Read: чтение 100 отдельных объектов по 1 MiB, подготовленных через boto3.',
        'Random I/O: по одному случайному блоку 4 KiB из каждого из 100 отдельных объектов по 1 MiB (seed = 42).',
        "Small Files: создание 1000 файлов по 4 KiB.",
        'Подготовка и очистка вне замеров, уникальные ключи, проверка размера чтения. Один запуск; кэширование сервера и ОС не исключено. Измеряются throughput (MiB/s), IOPS, latency avg/p95/p99.',
        "",
        "## 3. Результаты",
        "",
        "| Backend | Workload | MiB/s | IOPS | Avg ms | P95 ms | P99 ms | Errors |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]

    for r in data:
        lines.append(
            f"| {r['backend']} | {r['workload']} | "
            f"{r['throughput_mbps']:.3f} | {r['iops']:.3f} | "
            f"{r['latency_avg_ms']:.3f} | {r['latency_p95_ms']:.3f} | "
            f"{r['latency_p99_ms']:.3f} | {r['errors']} |"
        )

    lines += [
        "",
        "## 4. Средние задержки",
        "",
        "| Workload | s3fs | goofys | boto3 |",
        "|---|---:|---:|---:|",
    ]

    for workload in workloads:
        s3fs = select("s3fs", workload, "latency_avg_ms")
        goofys = select("goofys", workload, "latency_avg_ms")
        boto3 = select("boto3", workload, "latency_avg_ms")
        lines.append(
            f"| {workload} | {s3fs:.3f} | {goofys:.3f} | {boto3:.3f} |"
        )

    lines += [
        "",
        "![Throughput](throughput.png)",
        "",
        "![IOPS](iops.png)",
        "",
        "![Latency](latency.png)",
        "",
        "## 5. Анализ",
        *[f"- {w}: лучший throughput у {max((r for r in data if r['workload'] == w), key=lambda r: r['throughput_mbps'])['backend']} (при отсутствии ошибок)." if all(r['errors'] == 0 for r in data if r['workload'] == w) else f"- {w}: есть ошибки, сравнение ограничено." for w in workloads],
        'Результаты зависят от условий стенда; влияние клиентского кэша уменьшено, но серверный и системный кэш не исключены. Межзапусковый разброс не оценивался.',
        '- s3fs стремится к более полной POSIX-совместимости; дополнительные операции могут увеличивать накладные расходы.',
        "",
        "## 6. Рекомендации",
        "- boto3 — для приложений с прямой работой через S3 API.",
        "- s3fs — если нужен файловый интерфейс и более полная POSIX-совместимость.",
        "- goofys — если важна производительность и допустима неполная POSIX-совместимость.",
    ]

    (OUTPUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


draw_per_workload_panels(
    metric="throughput_mbps",
    title="Throughput Comparison by Workload",
    filename="throughput.png",
    ylabel="MiB/s",
    fmt="{:.3f}"
)

draw_per_workload_panels(
    metric="iops",
    title="IOPS Comparison by Workload",
    filename="iops.png",
    ylabel="IOPS",
    fmt="{:.2f}"
)

draw_latency_panels("latency.png")
write_report()

print("Готово: обновлены throughput.png, iops.png, latency.png и REPORT.md")