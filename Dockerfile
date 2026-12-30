# Stage 1: Build React/Vite single-page frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN VITE_API_BASE_URL=/api/v1 VITE_WS_BASE_URL= npm run build

# Stage 2: Django + Daphne ASGI serving APIs, WebSockets, Static, and Frontend SPA
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod \
    FRONTEND_DIST_DIR=/app/frontend/dist \
    SERVE_FRONTEND_SPA=True \
    SERVE_MEDIA=True

WORKDIR /app/backend

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && update-ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ /app/backend/
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

RUN mkdir -p /app/backend/media /app/backend/staticfiles \
    && SECRET_KEY=build-only-placeholder python manage.py collectstatic --noinput --settings=config.settings.prod

EXPOSE 8000

CMD ["sh", "-c", "python manage.py migrate --noinput --settings=config.settings.prod && python manage.py ensure_admin --settings=config.settings.prod && exec daphne -b 0.0.0.0 -p ${PORT:-8000} config.asgi:application"]
