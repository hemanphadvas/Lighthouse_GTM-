FROM node:22-bookworm-slim AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-django.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home copilot
COPY manage.py .
COPY config/ config/
COPY accounts/ accounts/
COPY projects/ projects/
COPY app/*.py app/
COPY data/sample_leads.csv data/
COPY --from=frontend /frontend/index.html frontend/index.html
COPY --from=frontend /frontend/dist/ frontend/dist/
RUN python -m whitenoise.compress frontend/dist
USER copilot
EXPOSE 8000
CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-1} --threads 4 --timeout 300 --error-logfile -"]
