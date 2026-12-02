# Лабораторная работа № 8
## FUSE-файловые системы и гибридное хранилище данных

Проект посвящён разработке пользовательской файловой системы на основе SQLite, сравнению производительности способов доступа к S3-совместимому хранилищу и реализации многоуровневого хранения данных.

## Цель работы

Изучить FUSE, реализовать файловые операции с хранением данных в SQLite, сравнить s3fs, goofys и boto3, исследовать миграцию файлов между уровнями HOT, WARM и COLD.

## Структура проекта

```text
lr8-fuse-storage/
├── task1_sqlite_fuse/
│   ├── database.py
│   ├── sqlitefs.py
│   └── test_sqlitefs.py
├── task2_benchmark/
│   ├── benchmark/
│   │   ├── __init__.py
│   │   ├── backends.py
│   │   ├── main.py
│   │   └── visualize.py
│   ├── results/
│   │   ├── results.json
│   │   ├── REPORT.md
│   │   ├── throughput.png
│   │   ├── iops.png
│   │   └── latency.png
│   └── docker-compose.yml
├── task3_hybrid_storage/
│   ├── app/hybrid_storage.py
│   ├── scripts/s3fs-entrypoint.sh
│   ├── Dockerfile.s3fs
│   ├── docker-compose.yml
│   └── ARCHITECTURE.md
├── FUSE_Lab_Guide.docx
├── .gitignore
└── README.md
```

## Подготовка окружения

Работа выполнялась в GitHub Codespaces (Linux). Необходимы Python 3, Docker с Docker Compose и доступ к `/dev/fuse`. Для установки системных пакетов нужны права `sudo`.

Из корневого каталога репозитория:

```bash
sudo apt-get update
sudo apt-get install -y fuse libfuse-dev python3-venv sqlite3 s3fs wget
python3 -m venv .venv
source .venv/bin/activate
python -m pip install fusepy coverage boto3 matplotlib numpy
ls -l /dev/fuse
```

Для второго задания на Linux x86_64 также требуется goofys:

```bash
wget -O /tmp/goofys https://github.com/kahing/goofys/releases/download/v0.24.0/goofys
sudo install -m 755 /tmp/goofys /usr/local/bin/goofys
```

В каждом новом терминале активируйте `.venv` из корня проекта. Базы данных и виртуальное окружение не входят в репозиторий. При создании нового Codespaces их необходимо восстановить.

Задания 2 и 3 используют одинаковые порты MinIO (9000 и 9001), поэтому их контейнеры следует запускать по очереди. Учётные данные MinIO в примерах предназначены только для локального учебного стенда; не публикуйте его порты в открытом доступе.

## Задание 1. Файловая система FUSE поверх SQLite

Метаданные файлов и каталогов хранятся в таблице `files`, содержимое файлов — в таблице `file_data` в виде BLOB-чанков по 4096 байт. Пользователь работает с файловой системой через стандартные команды Linux.

Реализованы `create`, `unlink`, `read`, `write`, `mkdir`, `rmdir`, `getattr`, `readdir`, а также `chmod`, `chown`, `rename`, `truncate`, `utimens`. Поддерживаются чтение и запись со смещением, разреженные файлы и сохранение данных между монтированиями.

### Тестирование

Из корня проекта с активированным окружением:

```bash
cd task1_sqlite_fuse
python -m coverage run --source=database,sqlitefs -m unittest -v test_sqlitefs.py
python -m coverage report -m
```

Результат зафиксированного запуска: **14 из 14 тестов успешно пройдены**, покрытие кода — **97%** (`database.py` — 100%, `sqlitefs.py` — 96%).

### Монтирование и проверка

В первом терминале, в каталоге `task1_sqlite_fuse`:

```bash
mkdir -p ~/sqlitefs_mount
python sqlitefs.py ~/sqlitefs_mount --database test.db --foreground
```

Во втором терминале, также в каталоге `task1_sqlite_fuse`:

```bash
mountpoint ~/sqlitefs_mount && \
  head -c 10240 /dev/urandom > ~/sqlitefs_mount/chunks_demo.bin
sqlite3 -readonly -header -column test.db \
  'SELECT id, path, size FROM files;'
sqlite3 -readonly -header -column test.db \
  "SELECT files.path, chunk_index, length(file_data.data) AS bytes
   FROM file_data JOIN files ON files.id = file_data.file_id
   WHERE files.path = '/chunks_demo.bin' ORDER BY chunk_index;"
```

Экспериментально подтверждено, что файл размером 10 240 байт состоит из трёх чанков: 4096, 4096 и 2048 байт. При переименовании, изменении прав и времени доступа/модификации SHA-256 содержимого осталась неизменной. Повторное монтирование с той же базой подтвердило персистентность данных.

Завершение работы (из каталога вне точки монтирования):

```bash
fusermount -u ~/sqlitefs_mount
```

## Задание 2. Сравнение производительности S3

