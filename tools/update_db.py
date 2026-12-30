# -*- coding: utf-8 -*-
# Обновление базы shop.db для мини-магазина на Flask.
# Запускается из run_updates.bat (или вручную: python tools/update_db.py).
# Каждое обновление идемпотентно: повторный запуск ничего не ломает.
import os
import sys
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'instance', 'shop.db')

ORDER_STATUSES = ['Согласование', 'Согласовано', 'Принят на сборку',
                  'Ожидает оплату', 'Оплачен и готов к выдаче']


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------
# НИЖЕ ДОБАВЛЯЮТСЯ НОВЫЕ ОБНОВЛЕНИЯ: одна функция = один шаг.
# Функция должна быть безопасна для повторного запуска.
# ---------------------------------------------------------------

def update_add_status_column(db):
    # Шаг 1: колонка status в orders (нужна для статусов заказов).
    cols = {r['name'] for r in db.execute('PRAGMA table_info(orders)')}
    if 'status' in cols:
        return 'уже есть'
    db.execute("ALTER TABLE orders ADD COLUMN status TEXT DEFAULT 'Согласование'")
    db.execute("UPDATE orders SET status='Согласование' WHERE status IS NULL")
    return 'добавлена'


def update_fill_default_status(db):
    # Шаг 2: у всех заказов без статуса проставить 'Согласование'.
    cols = {r['name'] for r in db.execute('PRAGMA table_info(orders)')}
    if 'status' not in cols:
        return 'нет колонки status'
    cur = db.execute("UPDATE orders SET status='Согласование' "
                     "WHERE status IS NULL OR status=''")
    return 'обновлено заказов: %d' % cur.rowcount


def update_add_confirmation_columns(db):
    # Шаг 3: колонки подтверждения изменения количества клиентом.
    cols = {r['name'] for r in db.execute('PRAGMA table_info(orders)')}
    if 'pending_confirm' in cols and 'pending_changes' in cols:
        return 'уже есть'
    if 'pending_confirm' not in cols:
        db.execute('ALTER TABLE orders ADD COLUMN pending_confirm INTEGER DEFAULT 0')
    if 'pending_changes' not in cols:
        db.execute("ALTER TABLE orders ADD COLUMN pending_changes TEXT DEFAULT ''")
    return 'добавлены'


def update_create_discounts_table(db):
    # Шаг 4: таблица скидок.
    db.execute('CREATE TABLE IF NOT EXISTS discounts ('
               'id INTEGER PRIMARY KEY AUTOINCREMENT, '
               'name TEXT NOT NULL, percent REAL NOT NULL DEFAULT 0)')
    return 'создана/уже есть'


def update_add_customer_discount(db):
    # Шаг 5: ссылка клиента на скидку.
    cols = {r['name'] for r in db.execute('PRAGMA table_info(customers)')}
    if 'discount_id' in cols:
        return 'уже есть'
    db.execute('ALTER TABLE customers ADD COLUMN discount_id INTEGER')
    return 'добавлена'


def update_add_order_discount(db):
    # Шаг 6: снимок процента скидки в заказе.
    cols = {r['name'] for r in db.execute('PRAGMA table_info(orders)')}
    if 'discount_percent' in cols:
        return 'уже есть'
    db.execute('ALTER TABLE orders ADD COLUMN discount_percent REAL DEFAULT 0')
    return 'добавлена'


UPDATES = [
    ('Колонка status в orders', update_add_status_column),
    ('Статус "Согласование" у заказов без статуса', update_fill_default_status),
    ('Колонки подтверждения изменений (pending_confirm, pending_changes)',
     update_add_confirmation_columns),
    ('Таблица скидок', update_create_discounts_table),
    ('Ссылка на скидку у клиента', update_add_customer_discount),
    ('Скидка в заказе (discount_percent)', update_add_order_discount),
]


def main():
    if not os.path.exists(DB_PATH):
        print('[ОШИБКА] Файл shop.db не найден в папке instance: %s' % DB_PATH)
        return 1
    db = get_db()
    try:
        for title, step in UPDATES:
            try:
                result = step(db)
                db.commit()
                print('[OK] %s: %s' % (title, result))
            except Exception as exc:
                db.rollback()
                print('[ОШИБКА] %s: %s' % (title, exc))
                return 1
    finally:
        db.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
