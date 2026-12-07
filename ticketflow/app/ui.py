import os
import time
from uuid import uuid4

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

from app.config import LABEL_NAMES

API = os.getenv("API_URL", "http://localhost:8000")
st.set_page_config(page_title="TicketFlow · Поддержка", page_icon="◈", layout="wide")
st.markdown("""<style>
.stApp{background:#f4f6fb;color:#152341} [data-testid=stSidebar]{background:#e8edf7}
.block-container{padding-top:2rem;max-width:1450px} h1,h2,h3{letter-spacing:-.025em}
[data-testid=stMetric]{background:white;padding:18px;border:1px solid #e1e6f0;border-radius:14px}
.hero{padding:30px 34px;border-radius:20px;background:#152341;color:#fff;margin-bottom:24px}
.hero .eyebrow{font-size:12px;letter-spacing:3px;color:#8ebcff}.hero h1{color:white;font-size:40px;margin:6px 0}
.hero p{color:#c6d3ec;margin:0;font-size:17px}.stButton>button[kind=primary]{background:#325cf4;border:0}
</style>""", unsafe_allow_html=True)
st.markdown("""<div class="hero"><div class="eyebrow">SUPPORT INTELLIGENCE / MLOPS LAB</div>
<h1>TicketFlow</h1><p>Каждому обращению — нужная команда. Модель, очередь и качество под контролем.</p></div>""", unsafe_allow_html=True)


def api(method, path, **kwargs):
    try:
        response = requests.request(method, API + path, timeout=60, **kwargs)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        message = str(exc)
        if getattr(exc, "response", None) is not None:
            message = exc.response.text[:400]
        st.error("Не удалось выполнить запрос: " + message)
        st.stop()


def prediction_card(result):
    if result["status"] != "done":
        st.info("Статус: " + result["status"] + ". Обновите результат, если очередь ещё обрабатывается.")
        return
    a, b, c = st.columns(3)
    a.metric("Команда", LABEL_NAMES[result["label"]])
    b.metric("Уверенность", f"{result['confidence']:.1%}")
    c.metric("Инференс", f"{result['inference_ms']:.1f} мс")
    if result["needs_review"]:
        st.warning("Нужна проверка оператором: недостаточная уверенность или незнакомая лексика.")
    else:
        st.success("Можно направить обращение в рекомендованную команду.")
    frame = pd.DataFrame([{"Команда": LABEL_NAMES[k], "Скор": v} for k, v in result["scores"].items()])
    st.plotly_chart(px.bar(frame, x="Скор", y="Команда", orientation="h", range_x=[0, 1],
                           color="Команда", color_discrete_sequence=px.colors.qualitative.Bold), use_container_width=True)
    st.caption(f"Обращение: {result['id']} · Модель: {result['model_version']}. Скор не является гарантией правильности.")


with st.sidebar:
    st.subheader("Рабочее пространство")
    st.caption("Учебная локальная система · синтетический датасет")
    st.link_button("OpenAPI / Swagger", "http://localhost:8000/docs", use_container_width=True)
    st.link_button("Grafana", "http://localhost:3000/d/ticketflow", use_container_width=True)
    st.link_button("Dagster / ETL", "http://localhost:3001", use_container_width=True)
    st.link_button("RabbitMQ", "http://localhost:15672", use_container_width=True)
    st.divider()
    st.write("Классификация по 4 командам")
    for label in LABEL_NAMES.values():
        st.caption("• " + label)
    st.caption("Низкая уверенность → оператор. Предполагаемая экономия на маршрутизации: 1,5 мин/обращение.")

infer, analytics, feedback, models, platform = st.tabs(["Классификация", "Аналитика", "История и разметка", "Модели", "Система"])

