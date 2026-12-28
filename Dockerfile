FROM node:24-slim AS page
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 DATABASE_PATH=/data/app.sqlite3
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/app ./app
RUN uv sync --locked --no-dev && useradd --system app
COPY example /app/example
COPY --from=page /app/frontend/dist /app/frontend/dist
EXPOSE 8000
# Hosts mount /data as root. The program itself, which opens uploaded files, never runs as root.
# One process only: searches run inside it.
CMD ["sh", "-c", "mkdir -p /data && chown -R app /data && exec setpriv --reuid=app --regid=nogroup --clear-groups --no-new-privs .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
