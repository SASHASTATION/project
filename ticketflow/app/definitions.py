from dagster import DefaultScheduleStatus, Definitions, ScheduleDefinition, job, op

from app.db import connect
from app.etl import refresh_mart
from app.service import enqueue_training


@op
def build_hourly_mart():
    return refresh_mart()


@job
def support_analytics():
    build_hourly_mart()


@op
def queue_model_update():
    with connect() as db:
        job = enqueue_training(db)
    return str(job["id"])


@job
def retrain_model():
    queue_model_update()


defs = Definitions(jobs=[support_analytics, retrain_model], schedules=[
    ScheduleDefinition(job=support_analytics, cron_schedule="*/5 * * * *", execution_timezone="Europe/Moscow",
                       default_status=DefaultScheduleStatus.RUNNING),
    ScheduleDefinition(job=retrain_model, cron_schedule="0 3 * * 0", execution_timezone="Europe/Moscow",
                       default_status=DefaultScheduleStatus.STOPPED),
])