with infer:
    st.subheader("Куда направить обращение?")
    with st.form("inference"):
        text = st.text_area("Текст клиента", "Курьер не приехал, а посылка нужна сегодня. Где мой заказ?", height=130, max_chars=4000)
        async_mode = st.toggle("Обработать через очередь RabbitMQ", value=True)
        submitted = st.form_submit_button("Классифицировать", type="primary")
    if submitted:
        if len(text.strip()) < 5:
            st.warning("Введите хотя бы 5 символов.")
        else:
            result = api("POST", "/tickets" if async_mode else "/predict", json={"text": text},
                         headers={"Idempotency-Key": str(uuid4())})
            st.session_state["ticket_id"] = result["id"]
            if async_mode:
                with st.spinner("Ожидаем обработку в RabbitMQ…"):
                    for _ in range(30):
                        result = api("GET", "/tickets/" + result["id"])
                        if result["status"] != "queued":
                            break
                        time.sleep(0.5)
    if st.session_state.get("ticket_id"):
        if st.button("Обновить результат"):
            st.rerun()
        prediction_card(api("GET", "/tickets/" + st.session_state["ticket_id"]))
    st.divider()
    st.subheader("Демонстрационный поток")
    st.caption("Размеченные синтетические обращения попадут в очередь с source=demo. Они учитываются отдельно от операторской оценки и не используются для дообучения.")
    count = st.slider("Количество обращений", 5, 200, 30, step=5)
    if st.button("Отправить демопоток"):
        result = api("POST", "/demo", json={"count": count, "seed": int(time.time()) % 100000})
        st.success(f"В очередь добавлено {result['count']} обращений. Результаты появятся в аналитике и Grafana.")

with analytics:
    st.subheader("Работа поддержки в цифрах")
    f1, f2, f3 = st.columns(3)
    hours = f1.selectbox("Период", [1, 24, 168, 720], index=1, format_func=lambda h: f"Последние {h} ч")
    source = f2.selectbox("Источник", ["all", "manual", "demo", "loadtest"],
                          format_func=lambda s: {"all": "Все", "manual": "Ручной ввод", "demo": "Демо", "loadtest": "Нагрузочный тест"}[s])
    chosen_label = f3.selectbox("Команда", ["all"] + list(LABEL_NAMES), format_func=lambda x: LABEL_NAMES.get(x, "Все"))
    params = {"hours": hours, "source": source}
    if chosen_label != "all":
        params["label"] = chosen_label
    if st.button("Обновить аналитику"):
        st.rerun()
    data = api("GET", "/analytics", params=params)
    summary = data["summary"]
    a, b, c, d = st.columns(4)
    a.metric("Всего", summary["total"])
    b.metric("Автомаршрутизация", summary["auto_routed"])
    c.metric("Проверка оператором", summary["review"])
    d.metric("Оценка экономии", f"{summary['estimated_minutes_saved']:.0f} мин")
    a, b, c, d = st.columns(4)
    a.metric("Accuracy по разметке", "—" if summary["live_accuracy"] is None else f"{summary['live_accuracy']:.1%}")
    b.metric("Размечено оператором", summary["labeled_manual"])
    c.metric("В очереди / ошибок", f"{summary['queued']} / {summary['failed']}")
    d.metric("P95 от приёма до результата", "—" if summary["p95_latency_ms"] is None else f"{summary['p95_latency_ms']:.0f} мс")
    st.caption("Accuracy считается только по ручным обращениям с обратной связью. Это может быть смещённая выборка. Экономия — расчётное допущение, не измеренный эффект.")
    if data["counts"]:
        left, right = st.columns(2)
        counts = pd.DataFrame(data["counts"])
        counts["Команда"] = counts["label"].map(LABEL_NAMES)
        left.plotly_chart(px.pie(counts, names="Команда", values="count", hole=0.6, title="Маршрутизация"), use_container_width=True)
        timeline = pd.DataFrame(data["timeline"])
        timeline["time"] = pd.to_datetime(timeline["time"], utc=True).dt.tz_convert("Europe/Moscow")
        right.plotly_chart(px.bar(timeline, x="time", y="count", title="Входящий поток / минута"), use_container_width=True)
        quality = pd.DataFrame({"Команда": [LABEL_NAMES[k] for k in LABEL_NAMES],
                                "Precision": [data["manual_precision"][k] for k in LABEL_NAMES],
                                "Recall": [data["manual_recall"][k] for k in LABEL_NAMES]})
        st.dataframe(quality, hide_index=True, use_container_width=True)
        if summary["demo_accuracy"] is not None:
            st.caption(f"Accuracy демопотока: {summary['demo_accuracy']:.1%} (синтетика, не качество на реальных клиентах).")
    else:
        st.info("Пока нет завершённых обращений. Отправьте первое обращение или демопоток.")
    with st.expander("Почасовая витрина ETL · все источники и весь период"):
        st.caption("Dagster обновляет витрину каждые 5 минут. Фильтры выше применяются к оперативной аналитике; здесь показана отдельная полная витрина (до 200 строк).")
        st.write("Последнее обновление:", data["last_etl"])
        st.dataframe(pd.DataFrame(data["mart"]), hide_index=True, use_container_width=True)

