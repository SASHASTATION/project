# Карта требований задания

| Требование | Файлы / компонент | Как проверить |
|---|---|---|
| Понятная бизнес-ценность | README, one-pager | Проблема маршрутизации, метрики, допущение 1,5 мин |
| Новый датасет | data/tickets.csv, app/dataset.py | Авторская синтетика, воспроизводимый генератор, хеш |
| Docker Compose, одна команда | Dockerfile, docker-compose.yml | `docker compose up --build -d` |
| Архитектурная схема и запуск | README.md | Mermaid и таблица адресов |
| Зависимости | requirements.txt, requirements.lock.txt | Прямые и транзитивные версии, хеши |
| Инференс внутри сервиса | app/model.py, app/api.py, app/worker.py | UI → классификация → результат и версия |
| СУБД | infra/postgres/schema.sql | История, feedback, реестр, outbox, витрина |
| ETL по расписанию | app/etl.py, app/definitions.py, infra/dagster | Включённый schedule раз в 5 минут, etl_runs |
| Брокер сообщений | app/broker.py, dispatcher.py, worker.py | RabbitMQ Management, очереди и ACK |
| UI с историей | app/ui.py | Классификация, история и разметка |
| Grafana | infra/grafana | Provisioning datasource + 17 панелей |
| Расширенное наблюдение | Grafana, logging_config.py | Live feedback-метрики, P95, бизнес-показатели, JSON logs |
| Обновление модели без остановки | service.train_and_register, model.ModelCache | Переобучение при работающем инференсе; новая версия в результате |
| Продвинутый UI + спецификация | UI, API /docs, docs/openapi.json | Графики, фильтры, разметка, переключение моделей |
| Инференс связан с брокером | POST /tickets, inference-worker | Асинхронный smoke_test.py |
| Витрины в БД с оркестратором | hourly_metrics, Dagster daemon | Повторный ETL не дублирует строки, поздний feedback учитывается |
| One-pager | docs/one-pager.pdf + .md + scripts/build_onepager.py | Одна страница A4, редактируемый источник |
| Исходный код и проверки | app, tests, scripts, reports | pytest, smoke, loadtest, benchmark |
| Публичный GitHub | Не публикуется по инструкции пользователя | Для формального способа сдачи преподаватель может потребовать самостоятельную публикацию |

Наличие компонентов не заменяет демонстрацию их запуска. Статус реально выполненных здесь проверок указан отдельно в validation.md. Гарантия конкретной оценки не заявляется.
