@echo off
cd /d "%~dp0backend"
echo Resetting Fovea demo data...
python -m app.seed
pause
