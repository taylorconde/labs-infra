FROM python:3.13.18-slim-trixie
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DAGSTER_HOME=/opt/dagster/home PYTHONPATH=/opt/dagster/app
COPY requirements.txt /tmp/requirements.txt
RUN pip install --root-user-action=ignore -r /tmp/requirements.txt \
    && useradd --uid 1000 --create-home dagster \
    && mkdir -p /opt/dagster/home /opt/dagster/app \
    && chown -R dagster /opt/dagster
COPY dagster.yaml workspace.yaml /opt/dagster/home/
COPY lab_jobs /opt/dagster/app/lab_jobs
USER 1000
WORKDIR /opt/dagster/home
