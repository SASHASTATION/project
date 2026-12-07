"""Generate a provisioned Grafana dashboard (no manual dashboard import)."""
import json
from pathlib import Path

DS = {"type": "grafana-postgresql-datasource", "uid": "ticketflow-postgres"}
TIME = "$__timeFilter(created_at)"
SOURCE = "(${source:sqlstring}='all' OR source=${source:sqlstring})"
WHERE = f"{TIME} AND {SOURCE}"
panels = []


def panel(title, query, kind, x, y, w=8, h=5, unit="none", description=""):
    panels.append({"id": len(panels) + 1, "title": title, "type": kind, "datasource": DS,
                   "description": description, "gridPos": {"x": x, "y": y, "w": w, "h": h},
                   "targets": [{"refId": "A", "datasource": DS, "rawSql": query,
                                "format": "time_series" if kind == "timeseries" else "table",
                                "editorMode": "code", "rawQuery": True}],
                   "fieldConfig": {"defaults": {"unit": unit, "color": {"mode": "palette-classic"}}, "overrides": []},
                   "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                               "orientation": "auto", "colorMode": "value", "graphMode": "none",
                               "legend": {"displayMode": "list", "placement": "bottom"}}})


panel("Всего обращений", f"SELECT count(*) AS requests FROM tickets WHERE {WHERE}", "stat", 0, 0, 6, 4)
panel("Автомаршрутизация", f"SELECT avg((NOT needs_review)::int) AS share FROM tickets WHERE {WHERE} AND status='done'", "stat", 6, 0, 6, 4, "percentunit")
panel("Accuracy · разметка оператора", f"SELECT avg((label=true_label)::int) AS accuracy FROM tickets WHERE {WHERE} AND status='done' AND source='manual' AND true_label IS NOT NULL", "stat", 12, 0, 6, 4, "percentunit", "Только ручные обращения; NULL = нет разметки. Демопоток исключён. Возможна систематическая ошибка выборки.")
panel("Экономия · расчётные минуты", f"SELECT count(*)*1.5 AS minutes FROM tickets WHERE {WHERE} AND status='done' AND NOT needs_review", "stat", 18, 0, 6, 4, description="Допущение: 1,5 мин на ручную маршрутизацию. Не измеренный бизнес-эффект.")
panel("Входящий поток / минута", f"SELECT $__timeGroupAlias(created_at,'1m'), count(*) AS requests FROM tickets WHERE {WHERE} GROUP BY 1 ORDER BY 1", "timeseries", 0, 4, 12, 7)
panel("Распределение по командам", f"SELECT label AS team,count(*) AS requests FROM tickets WHERE {WHERE} AND status='done' GROUP BY label ORDER BY 2 DESC", "barchart", 12, 4, 12, 7)
panel("P95 от приёма до результата", f"SELECT percentile_cont(0.95) WITHIN GROUP(ORDER BY extract(epoch FROM (completed_at-created_at))*1000) AS p95_ms FROM tickets WHERE {WHERE} AND status='done'", "stat", 0, 11, 6, 4, "ms", "Включает ожидание в очереди; не только вычисление модели.")
panel("Ожидают обработки · сейчас", f"SELECT count(*) AS queued FROM tickets WHERE status='queued' AND {SOURCE}", "stat", 6, 11, 6, 4)
panel("Ошибка обработки", f"SELECT count(*) AS failed FROM tickets WHERE {WHERE} AND status='failed'", "stat", 12, 11, 6, 4)
panel("На проверку оператору", f"SELECT avg(needs_review::int) AS share FROM tickets WHERE {WHERE} AND status='done'", "stat", 18, 11, 6, 4, "percentunit")
panel("Скоры уверенности", f"SELECT confidence FROM tickets WHERE {WHERE} AND status='done'", "histogram", 0, 15, 12, 7)
panel("Precision / Recall · разметка оператора", f"""WITH t AS (SELECT * FROM tickets WHERE {WHERE}
  AND source='manual' AND status='done' AND true_label IS NOT NULL), labels AS (
  SELECT unnest(ARRAY['account','delivery','payment','returns']) AS team)
  SELECT team,
  (SELECT count(*) FROM t WHERE label=team AND true_label=team)::float/
    nullif((SELECT count(*) FROM t WHERE label=team),0) AS precision,
  (SELECT count(*) FROM t WHERE label=team AND true_label=team)::float/
    nullif((SELECT count(*) FROM t WHERE true_label=team),0) AS recall,
  (SELECT count(*) FROM t WHERE true_label=team) AS support FROM labels""", "table", 12, 15, 12, 7)
panel("Витрина ETL · почасовой объём", f"SELECT hour AS time,sum(requests) AS requests FROM hourly_metrics WHERE $__timeFilter(hour) AND {SOURCE} GROUP BY hour ORDER BY hour", "timeseries", 0, 22, 12, 7, description="Пересчёт Dagster каждые 5 минут. Поздняя разметка учитывается полным пересчётом.")
panel("Версии моделей", "SELECT version,created_at,active,(metrics->>'macro_f1')::float AS macro_f1,(metrics->>'feedback_used')::int AS feedback_used FROM model_versions ORDER BY created_at DESC LIMIT 20", "table", 12, 22, 12, 7)
panel("Свежесть ETL", "SELECT extract(epoch FROM (now()-max(finished_at))) AS age_seconds FROM etl_runs", "stat", 0, 29, 6, 5, "s")
panel("Неразосланные события outbox", "SELECT count(*) AS pending FROM outbox WHERE published_at IS NULL", "stat", 6, 29, 6, 5)
panel("Heartbeat фоновых процессов", "SELECT service,updated_at,updated_at>now()-interval '120 seconds' AS alive FROM service_heartbeats ORDER BY service", "table", 12, 29, 12, 5)

dashboard = {"uid": "ticketflow", "title": "TicketFlow · Бизнес и MLOps", "schemaVersion": 41,
             "version": 1, "timezone": "browser", "refresh": "10s", "editable": False,
             "tags": ["mlops", "support"], "time": {"from": "now-24h", "to": "now"},
             "templating": {"list": [{"name": "source", "label": "Источник", "type": "custom",
                "query": "all,manual,demo,loadtest", "current": {"text": "all", "value": "all"},
                "options": [{"text": s, "value": s, "selected": s == "all"} for s in ["all", "manual", "demo", "loadtest"]]}]},
             "panels": panels}

if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "infra/grafana/dashboards/ticketflow.json"
    path.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(panels)} Grafana panels")
