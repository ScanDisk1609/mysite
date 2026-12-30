@echo off
chcp 65001 >nul
rem ============================================================
rem  Обновление базы shop.db
rem  Запускать двойным щелчком из корня проекта (база: instance\shop.db)
rem ============================================================
cd /d %~dp0

echo.
echo === Обновление базы shop.db ===
echo.

set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY (
    where py >nul 2>nul && set "PY=py"
)
if not defined PY (
    echo [ОШИБКА] Python не найден. Установите Python и повторите.
    pause
    exit /b 1
)

if not exist instance\shop.db (
    echo [ОШИБКА] Файл instance\shop.db не найден:
    echo         %cd%
    echo Положите этот bat-файл рядом с базой и запустите снова.
    pause
    exit /b 1
)

if not exist tools\update_db.py (
    echo [ОШИБКА] Рядом с bat-файлом нет файла tools\update_db.py.
    pause
    exit /b 1
)

rem --- резервная копия ---
if exist instance\shop_backup.db del instance\shop_backup.db
copy /y instance\shop.db instance\shop_backup.db >nul
echo Резервная копия создана: instance\shop_backup.db
echo.

%PY% tools\update_db.py
if errorlevel 1 (
    echo.
    echo [ОШИБКА] Обновление не выполнено. Тексты ошибки - выше.
    echo Базу можно восстановить из shop_backup.db.
    pause
    exit /b 1
)

echo.
echo === Готово ===
pause
