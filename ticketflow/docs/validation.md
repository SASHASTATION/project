# Проверка проекта

## Что действительно выполнено при подготовке

Среда: Linux x86_64, Python 3.12.16; зависимости установлены в отдельное окружение. Docker daemon отсутствует, локальные сетевые сокеты запрещены. Поэтому полноценный `docker compose up`, реальные AMQP-подключения и тест TCP-драйвера PostgreSQL здесь **не выполнялись**.

| Проверка | Результат / артефакт |
|---|---|
| Docker Compose v2.36.2 `config --quiet` | Успешная валидация настоящим CLI Compose без daemon |
| Ruff: `app tests scripts` | Успешно |
| Модель, данные, OpenAPI и Dagster Definitions без БД | 8 тестов, `reports/unit-tests.xml` |
| Прикладные SQL-сценарии через PGlite | Общий прогон 19 тестов, `reports/embedded-tests.xml` |
| Реальное выполнение Dagster job in-process | Проверено: почасовая витрина записана |
| SQL всех 17 панелей Grafana | Выполнен после подстановки временных макросов и источника |
| Streamlit AppTest + FastAPI TestClient | Отрисовка всех вкладок, синхронное предсказание отображается без исключений |
| Качество модели | 512 train / 120 test, Accuracy и macro-F1 = 1,000 на синтетике, `reports/baseline_metrics.json` |
| Модельный микробенчмарк | 1 000 прогретых `predict_proba`, `reports/model_benchmark.json` |
| PDF | Одна страница A4, проверены текст и визуальный рендер |

PGlite — встроенный PostgreSQL, скомпилированный в WebAssembly. Для тестов используются настоящий SQL-движок, транзакции, ограничения, JSONB, агрегаты и percentile_cont; тонкий Python-адаптер подменяет только соединение. Этот режим проверяет прикладную логику, **не** поведение сетевого драйвера, конкурентные блокировки, PostgreSQL 16, RabbitMQ или контейнеры. Publisher confirms в одном тесте проверяются контролируемым сбоем тестового канала, не реальным брокером. AppTest не является браузерным визуальным тестом. Проверка SQL Grafana не заменяет проверку рендеринга панелей самой Grafana.

Покрытые сценарии: идемпотентность и конфликт ключей; повторная обработка без дубликата; классификация; feedback; разделение демо/live; фильтры истории; обучение, активация и откат; отклонение плохого кандидата; 3 ошибки → failed; outbox после сбоя публикации; поздний feedback в витрине; повторный ETL; Dagster job; UI → API → модель.

## Повторить проверки без Docker

Установите зависимости разработки, как в README, и выполните:

```bash
python -m pytest -q -m "not integration"
python -m ruff check app tests scripts
```

Для дополнительного встроенного SQL-режима нужен Node.js 20+ (только для проверки, не для запуска сервиса):

```bash
npm ci --prefix tests/embedded
python tests/embedded/run.py
```

Данные этого прогона живут в памяти PGlite, модели и логи — в `var/embedded`. Основная PostgreSQL не затрагивается.

## Проверить настоящую локальную систему

```bash
docker compose up --build -d
docker compose ps -a
docker compose exec -T api python scripts/smoke_test.py --url http://api:8000
docker compose exec -T api python -m app.etl
```

Затем вручную откройте UI, Swagger, Grafana и Dagster; сценарий защиты приведён в README. При нагрузочном тесте на хосте:

```bash
python scripts/loadtest.py --count 100 --concurrency 8
```

Производительность модели не следует выдавать за RPS системы. Микробенчмарк не включает загрузку новой версии, HTTP, очередь, PostgreSQL и UI; время полного асинхронного запроса измеряется отдельно.

## pytest с настоящей PostgreSQL

Создайте тестовую БД:

```bash
docker compose exec -T postgres createdb -U ticketflow test_ticketflow
```

Создайте временный `docker-compose.test.yml`:

```yaml
services:
  postgres:
    ports:
      - "127.0.0.1:5433:5432"
```

Поднимите с дополнением:

```bash
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d
```

Linux/macOS:

```bash
export TEST_DATABASE_URL=postgresql://ticketflow:ticketflow@localhost:5433/test_ticketflow
python -m pytest -q
```

Windows PowerShell:

```powershell
$env:TEST_DATABASE_URL="postgresql://ticketflow:ticketflow@localhost:5433/test_ticketflow"
python -m pytest -q
```

При изменении пароля подставьте своё значение. Имя БД должно содержать `test`: перед каждым SQL-тестом таблицы очищаются. Тестовая модель и registry не должны смешиваться с работающей системой. Тесты по умолчанию сохраняют артефакты на хосте в `var/models`, контейнеры используют отдельный volume. После проверки снимите временную публикацию порта: `docker compose down`, затем обычный `docker compose up -d`.

## Проверка восстановления и смены модели

1. `docker compose stop rabbitmq` → отправьте `POST /tickets` → получите 202 и `queued` в PostgreSQL/outbox. `docker compose start rabbitmq` → дождитесь `done`. Для остановленного RabbitMQ не делайте новый `up` со startup dependency; уже работающий API продолжает принимать обращения.
2. Остановите `worker`, создайте обращение, запустите worker → должно завершиться после восстановления.
3. Во время переобучения создайте обращения. Они должны завершаться; затем новые ответы должны содержать новую версию. Верните предыдущую через UI и убедитесь в смене `model_version`.
4. Добавьте разметку к старому обращению, дважды выполните ETL. Число обращений в витрине не должно удвоиться, `labeled_count` должен обновиться.

Эти сценарии описаны для локальной проверки; отсутствие Docker в среде подготовки не позволяет честно заявить их успешный полный прогон здесь.
