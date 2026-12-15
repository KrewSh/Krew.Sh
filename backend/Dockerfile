FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
# Migrate, seed the demo snapshot on first start, then serve.
CMD ["sh", "-c", "alembic upgrade head && MIGRATE_DATABASE_URL=$EVAL_DATABASE_URL alembic upgrade head && python -m app.seed_if_empty && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
