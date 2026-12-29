import os
import random
import time

import psycopg2
from dagster import (
    DefaultScheduleStatus,
    Definitions,
    Field,
    OpExecutionContext,
    ScheduleDefinition,
    in_process_executor,
    job,
    op,
)


@op(config_schema={"seconds": Field(int, default_value=10)})
def collect_measurement(context: OpExecutionContext) -> None:
    time.sleep(context.op_config["seconds"])
    connection = psycopg2.connect(
        host=os.environ["DATABASE_HOST"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
        connect_timeout=10,
    )
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO measurements (run_id, sensor, value) VALUES (%s, %s, %s)",
                (context.run_id, f"sensor-{random.randint(1, 20):02d}", round(random.uniform(10, 90), 2)),
            )
    finally:
        connection.close()
    context.log.info("medição gravada")


@job(executor_def=in_process_executor)
def light_job():
    collect_measurement()


@job(
    executor_def=in_process_executor,
    config={"ops": {"collect_measurement": {"config": {"seconds": 20}}}},
)
def batch_job():
    collect_measurement()


defs = Definitions(
    jobs=[light_job, batch_job],
    schedules=[
        ScheduleDefinition(
            job=light_job,
            cron_schedule="*/5 * * * *",
            default_status=DefaultScheduleStatus.RUNNING,
        )
    ],
)
