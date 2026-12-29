import os

from dagster_celery.make_app import make_app
from dagster_celery.tasks import create_execute_job_task, create_resume_job_task

app = make_app(
    {
        "broker": os.environ["REDIS_URL"],
        "backend": os.environ["REDIS_URL"],
        "config_source": {
            "worker_prefetch_multiplier": 1,
            "broker_transport_options": {"priority_steps": [0]},
        },
    }
)
execute_job = create_execute_job_task(app)
resume_job = create_resume_job_task(app)
