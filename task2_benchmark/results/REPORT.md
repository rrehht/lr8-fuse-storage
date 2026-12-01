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
| s3fs | Sequential Write | 28.908 | 28.908 | 34.589 | 46.399 | 61.745 | 0 |
| s3fs | Sequential Read | 172.979 | 172.979 | 5.779 | 9.752 | 13.297 | 0 |
| s3fs | Random I/O | 0.982 | 251.311 | 3.977 | 5.832 | 9.756 | 0 |
| s3fs | Small Files | 0.611 | 156.4 | 6.391 | 9.138 | 16.138 | 0 |
| goofys | Sequential Write | 35.458 | 35.458 | 28.197 | 31.987 | 45.866 | 0 |
| goofys | Sequential Read | 2435.585 | 2435.585 | 0.409 | 0.576 | 0.91 | 0 |
| goofys | Random I/O | 22.743 | 5822.314 | 0.171 | 0.225 | 0.746 | 0 |
| goofys | Small Files | 0.738 | 188.834 | 5.294 | 7.962 | 13.095 | 0 |
| boto3 | Sequential Write | 41.578 | 41.578 | 24.05 | 30.629 | 43.642 | 0 |
| boto3 | Sequential Read | 272.374 | 272.374 | 3.67 | 4.418 | 5.433 | 0 |
| boto3 | Random I/O | 1.307 | 334.653 | 2.987 | 4.391 | 10.339 | 0 |
| boto3 | Small Files | 0.839 | 214.835 | 4.654 | 6.512 | 9.408 | 0 |

![Throughput](throughput.png)

![IOPS](iops.png)

![Latency](latency.png)

## 4. Анализ
Результаты зависят от накладных расходов FUSE, сетевых запросов, кэширования и особенностей API.
- Sequential Write: лучший результат по throughput_mbps у boto3 (41.578).
- Sequential Read: лучший результат по throughput_mbps у goofys (2435.585).
- Random I/O: лучший результат по iops у goofys (5822.314).
- Small Files: лучший результат по iops у boto3 (214.835).

## 5. Рекомендации
- boto3 — для приложений с прямой работой через S3 API.
- s3fs — когда нужен файловый интерфейс и POSIX-функции.
- goofys — когда важна производительность и допустима неполная POSIX-совместимость.

Выводы по скорости основаны на измерениях выше.