Сравниваются три интерфейса доступа к одному бакету `benchmark` локального MinIO: s3fs и goofys через FUSE, boto3 через прямой S3 API. В `backends.py` реализован общий интерфейс операций `put`, `get`, `read_range`, `delete`.

### Сценарии нагрузки

| Сценарий | Параметры |
|---|---|
| Sequential Write | Запись 100 файлов по 1 MiB |
| Sequential Read | Чтение тех же 100 файлов |
| Random I/O | 100 случайных чтений блоков по 4 KiB из файла 1 MiB; одинаковые смещения для всех решений |
| Small Files | Создание 1000 файлов по 4 KiB |

Метрики: throughput (MiB/s), IOPS, задержки Average/P95/P99 (мс), количество зарегистрированных ошибок. Ключ `throughput_mbps` в JSON сохранён для совместимости с кодом; расчёт производится в MiB/s (1 MiB = 1 048 576 байт).

### Запуск MinIO и монтирование

Из корня проекта с активированным окружением:

```bash
cd task2_benchmark
docker compose up -d
curl -f http://localhost:9000/minio/health/live
```

После готовности MinIO выполните:

```bash
docker compose exec minio mc alias set local http://localhost:9000 minioadmin minioadmin123
docker compose exec minio mc mb --ignore-existing local/benchmark

mkdir -p ~/s3fs_mount_new ~/goofys_mount_new
printf '%s\n' 'minioadmin:minioadmin123' > ~/.passwd-s3fs
chmod 600 ~/.passwd-s3fs

s3fs benchmark ~/s3fs_mount_new \
  -o passwd_file=$HOME/.passwd-s3fs \
  -o url=http://localhost:9000 \
  -o use_path_request_style

export AWS_ACCESS_KEY_ID=minioadmin
export AWS_SECRET_ACCESS_KEY=minioadmin123
goofys --endpoint http://localhost:9000 benchmark ~/goofys_mount_new

mountpoint ~/s3fs_mount_new
mountpoint ~/goofys_mount_new
findmnt -T ~/s3fs_mount_new
findmnt -T ~/goofys_mount_new
```

В дополнительном эксперименте подтверждено, что объект `connection_demo.txt`, записанный через s3fs, успешно читается через s3fs, goofys и boto3.

### Измерение и визуализация

```bash
mountpoint -q ~/s3fs_mount_new && \
mountpoint -q ~/goofys_mount_new && \
python -m benchmark.main
python -m benchmark.visualize
```

**Важно:** `benchmark.main` перезаписывает `results/results.json`. Для обновления графиков по сохранённым измерениям достаточно выполнить только `python -m benchmark.visualize` из `task2_benchmark`. Повторный запуск бенчмарка не требуется.

### Результаты

Числа из сохранённого `results.json`; в ячейках указаны **MiB/s / IOPS**.

| Сценарий | s3fs | goofys | boto3 |
|---|---:|---:|---:|
| Sequential Write | 28,91 / 28,91 | 35,46 / 35,46 | **41,58 / 41,58** |
| Sequential Read | 172,98 / 172,98 | **2435,59 / 2435,59** | 272,37 / 272,37 |
| Random I/O | 0,98 / 251,31 | **22,74 / 5822,31** | 1,31 / 334,65 |
| Small Files | 0,61 / 156,40 | 0,74 / 188,83 | **0,84 / 214,84** |

Все 12 комбинаций нагрузки и интерфейса завершились без зарегистрированных ошибок (3900 успешных измеряемых операций).

- boto3 лидирует при последовательной записи и создании малых файлов.
- goofys лидирует при последовательном и случайном чтении. Высокие значения могут объясняться кэшированием: чтение выполнялось после записи, без отдельного сброса кэшей.
- s3fs полезен, когда требуется файловый интерфейс с более полной POSIX-совместимостью.

При фиксированном размере операции throughput пропорционален IOPS. При размере 1 MiB значения совпадают, а при 4 KiB throughput равен IOPS / 256. Поэтому сходство графиков внутри отдельных сценариев закономерно.

Результаты относятся к одному запуску в Codespaces с локальным MinIO. Характеристики первоначального стенда не зафиксированы полностью; влияние кэша не измерялось отдельно. Дополнительная проверка монтирования проводилась позднее, в восстановленном окружении. Эти измерения не являются гарантией производительности в других системах.

### Графики и подробные результаты

- [Численные результаты (JSON)](task2_benchmark/results/results.json)
- [Подробный отчёт с Average, P95 и P99](task2_benchmark/results/REPORT.md)

**Пропускная способность**

![Throughput](task2_benchmark/results/throughput.png)

**Количество операций в секунду**

![IOPS](task2_benchmark/results/iops.png)

**Задержки операций**

![Latency](task2_benchmark/results/latency.png)

### Остановка стенда

```bash
fusermount -u ~/s3fs_mount_new
fusermount -u ~/goofys_mount_new
docker compose down
```

Без флага `-v` Docker-том с данными MinIO сохраняется.

