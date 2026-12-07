"""Rebuild the one-page A4 summary from vector text. Fonts are bundled."""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "docs/fonts"
pdfmetrics.registerFont(TTFont("DVS", str(FONT / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVS-Bold", str(FONT / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFontFamily("DVS", normal="DVS", bold="DVS-Bold", italic="DVS", boldItalic="DVS-Bold")
NAVY = colors.HexColor("#152341")
BLUE = colors.HexColor("#325CF4")
MUTED = colors.HexColor("#53617A")
W, H = A4
pdf = canvas.Canvas(str(ROOT / "docs/one-pager.pdf"), pagesize=A4)
pdf.setTitle("TicketFlow — one-pager")
pdf.setAuthor("TicketFlow")


def text(value, x, top, width, size=9.4, leading=14, color=NAVY, bold=False):
    style = ParagraphStyle("custom", fontName="DVS-Bold" if bold else "DVS", fontSize=size,
                           leading=leading, textColor=color, alignment=TA_LEFT)
    paragraph = Paragraph(value, style)
    _, height = paragraph.wrap(width, 800)
    paragraph.drawOn(pdf, x, top - height)
    return top - height


def card(x, top, title, body, height=174):
    pdf.setFillColor(colors.white)
    pdf.roundRect(x, top - height, 253, height, 12, stroke=0, fill=1)
    text(title, x + 17, top - 17, 219, 12, 16, BLUE, True)
    bottom = text(body, x + 17, top - 45, 219)
    assert bottom >= top - height + 12, (title, bottom)


def main():
    pdf.setFillColor(colors.HexColor("#F1F4FA"))
    pdf.rect(0, 0, W, H, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.rect(0, 687, W, H - 687, stroke=0, fill=1)
    text("MLOPS LAB  /  E-COMMERCE SUPPORT", 36, 812, W - 72, 9, 13, colors.HexColor("#96B8FF"), True)
    text("TicketFlow", 34, 785, W - 68, 36, 43, colors.white, True)
    text("Каждому обращению - нужная команда", 36, 727, W - 72, 15, 21, colors.white)
    for x, value, caption in [(36, "4", "команды поддержки"), (216, "632", "авторских обращения"),
                               (396, "1,000*", "offline macro-F1")]:
        text(value, x, 667, 166, 25, 30, BLUE, True)
        text(caption, x, 632, 166, 8.5, 12, MUTED)
    card(36, 601, "Задача и ценность",
         "Поддержка тратит время на сортировку запросов. Модель рекомендует команду, оператор проверяет неуверенные ответы.<br/><br/>"
         "<b>Оценка экономии:</b> число уверенных маршрутизаций × 1,5 мин. Это допущение для сценария, не измеренный эффект.")
    card(306, 601, "Данные и модель",
         "Русскоязычная синтетика: 4 класса, train/test <b>512 / 120</b>. Базовые фразы разделены до добавления вариаций.<br/><br/>"
         "Word + character <b>TF-IDF</b> и <b>Logistic Regression</b>. Низкий скор и незнакомая лексика → ручная проверка.")
    card(36, 413, "Надёжность и обновление",
         "Транзакционный outbox, persistent messages, publisher confirms, ручной ACK, идемпотентность и DLQ.<br/><br/>"
         "Отдельный training worker, порог качества, SHA-256, атомарное переключение модели и откат без перезапуска.", height=176)
    card(306, 413, "Наблюдаемость и ETL",
         "<b>Grafana:</b> поток, классы, скоры, P95, Accuracy / Precision / Recall по обратной связи, расчётная экономия.<br/><br/>"
         "<b>Dagster:</b> витрина каждые 5 минут. <b>Streamlit:</b> графики, история, фильтры, разметка и модели. JSON-логи с ротацией.", height=176)
    pdf.setFillColor(colors.HexColor("#E3EAF8"))
    pdf.roundRect(36, 145, W - 72, 77, 12, stroke=0, fill=1)
    text("ПУТЬ ОБРАЩЕНИЯ", 51, 208, W - 102, 8, 12, BLUE, True)
    text("Streamlit → FastAPI → PostgreSQL / outbox → RabbitMQ<br/>Inference worker → результат в БД → UI и Grafana", 51, 187, W - 102, 10, 15)
    text("docker compose up --build -d", 36, 128, W - 72, 12, 17, NAVY, True)
    text("UI :8501 · OpenAPI :8000/docs · Grafana :3000 · Dagster :3001", 36, 105, W - 72, 8.5, 12, MUTED)
    text("* Простой синтетический тест: 20 независимых базовых фраз. Качество на реальных клиентах не оценено. "
         "Полную пропускную способность измеряет локальный loadtest; заранее её значение не заявляется.",
         36, 79, W - 72, 7.5, 11, MUTED)
    text("ФИНАЛЬНЫЙ ПРОЕКТ · 2026     /     ЛОКАЛЬНЫЙ ЗАПУСК", 36, 34, W - 72, 7, 10, MUTED)
    pdf.showPage()
    pdf.save()
    print(ROOT / "docs/one-pager.pdf")


if __name__ == "__main__":
    main()
