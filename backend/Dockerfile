# Contexto de construcción: raíz del proyecto (ver docker-compose.yml).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt
RUN useradd --create-home --uid 10001 healthsync

COPY . .
RUN mkdir -p /data/uploads && chown -R healthsync:healthsync /app /data/uploads

WORKDIR /app/backend
USER healthsync
EXPOSE 8000

CMD ["gunicorn", "-c", "gunicorn.conf.py", "app:create_app()"]
