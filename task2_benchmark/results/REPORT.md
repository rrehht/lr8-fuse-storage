# Задание 2. Сравнение производительности S3

## 1. Введение
Сравнение s3fs, goofys и native S3 API (boto3).

## 2. Методология
Стенд: GitHub Codespaces, локальный MinIO.
Sequential Write/Read: 20 файлов по 1 MB.
Random I/O: 100 случайных чтений блоков по 4 KB.
Small Files: создание 100 файлов по 4 KB.
Измеряются throughput, IOPS, latency avg/p95/p99.

## 3. Результаты

| Backend | Workload | MB/s | IOPS | Avg ms | P95 ms | P99 ms | Errors |
|---|---|---:|---:|---:|---:|---:|---:|
| s3fs | Sequential Write | 35.191 | 35.191 | 28.413 | 32.962 | 42.499 | 0 |
| s3fs | Sequential Read | 172.042 | 172.042 | 5.811 | 10.516 | 12.468 | 0 |
| s3fs | Random I/O | 1.039 | 266.104 | 3.756 | 5.794 | 6.015 | 0 |
| s3fs | Small Files | 0.637 | 162.946 | 6.135 | 8.953 | 16.418 | 0 |
| goofys | Sequential Write | 34.267 | 34.267 | 29.178 | 32.977 | 38.559 | 0 |
| goofys | Sequential Read | 1654.509 | 1654.509 | 0.603 | 1.082 | 1.319 | 0 |
| goofys | Random I/O | 16.883 | 4322.033 | 0.23 | 0.246 | 0.433 | 0 |
| goofys | Small Files | 0.804 | 205.778 | 4.858 | 5.3 | 5.854 | 0 |
| boto3 | Sequential Write | 41.719 | 41.719 | 23.968 | 26.815 | 30.384 | 0 |
| boto3 | Sequential Read | 296.723 | 296.723 | 3.369 | 4.048 | 4.601 | 0 |
| boto3 | Random I/O | 1.349 | 345.279 | 2.895 | 4.366 | 13.51 | 0 |
| boto3 | Small Files | 0.914 | 234.003 | 4.273 | 4.841 | 6.468 | 0 |

![Throughput](throughput.png)

![IOPS](iops.png)

![Latency](latency.png)

## 4. Анализ
Результаты зависят от накладных расходов FUSE, сетевых запросов, кэширования и особенностей API.
- Sequential Write: лучший результат по throughput_mbps у boto3 (41.719).
- Sequential Read: лучший результат по throughput_mbps у goofys (1654.509).
- Random I/O: лучший результат по iops у goofys (4322.033).
- Small Files: лучший результат по iops у boto3 (234.003).

## 5. Рекомендации
- boto3 — для приложений с прямой работой через S3 API.
- s3fs — когда нужен файловый интерфейс и POSIX-функции.
- goofys — когда важна производительность и допустима неполная POSIX-совместимость.

Выводы по скорости основаны на измерениях выше.