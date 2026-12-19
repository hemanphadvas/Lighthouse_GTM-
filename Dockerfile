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
USER copilot
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec python manage.py runserver 0.0.0.0:8000 --noreload"]
