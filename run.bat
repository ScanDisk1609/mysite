@echo off
chcp 65001 > nul
cd /d "%~dp0"

REM Настройки почты (замените на свои данные, без кавычек и пробелов вокруг =)
set SMTP_HOST=smtp.yandex.ru
set SMTP_PORT=465
set SMTP_USER=ivan16091985@yandex.ru
set SMTP_PASSWORD=vkkskyfyqijwabwa

if exist venv\Scripts\python.exe (
    venv\Scripts\python.exe run.py
) else if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe run.py
) else (
    python run.py
)

pause
