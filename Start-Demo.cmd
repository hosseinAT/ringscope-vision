@echo off
setlocal
cd /d "%~dp0"
echo Docker Desktop mit Linux-Containern muss laufen.
echo Der erste Build laedt Modelle und trainiert die Pruefung.
docker compose up --wait --wait-timeout 240 --build
if errorlevel 1 (
  echo Start fehlgeschlagen. Docker Desktop und Port 8051 pruefen.
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8051"
echo Zum Beenden im Projektordner docker compose stop ausfuehren.
pause
