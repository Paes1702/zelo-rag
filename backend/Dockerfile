FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml alembic.ini .
COPY app ./app
COPY alembic ./alembic
COPY scripts ./scripts
COPY entrypoint.sh .

RUN pip install --no-cache-dir . && chmod +x /app/entrypoint.sh

# The entrypoint runs `alembic upgrade head` before uvicorn, so a plain
# `docker compose up` produces a working stack with no manual migration step.
CMD ["/bin/sh", "/app/entrypoint.sh"]
