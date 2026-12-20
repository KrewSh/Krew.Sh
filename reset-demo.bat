@echo off
cd /d "%~dp0backend"
echo Resetting Krew.sh demo data...
python -m app.seed
pause
