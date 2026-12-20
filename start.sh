#!/usr/bin/env bash
# Krew.sh launcher for macOS/Linux: ./start.sh
set -euo pipefail
cd "$(dirname "$0")"
docker info >/dev/null || { echo "Start Docker first."; exit 1; }
docker compose up -d db
until docker compose exec -T db pg_isready -U fovea -d fovea >/dev/null 2>&1; do sleep 2; done
docker compose exec -T db psql -U fovea -tc "SELECT 1 FROM pg_database WHERE datname='fovea_eval'" | grep -q 1 || docker compose exec -T db psql -U fovea -c "CREATE DATABASE fovea_eval"
cd backend
[ -f .deps-ok ] || { python3 -m pip install -q -r requirements.txt && touch .deps-ok; }
[ -f .env ] || cp ../.env.example .env
python3 -m alembic upgrade head
MIGRATE_DATABASE_URL=postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval python3 -m alembic upgrade head
python3 -m app.seed_if_empty
python3 -m uvicorn app.main:app --port 8000 &
cd ../frontend
[ -d node_modules ] || npm install --silent
npm run dev &
until curl -s localhost:5173 >/dev/null && curl -s localhost:8000/api/health >/dev/null; do sleep 2; done
(open http://localhost:5173/login 2>/dev/null || xdg-open http://localhost:5173/login) &
echo "Krew.sh running at http://localhost:5173 (alice@example.com / fovea-demo-123). Ctrl+C to stop."
wait
