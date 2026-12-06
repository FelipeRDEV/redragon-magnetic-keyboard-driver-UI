@echo off
cd /d "%~dp0"
rem derruba qualquer servidor antigo preso na porta 8787
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8787" ^| findstr "LISTENING"') do taskkill /f /pid %%a >nul 2>&1
taskkill /f /im pythonw.exe >nul 2>&1
start "Redragon Magnetic (local server - you can minimize)" /min python -m http.server 8787 --bind 127.0.0.1
timeout /t 2 /nobreak >nul
start "" http://localhost:8787/redragon_web.html
