FROM node:24-alpine AS frontend
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

FROM frontend AS assets
RUN npm run build

FROM python:3.13-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/code TZ=Europe/Moscow
WORKDIR /code
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

FROM base AS dev-deps
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt

FROM base AS production
COPY app/ app/
COPY migrations/ migrations/
COPY alembic.ini .
COPY --from=assets /web/dist web/dist
CMD ["python", "-m", "app.bot"]

FROM dev-deps AS development
COPY --from=production /code/ /code/
COPY tests/ tests/
COPY pytest.ini ruff.toml .
COPY tools/seed.py tools/demo.py tools/demo_profiles.py tools/preview_roster.py tools/
CMD ["python", "-m", "app.bot"]

FROM production