## Задание 3. Гибридное хранилище

Прототип для компании TechData Solutions реализован с использованием Python, Docker Compose, MinIO и s3fs. Менеджер хранилища запускается внутри контейнера s3fs.

| Уровень | Реализация |
|---|---|
| HOT | `/data/hot` — локальный Docker-том `hot_storage` |
| WARM | `/data/warm` — бакет MinIO `hybrid-storage`, смонтированный через s3fs |
| COLD | `/data/cold` — локальный Docker-том `cold_storage`, симуляция архива |

Метаданные сохраняются в `/data/state/metadata.json` (том `state_storage`): уровень хранения, размер, время создания и последнего доступа, число обращений и SHA-256.

### Архитектура и миграция

```mermaid
flowchart TD
    M[HybridStorageManager] <--> D[metadata.json]
    M --> H[HOT: локальный том]
    M --> W[WARM: s3fs]
    M --> C[COLD: локальный архив]
    W <--> S[MinIO: hybrid-storage]
    H -->|Более 7 дней без доступа| W
    W -->|Более 30 дней без доступа| C
    W -->|get| H
    C -->|get| H
```

- Новые файлы сохраняются на HOT.
- Фоновая проверка выполняется каждые 30 секунд, пока запущено Python-приложение. Неактивность отсчитывается от последнего обращения, а не от момента смены уровня.
- При чтении файла с WARM или COLD он переносится непосредственно в HOT.
- При миграции менеджер копирует файл, сверяет SHA-256 копии, удаляет исходник и обновляет метаданные.
- `age` изменяет время последнего доступа для демонстрации; `migrate` запускает проверку вручную.

### Запуск

После остановки второго задания, из корня проекта:

```bash
cd task3_hybrid_storage
docker compose up -d --build
docker compose ps
docker compose logs s3fs
docker compose exec s3fs mountpoint /data/warm
```

После сообщения `S3FS mounted successfully`:

```bash
docker compose exec s3fs python3 /app/hybrid_storage.py
```

### Команды приложения

| Команда | Назначение |
|---|---|
| `put test.txt Hello` | Запись файла на HOT |
| `get test.txt` | Чтение и продвижение в HOT при необходимости |
| `status` | Сведения о файлах |
| `monitor` | Количество файлов и их объём по уровням (по метаданным) |
| `age test.txt 8` | Имитация 8 дней неактивности |
| `migrate` | Немедленная проверка правил миграции |
| `exit` | Выход из приложения |

### Демонстрация

В интерактивной оболочке приложения:

```text
put auto_demo.txt Hello
status
age auto_demo.txt 8
```

Не вводите `migrate`: дождитесь фонового сообщения `Migrated: auto_demo.txt -> WARM` (следующий цикл проверки примерно через 30 секунд). Команды `status` и `monitor` покажут новое состояние. В другом терминале из `task3_hybrid_storage` можно проверить реальное размещение объекта:

```bash
docker compose exec s3fs ls -lh /data/hot /data/warm /data/cold
docker compose exec minio mc alias set local http://localhost:9000 minioadmin minioadmin123
docker compose exec minio mc ls local/hybrid-storage
docker compose exec minio mc cat local/hybrid-storage/auto_demo.txt
```

Для демонстрации остальных переходов в приложении:

```text
age auto_demo.txt 31
migrate
status
get auto_demo.txt
monitor
exit
```

**Полученные результаты:** подтверждены фоновый переход HOT → WARM без ручного вызова `migrate`, наличие объекта в MinIO и сохранение содержимого `Hello`. В отдельном эксперименте проверен переход WARM → COLD с ручным запуском проверки, возврат COLD → HOT при `get`, мониторинг и сохранение метаданных после повторного запуска приложения. Самостоятельное срабатывание фонового перехода WARM → COLD отдельно не демонстрировалось.

COLD моделирует архивное хранилище, а не реальный Glacier. HOT и COLD — логические уровни на локальных Docker-томах, без подтверждения физических характеристик SSD или архивного носителя. Фоновая миграция прекращается при выходе из приложения.

Завершение работы:

```bash
docker compose down
```

### Экономический анализ

Для условных 500 TB (HOT — 10%, WARM — 30%, COLD — 60%) стоимость хранения составляет $9 500/мес. вместо $50 000/мес. при размещении всех данных на HOT. Условное снижение расходов — **81%**. Расчёт использует демонстрационные тарифы и не учитывает все эксплуатационные расходы.

Подробнее: [архитектура, политики миграции, экономический анализ и план внедрения](task3_hybrid_storage/ARCHITECTURE.md).

## Итоги

Реализованы и проверены три учебных решения: SQLite FUSE с чанковым хранением и покрытием тестами 97%, сравнительный S3-бенчмарк с четырьмя нагрузками и тремя метриками производительности, гибридное хранилище с политиками миграции, мониторингом и контролем целостности. Дополнительные эксперименты подтвердили сохранность данных, совместный доступ к MinIO и работу фоновой миграции.
