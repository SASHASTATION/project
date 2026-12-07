FROM python:3.12.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv \
    PIP_NO_CACHE_DIR=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /srv
COPY requirements.lock.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock.txt \
    && useradd --uid 10001 --create-home app \
    && mkdir -p /var/models /var/log/ticketflow /var/dagster \
    && chown -R app:app /var/models /var/log/ticketflow /var/dagster
COPY --chown=app:app app ./app
COPY --chown=app:app data ./data
COPY --chown=app:app infra ./infra
COPY --chown=app:app scripts ./scripts
USER app
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