with feedback:
    st.subheader("История и обратная связь")
    st.caption("Разметка оператора обновляет live-метрики и включается в следующую обучающую выборку. Тексты демопотока исключены из дообучения.")
    rows = api("GET", "/history", params={"hours": 720, "limit": 200})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    eligible = [r for r in rows if r["source"] == "manual" and r["status"] == "done"]
    if eligible:
        row_by_id = {r["id"]: r for r in eligible}
        chosen = st.selectbox("Обращение для проверки", list(row_by_id),
                              format_func=lambda i: row_by_id[i]["text"][:100] + " · " + i[:8])
        st.write(row_by_id[chosen]["text"])
        label = st.selectbox("Правильная команда", list(LABEL_NAMES), format_func=lambda v: LABEL_NAMES[v])
        if st.button("Сохранить разметку", type="primary"):
            api("PUT", f"/tickets/{chosen}/feedback", json={"label": label})
            st.success("Разметка сохранена. Обновите аналитику для просмотра метрик.")

with models:
    st.subheader("Жизненный цикл модели")
    registry = api("GET", "/models")
    active = next((r for r in registry if r["active"]), None)
    if active:
        m = active["metrics"]
        a, b, c = st.columns(3)
        a.metric("Активная версия", active["version"])
        b.metric("Offline macro-F1", f"{m['macro_f1']:.3f}")
        c.metric("Train / test", f"{m['train_size']} / {m['test_size']}")
        st.caption("TF-IDF слов и символов + Logistic Regression. Offline-оценка — на фиксированных синтетических фразах, не встречающихся в обучении.")
    if st.button("Переобучить и проверить модель", type="primary"):
        result = api("POST", "/models/retrain")
        st.success("Задание отправлено отдельному training-worker: " + result["id"])
    st.caption("Новая версия активируется при macro-F1 ≥ 0,75 и снижении относительно текущей не более 0,02. Запросы продолжают обслуживаться; worker подхватит новую версию при следующем обращении.")
    st.dataframe(pd.DataFrame([{k: r[k] for k in ["version", "created_at", "active"]} |
                             {"macro_f1": r["metrics"]["macro_f1"], "feedback_used": r["metrics"]["feedback_used"]}
                             for r in registry]), hide_index=True, use_container_width=True)
    st.write("Задания переобучения")
    st.dataframe(pd.DataFrame(api("GET", "/models/jobs")), hide_index=True, use_container_width=True)
    versions = [r["version"] for r in registry]
    if versions:
        rollback = st.selectbox("Версия для активации / отката", versions)
        if st.button("Активировать выбранную версию"):
            api("POST", f"/models/{rollback}/activate")
            st.rerun()
    with st.expander("Метрики и происхождение артефакта"):
        st.json(registry)

with platform:
    st.subheader("Состояние компонентов")
    st.json(api("GET", "/readyz"))
    st.info("Пустой список heartbeat сразу после старта допустим. После запуска должны появиться dispatcher, inference-worker и training-worker.")
    st.write("ETL: Dagster → Jobs → support_analytics → Launchpad → Launch Run. Расписание включено и выполняется раз в 5 минут.")
    st.write("Логи в формате JSON сохраняются в volume logs. Команда просмотра: docker compose logs -f api worker trainer dispatcher")
    st.caption("Локальная демоверсия использует фиксированные учебные пароли. Порты опубликованы только на 127.0.0.1.")
