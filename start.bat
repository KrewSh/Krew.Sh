@echo off
setlocal
title Krew.sh launcher
cd /d "%~dp0"
echo.
echo  ===== Krew.sh: starting everything =====
echo.

where docker >nul 2>nul || (echo [x] Docker is not installed. Install Docker Desktop and run this again. & pause & exit /b 1)
docker info >nul 2>nul || (echo [x] Docker Desktop is not running. Start it, wait until it says "running", then run this again. & pause & exit /b 1)
where python >nul 2>nul || (echo [x] Python 3.11+ is not installed. & pause & exit /b 1)
where npm >nul 2>nul || (echo [x] Node.js 20+ is not installed. & pause & exit /b 1)

echo [1/6] Starting the database (Postgres + pgvector)...
docker compose up -d db || (echo [x] Could not start the database container. & pause & exit /b 1)
:waitdb
docker compose exec -T db pg_isready -U fovea -d fovea >nul 2>nul || (ping -n 3 127.0.0.1 >nul & goto waitdb)
docker compose exec -T db psql -U fovea -tc "SELECT 1 FROM pg_database WHERE datname='fovea_eval'" | findstr 1 >nul || docker compose exec -T db psql -U fovea -c "CREATE DATABASE fovea_eval" >nul

echo [2/6] Installing backend packages (first run only takes a minute)...
cd backend
if not exist ".deps-ok" (
  python -m pip install -q -r requirements.txt || (echo [x] pip install failed. & pause & exit /b 1)
  echo ok> .deps-ok
)
if not exist ".env" copy "..\.env.example" ".env" >nul

echo [3/6] Applying database migrations...
python -m alembic upgrade head || (echo [x] Migration failed. & pause & exit /b 1)
set MIGRATE_DATABASE_URL=postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval
python -m alembic upgrade head >nul
set MIGRATE_DATABASE_URL=

echo [4/6] Loading demo data (only if the database is empty)...
python -m app.seed_if_empty

echo [5/6] Starting the API on http://localhost:8000 ...
start "Krew.sh API (keep open)" cmd /k "python -m uvicorn app.main:app --port 8000"
cd ..\frontend
if not exist "node_modules" (
  echo       Installing frontend packages, first run only...
  call npm install --silent || (echo [x] npm install failed. & pause & exit /b 1)
)

echo [6/6] Starting the website on http://localhost:5173 ...
start "Krew.sh website (keep open)" cmd /k "npm run dev"

:waitweb
ping -n 3 127.0.0.1 >nul
powershell -NoProfile -Command "try { (Invoke-WebRequest -UseBasicParsing http://localhost:8000/api/health -TimeoutSec 2) | Out-Null; (Invoke-WebRequest -UseBasicParsing http://localhost:5173 -TimeoutSec 2) | Out-Null; exit 0 } catch { exit 1 }" || goto waitweb
start "" http://localhost:5173/login

echo.
echo  Krew.sh is running at http://localhost:5173
echo  Sign in: alice@example.com / fovea-demo-123   (staff: staff@example.com)
echo  To stop: close the two "Krew.sh" windows. Reset demo data: run reset-demo.bat
echo.
pause
