# -*- coding: utf-8 -*-
'''Мини-магазин: витрина + админка + авторизация клиентов, SQLite, Flask.'''
import json
import os
import random
import re
import sqlite3
import html as htmllib
from datetime import datetime, timedelta

from flask import (Flask, abort, flash, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from app.mailer import send_verification_code, send_email_change_code

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(PKG_DIR)
INSTANCE_DIR = os.path.join(BASE_DIR, 'instance')
os.makedirs(INSTANCE_DIR, exist_ok=True)
DB_PATH = os.path.join(INSTANCE_DIR, 'shop.db')
UPLOAD_DIR = os.path.join(PKG_DIR, 'static', 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
ADMIN_LOGIN, ADMIN_PASSWORD = 'admin', 'admin123'
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

app = Flask(__name__)
app.secret_key = 'shop-secret-change-me'

# ────────────────────────────── база ──────────────────────────────
SCHEMA = '''
CREATE TABLE IF NOT EXISTS categories (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    parent_id INTEGER
);
CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    price       REAL NOT NULL DEFAULT 0,
    description TEXT DEFAULT '',
    category_id INTEGER
);
CREATE TABLE IF NOT EXISTS product_images (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    filename   TEXT NOT NULL,
    is_main    INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS customers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    login         TEXT UNIQUE NOT NULL,
    email         TEXT DEFAULT '',
    password_hash TEXT NOT NULL,
    name          TEXT DEFAULT '',
    phone         TEXT DEFAULT '',
    address       TEXT DEFAULT '',
    is_blocked    INTEGER DEFAULT 0,
    discount_id   INTEGER
);
CREATE TABLE IF NOT EXISTS email_verifications (
    email         TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    name          TEXT DEFAULT '',
    code          TEXT NOT NULL,
    expires_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contacts (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    phone         TEXT DEFAULT '',
    email         TEXT DEFAULT '',
    address       TEXT DEFAULT '',
    hours         TEXT DEFAULT '',
    extra         TEXT DEFAULT '',
    map_url       TEXT DEFAULT '',
    about_company TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    created_at  TEXT,
    name        TEXT, phone TEXT, address TEXT,
    total       REAL DEFAULT 0,
    status      TEXT DEFAULT 'Согласование',
    pending_confirm INTEGER DEFAULT 0,
    pending_changes TEXT DEFAULT '',
    discount_percent REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS discounts (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name    TEXT NOT NULL,
    percent REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS order_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     INTEGER NOT NULL,
    product_id   INTEGER,
    product_name TEXT,
    price        REAL,
    qty          INTEGER
);
'''

def lower_ru(s):
    return (s or '').lower()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.create_function('LOWER_RU', 1, lower_ru)
    return conn

def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()
    migrate_db()
    db.close()

ORDER_STATUSES = ['Согласование', 'Согласовано', 'Принят на сборку', 'Ожидает оплату',
                  'Оплачен и готов к выдаче']
STATUS_BADGE = {
    'Согласование': 'st-coord',
    'Согласовано': 'st-agreed',
    'Принят на сборку': 'st-assembly',
    'Ожидает оплату': 'st-payment',
    'Оплачен и готов к выдаче': 'st-ready',
}

def normalize_status(s):
    return s if s in STATUS_BADGE else ORDER_STATUSES[0]

def migrate_db():
    '''Добавляет недостающие таблицы и колонки в уже существующую базу.'''
    db = get_db()
    db.execute('CREATE TABLE IF NOT EXISTS discounts ('
               'id INTEGER PRIMARY KEY AUTOINCREMENT, '
               'name TEXT NOT NULL, percent REAL NOT NULL DEFAULT 0)')
    db.execute('''CREATE TABLE IF NOT EXISTS email_verifications (
        email TEXT PRIMARY KEY,
        password_hash TEXT NOT NULL,
        name TEXT DEFAULT '',
        code TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS contacts (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        phone TEXT DEFAULT '',
        email TEXT DEFAULT '',
        address TEXT DEFAULT '',
        hours TEXT DEFAULT '',
        extra TEXT DEFAULT '',
        map_url TEXT DEFAULT '',
        about_company TEXT DEFAULT ''
    )''')

    c_cols = {r['name'] for r in db.execute('PRAGMA table_info(contacts)')}
    for col, ddl in [('phone', "TEXT DEFAULT ''"),
                     ('email', "TEXT DEFAULT ''"),
                     ('address', "TEXT DEFAULT ''"),
                     ('hours', "TEXT DEFAULT ''"),
                     ('extra', "TEXT DEFAULT ''"),
                     ('map_url', "TEXT DEFAULT ''"),
                     ('about_company', "TEXT DEFAULT ''")]:
        if col not in c_cols:
            db.execute('ALTER TABLE contacts ADD COLUMN %s %s' % (col, ddl))

    db.execute('INSERT OR IGNORE INTO contacts (id) VALUES (1)')

    row = db.execute('SELECT * FROM contacts WHERE id=1').fetchone()
    if row:
        d = dict(row)
        updates = {}
        if not (d.get('hours') or '').strip():
            for alt in ('work_hours', 'schedule', 'mode', 'time'):
                if (d.get(alt) or '').strip():
                    updates['hours'] = d[alt].strip()
                    break
        if not (d.get('extra') or '').strip():
            for alt in ('note', 'info', 'description', 'comment', 'text'):
                if (d.get(alt) or '').strip():
                    updates['extra'] = d[alt].strip()
                    break
        if not (d.get('map_url') or '').strip():
            for alt in ('map', 'yandex_map', 'iframe', 'widget'):
                if (d.get(alt) or '').strip():
                    updates['map_url'] = d[alt].strip()
                    break
        if updates:
            set_sql = ', '.join(f'{k}=?' for k in updates)
            db.execute(f'UPDATE contacts SET {set_sql} WHERE id=1', list(updates.values()))

    cols = {r['name'] for r in db.execute('PRAGMA table_info(customers)')}
    for col, ddl in [('discount_id', 'INTEGER'),
                     ('email', "TEXT DEFAULT ''"),
                     ('phone', "TEXT DEFAULT ''"),
                     ('address', "TEXT DEFAULT ''")]:
        if col not in cols:
            db.execute('ALTER TABLE customers ADD COLUMN %s %s' % (col, ddl))
    db.execute("UPDATE customers SET email=login WHERE (email IS NULL OR email='') AND INSTR(login, '@') > 0")

    cols = {r['name'] for r in db.execute('PRAGMA table_info(orders)')}
    for col, ddl in [('status', "TEXT DEFAULT 'Согласование'"),
                     ('pending_confirm', 'INTEGER DEFAULT 0'),
                     ('pending_changes', "TEXT DEFAULT ''"),
                     ('discount_percent', 'REAL DEFAULT 0')]:
        if col not in cols:
            db.execute('ALTER TABLE orders ADD COLUMN %s %s' % (col, ddl))
    db.commit()
    db.close()

def get_contacts():
    db = get_db()
    row = db.execute('SELECT * FROM contacts WHERE id=1').fetchone()
    if not row:
        row = db.execute('SELECT * FROM contacts ORDER BY rowid LIMIT 1').fetchone()
    db.close()
    base = {'phone': '', 'email': '', 'address': '', 'hours': '', 'extra': '', 'map_url': '', 'about_company': ''}
    if row:
        d = dict(row)
        for k in base:
            base[k] = d.get(k) or ''
        if not base['hours']:
            for alt in ('work_hours', 'schedule', 'mode', 'time'):
                if d.get(alt):
                    base['hours'] = d[alt]
                    break
        if not base['extra']:
            for alt in ('note', 'info', 'description', 'comment', 'text'):
                if d.get(alt):
                    base['extra'] = d[alt]
                    break
        if not base['map_url']:
            for alt in ('map', 'yandex_map', 'iframe', 'widget'):
                if d.get(alt):
                    base['map_url'] = d[alt]
                    break
    return base

def extract_map_src(raw):
    s = (raw or '').strip()
    if not s:
        return ''
    m = re.search(r'<iframe[^>]+src\s*=\s*(?:"([^"]+)"|\'([^\']+)\')', s, re.I)
    if m:
        s = (m.group(1) or m.group(2) or '').strip()
    if s.startswith('//'):
        s = 'https:' + s
    if re.match(r'^https?://(yandex\.[a-z]+|api-maps\.yandex\.[a-z]+)/(map-widget|maps)/', s, re.I):
        return s
    return ''

def customer_discount_percent(db, customer_id):
    '''Процент скидки клиента (0, если скидки нет или она некорректна).'''
    if not customer_id:
        return 0
    r = db.execute('SELECT d.percent FROM customers c '
                   'JOIN discounts d ON d.id=c.discount_id WHERE c.id=?',
                   (customer_id,)).fetchone()
    if r:
        try:
            p = float(r['percent'])
        except (TypeError, ValueError):
            p = 0
        if 0 < p < 100:
            return p
    return 0

# ─────────────────────────── утилиты ──────────────────────────────
def plural(n, one, few, many):
    n = abs(n) % 100
    if 11 <= n <= 19:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many

def fmt_price(v):
    if v is None:
        return ''
    if v == int(v):
        return '{:,}'.format(int(v)).replace(',', ' ')
    return '{:,.2f}'.format(v).replace(',', ' ').replace('.', ',')

def parse_price(raw):
    s = str(raw or '').replace('\u00a0', '').replace(' ', '').replace(',', '.')
    try:
        return round(float(s), 2)
    except ValueError:
        return None

def save_upload(f):
    '''Сохраняет файл с чистым именем; при совпадении — счётчик (foto_2.jpg).'''
    if not f or not f.filename:
        return None
    ext = f.filename.rsplit('.', 1)[-1].lower()
    if ext not in ALLOWED_EXT:
        return None
    name = secure_filename(f.filename)
    if '.' not in name:
        name = 'foto.' + ext
    base, e = os.path.splitext(name)
    candidate, i = name, 2
    while os.path.exists(os.path.join(UPLOAD_DIR, candidate)):
        candidate = '%s_%d%s' % (base, i, e)
        i += 1
    f.save(os.path.join(UPLOAD_DIR, candidate))
    return candidate

def delete_upload_file(filename):
    path = os.path.join(UPLOAD_DIR, filename)
    if os.path.exists(path):
        os.remove(path)

# ───────────────────── санитайзер описаний ────────────────────────
ALLOWED_TAGS = {'p', 'h1', 'h2', 'h3', 'ul', 'ol', 'li',
                'b', 'strong', 'i', 'em', 'u', 'a', 'br'}
TAG_RE = re.compile(r'<\s*(/?)\s*([a-zA-Z][a-zA-Z0-9]*)((?:\s+[^<>]*)*)\s*>', re.S)

def sanitize_html(src):
    if not src:
        return ''
    src = re.sub(r'<!--.*?-->', '', src, flags=re.S)
    src = re.sub(r'<\s*(script|style)\b[^>]*>.*?<\s*/\s*\1\s*>', '',
                 src, flags=re.S | re.I)
    def fix(m):
        slash, tag, attrs = m.group(1), m.group(2).lower(), m.group(3) or ''
        if tag not in ALLOWED_TAGS:
            return ''
        if slash:
            return '</%s>' % tag
        if tag == 'a':
            hm = re.search(r'href\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', attrs)
            href = ''
            if hm:
                href = (hm.group(1) or hm.group(2) or hm.group(3) or '').strip()
            if re.match(r'^(https?://|/|#)', href, re.I):
                return '<a href="%s">' % htmllib.escape(href, quote=True)
            return '<a>'
        return '<%s>' % tag
    return TAG_RE.sub(fix, src)

def render_description(desc):
    if not desc:
        return ''
    if '<' not in desc:
        text = htmllib.escape(desc)
        parts = [p.replace('\n', '<br>') for p in re.split(r'\n\s*\n', text) if p.strip()]
        return '<p>%s</p>' % '</p><p>'.join(parts)
    return desc

# ─────────────────── каталоги: дерево и счётчики ──────────────────
def category_tree(db):
    cats = db.execute('SELECT * FROM categories').fetchall()
    counts = {r['category_id']: r['c'] for r in
              db.execute('SELECT category_id, COUNT(*) AS c FROM products GROUP BY category_id')}
    children = {}
    for c in cats:
        children.setdefault(c['parent_id'], []).append(c)
    def total(cid):
        t = counts.get(cid, 0)
        for ch in children.get(cid, []):
            t += total(ch['id'])
        return t
    totals = {c['id']: total(c['id']) for c in cats}
    def build(pid):
        return [{'cat': c, 'children': build(c['id'])}
                for c in sorted(children.get(pid, []), key=lambda x: x['name'].lower())]
    return build(None), totals

def category_path(db, cat_id):
    path, seen = [], set()
    cur = cat_id
    while cur and cur not in seen:
        seen.add(cur)
        row = db.execute('SELECT * FROM categories WHERE id=?', (cur,)).fetchone()
        if not row:
            break
        path.append(row)
        cur = row['parent_id']
    return list(reversed(path))

def subtree_ids(db, cat_id):
    ids, stack = [], [cat_id]
    while stack:
        cid = stack.pop()
        ids.append(cid)
        stack += [r['id'] for r in db.execute(
            'SELECT id FROM categories WHERE parent_id=?', (cid,)).fetchall()]
    return ids

def flat_categories(db):
    rows = db.execute('SELECT * FROM categories').fetchall()
    children = {}
    for c in rows:
        children.setdefault(c['parent_id'], []).append(c)
    out = []
    def walk(pid, depth):
        for c in sorted(children.get(pid, []), key=lambda x: x['name'].lower()):
            out.append((c['id'], '— ' * depth + c['name']))
            walk(c['id'], depth + 1)
    walk(None, 0)
    return out

def main_img_subquery():
    return ("(SELECT filename FROM product_images i WHERE i.product_id=p.id "
            "ORDER BY i.is_main DESC, i.id LIMIT 1)")

# ─────────────────────── доступ и сессии ──────────────────────────
@app.before_request
def guard():
    if request.path.startswith('/admin') and not session.get('admin'):
        return redirect(url_for('login', next=request.path))
    if not session.get('customer_id') and not session.get('admin'):
        if request.path.startswith(('/checkout', '/my-orders', '/profile')) or request.path == '/cart':
            flash('Войдите, чтобы пользоваться корзиной и заказами.', 'info')
            return redirect(url_for('login', next=request.path))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('admin') or session.get('customer_id'):
        return redirect(url_for('index'))
    nxt = request.values.get('next', '')
    if request.method == 'POST':
        login_name = request.form.get('login', '').strip()
        password = request.form.get('password', '')
        if login_name.lower() == ADMIN_LOGIN and password == ADMIN_PASSWORD:
            session['admin'] = True
            return redirect(nxt if nxt.startswith('/') else url_for('admin_home'))
        db = get_db()
        c = db.execute('SELECT * FROM customers WHERE LOWER_RU(login)=? OR LOWER_RU(email)=?',
                       (login_name.lower(), login_name.lower())).fetchone()
        if c and c['is_blocked']:
            flash('Этот аккаунт заблокирован администратором.', 'err')
        elif c and check_password_hash(c['password_hash'], password):
            session['customer_id'] = c['id']
            session['customer_name'] = c['name'] or c['login']
            return redirect(nxt if nxt.startswith('/') else url_for('index'))
        else:
            flash('Неверный логин или пароль.', 'err')
    return render_template('auth/login.html', next=nxt)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if session.get('admin') or session.get('customer_id'):
        return redirect(url_for('index'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        password2 = request.form.get('password2', '')

        if not EMAIL_RE.match(email):
            flash('Введите корректный адрес электронной почты.', 'err')
        elif len(password) < 6:
            flash('Пароль должен содержать минимум 6 символов.', 'err')
        elif password != password2:
            flash('Пароли не совпадают.', 'err')
        else:
            db = get_db()
            exists = db.execute(
                'SELECT id FROM customers WHERE LOWER_RU(login)=? OR LOWER_RU(email)=?',
                (email, email)
            ).fetchone()
            if exists:
                flash('Покупатель с такой почтой уже зарегистрирован.', 'err')
            else:
                code = f'{random.randint(100000, 999999)}'
                expires_at = (datetime.now() + timedelta(minutes=15)).isoformat()
                pwd_hash = generate_password_hash(password)

                db.execute(
                    '''INSERT INTO email_verifications (email, password_hash, name, code, expires_at)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(email) DO UPDATE SET
                           password_hash=excluded.password_hash,
                           name=excluded.name,
                           code=excluded.code,
                           expires_at=excluded.expires_at''',
                    (email, pwd_hash, name, code, expires_at)
                )
                db.commit()

                if send_verification_code(email, code):
                    session['pending_email'] = email
                    flash(f'Код подтверждения отправлен на {email}.', 'info')
                    return redirect(url_for('verify_email'))
                else:
                    flash('Не удалось отправить письмо. Проверьте настройки почты или адрес.', 'err')

    return render_template('auth/register.html')

@app.route('/verify-email', methods=['GET', 'POST'])
def verify_email():
    if session.get('admin') or session.get('customer_id'):
        return redirect(url_for('index'))

    email = session.get('pending_email')
    if not email:
        return redirect(url_for('register'))

    if request.method == 'POST':
        user_code = request.form.get('code', '').strip()
        db = get_db()
        row = db.execute(
            'SELECT * FROM email_verifications WHERE email=?', (email,)
        ).fetchone()

        if not row:
            flash('Заявка на регистрацию не найдена. Попробуйте снова.', 'err')
            return redirect(url_for('register'))

        if datetime.now() > datetime.fromisoformat(row['expires_at']):
            flash('Срок действия кода истёк. Запросите новый код.', 'err')
        elif user_code != row['code']:
            flash('Неверный код подтверждения.', 'err')
        else:
            cur = db.execute(
                'INSERT INTO customers (login, email, password_hash, name) VALUES (?, ?, ?, ?)',
                (row['email'], row['email'], row['password_hash'], row['name'])
            )
            customer_id = cur.lastrowid
            db.execute('DELETE FROM email_verifications WHERE email=?', (email,))
            db.commit()

            session.pop('pending_email', None)
            session['customer_id'] = customer_id
            session['customer_name'] = row['name'] or row['email']
            flash('Почта подтверждена! Добро пожаловать в магазин.')
            return redirect(url_for('index'))

    return render_template('auth/verify_email.html', email=email)

@app.route('/resend-code', methods=['POST'])
def resend_code():
    email = session.get('pending_email')
    if not email:
        return redirect(url_for('register'))

    db = get_db()
    row = db.execute('SELECT * FROM email_verifications WHERE email=?', (email,)).fetchone()
    if not row:
        return redirect(url_for('register'))

    new_code = f'{random.randint(100000, 999999)}'
    new_expires = (datetime.now() + timedelta(minutes=15)).isoformat()
    db.execute(
        'UPDATE email_verifications SET code=?, expires_at=? WHERE email=?',
        (new_code, new_expires, email)
    )
    db.commit()

    if send_verification_code(email, new_code):
        flash('Новый код отправлен на вашу почту.', 'info')
    else:
        flash('Ошибка при повторной отправке письма.', 'err')
    return redirect(url_for('verify_email'))

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    cid = session.get('customer_id')
    if not cid:
        return redirect(url_for('login', next='/profile'))

    db = get_db()
    c = db.execute(
        'SELECT c.*, d.name AS disc_name, d.percent AS disc_percent '
        'FROM customers c LEFT JOIN discounts d ON d.id=c.discount_id WHERE c.id=?',
        (cid,)
    ).fetchone()
    if not c:
        session.clear()
        return redirect(url_for('login'))

    if request.method == 'POST':
        action = request.form.get('action', 'info')

        if action == 'info':
            name = request.form.get('name', '').strip()
            phone = request.form.get('phone', '').strip()
            address = request.form.get('address', '').strip()
            db.execute(
                'UPDATE customers SET name=?, phone=?, address=? WHERE id=?',
                (name, phone, address, cid)
            )
            db.commit()
            session['customer_name'] = name or c['login']
            flash('Данные профиля сохранены.', 'ok')
            return redirect(url_for('profile'))

        elif action == 'password':
            cur_pwd = request.form.get('current_password', '')
            new_pwd = request.form.get('new_password', '')
            new_pwd2 = request.form.get('new_password2', '')

            if not check_password_hash(c['password_hash'], cur_pwd):
                flash('Неверный текущий пароль.', 'err')
            elif len(new_pwd) < 6:
                flash('Новый пароль должен содержать минимум 6 символов.', 'err')
            elif new_pwd != new_pwd2:
                flash('Новые пароли не совпадают.', 'err')
            else:
                db.execute(
                    'UPDATE customers SET password_hash=? WHERE id=?',
                    (generate_password_hash(new_pwd), cid)
                )
                db.commit()
                flash('Пароль успешно изменён.', 'ok')
                return redirect(url_for('profile'))

        elif action == 'email_request':
            new_email = request.form.get('new_email', '').strip().lower()
            cur_pwd = request.form.get('email_password', '')
            cur_email = (c['email'] or '').strip().lower()

            if not EMAIL_RE.match(new_email):
                flash('Введите корректный новый адрес электронной почты.', 'err')
            elif new_email == cur_email:
                flash('Этот адрес уже указан в вашем профиле.', 'info')
            elif not check_password_hash(c['password_hash'], cur_pwd):
                flash('Неверный текущий пароль для смены почты.', 'err')
            elif db.execute('SELECT 1 FROM customers WHERE LOWER_RU(email)=? AND id<>?',
                            (new_email, cid)).fetchone():
                flash('Эта электронная почта уже занята другим покупателем.', 'err')
            else:
                code = f'{random.randint(100000, 999999)}'
                session['email_change'] = {
                    'cid': cid,
                    'new_email': new_email,
                    'code': code,
                    'expires_at': (datetime.now() + timedelta(minutes=15)).isoformat(),
                }
                if send_email_change_code(new_email, code):
                    flash(f'Код подтверждения отправлен на {new_email}.', 'info')
                else:
                    session.pop('email_change', None)
                    flash('Не удалось отправить письмо на указанный адрес.', 'err')
                return redirect(url_for('profile'))

        elif action == 'email_confirm':
            pending = session.get('email_change')
            user_code = request.form.get('email_code', '').strip()
            if not pending or pending.get('cid') != cid:
                flash('Запрос на смену почты не найден. Запросите код заново.', 'err')
            elif datetime.now() > datetime.fromisoformat(pending['expires_at']):
                session.pop('email_change', None)
                flash('Срок действия кода истёк. Запросите новый код.', 'err')
            elif user_code != pending['code']:
                flash('Неверный код подтверждения.', 'err')
            else:
                new_email = pending['new_email']
                if db.execute('SELECT 1 FROM customers WHERE LOWER_RU(email)=? AND id<>?',
                              (new_email, cid)).fetchone():
                    session.pop('email_change', None)
                    flash('Эта электронная почта уже занята другим покупателем.', 'err')
                else:
                    db.execute('UPDATE customers SET email=? WHERE id=?', (new_email, cid))
                    db.commit()
                    session.pop('email_change', None)
                    flash(f'Электронная почта успешно изменена на {new_email}.', 'ok')
                return redirect(url_for('profile'))

        elif action == 'email_cancel':
            session.pop('email_change', None)
            flash('Смена электронной почты отменена.', 'info')
            return redirect(url_for('profile'))

    pending_change = session.get('email_change')
    if pending_change and pending_change.get('cid') != cid:
        pending_change = None

    return render_template('auth/profile.html', c=c, pending_email_change=pending_change)

@app.route('/about')
def about():
    c = get_contacts()
    about_html = render_description(c.get('about_company', ''))
    return render_template('shop/about.html', about_html=about_html)

@app.route('/admin/about', methods=['GET', 'POST'])
def admin_about():
    db = get_db()
    if request.method == 'POST':
        about_company = sanitize_html(request.form.get('about_company', ''))
        db.execute('INSERT OR IGNORE INTO contacts (id) VALUES (1)')
        db.execute('UPDATE contacts SET about_company=? WHERE id=1', (about_company,))
        db.commit()
        flash('Информация «О компании» сохранена.', 'ok')
        return redirect(url_for('admin_about'))
    contacts = get_contacts()
    return render_template('admin/about.html', tab='about', contacts=contacts)

@app.route('/admin/contacts', methods=['GET', 'POST'])
def admin_contacts():
    db = get_db()
    if request.method == 'POST':
        phone = request.form.get('phone', '').strip()
        email = request.form.get('email', '').strip()
        address = request.form.get('address', '').strip()
        hours = request.form.get('hours', '').strip()
        extra = request.form.get('extra', '').strip()
        raw_map = request.form.get('map_url', '').strip()
        map_url = extract_map_src(raw_map)
        if raw_map and not map_url:
            flash('Не удалось распознать ссылку Яндекс.Карт. Вставьте код виджета из Конструктора карт Яндекс.', 'err')
        else:
            db.execute('INSERT OR IGNORE INTO contacts (id) VALUES (1)')
            db.execute(
                '''UPDATE contacts
                   SET phone=?, email=?, address=?, hours=?, extra=?, map_url=?
                   WHERE id=1''',
                (phone, email, address, hours, extra, map_url)
            )
            db.commit()
            flash('Контакты магазина сохранены.', 'ok')
        return redirect(url_for('admin_contacts'))
    contacts = get_contacts()
    return render_template('admin/contacts.html', tab='contacts', contacts=contacts)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.context_processor
def inject_globals():
    cart = session.get('cart', {})
    return {'cart_count': sum(cart.values()),
            'cart_items': cart,
            'customer_name': session.get('customer_name'),
            'is_admin': session.get('admin'),
            'contacts': get_contacts(),
            'fmt_price': fmt_price}

app.jinja_env.globals.update(plural=plural, status_badge=STATUS_BADGE)
