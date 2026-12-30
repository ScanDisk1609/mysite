# -*- coding: utf-8 -*-
from ..core import *  # noqa: F401,F403

# ────────────────────── админка: клиенты ──────────────────────────
@app.route('/admin/customers', methods=['GET', 'POST'])
def admin_customers():
    db = get_db()
    if request.method == 'POST':
        login_name = request.form.get('login', '').strip()
        email = request.form.get('email', '').strip().lower()
        name = request.form.get('name', '').strip()
        password = request.form.get('password', '')

        if not email and '@' in login_name:
            email = login_name.lower()

        if login_name.lower() == ADMIN_LOGIN:
            flash('Логин admin занять нельзя.', 'err')
        elif not login_name or not password:
            flash('Укажите логин и пароль.', 'err')
        elif '@' not in login_name and not email:
            flash('Если в логине нет символа @, обязательно укажите электронную почту.', 'err')
        elif email and not EMAIL_RE.match(email):
            flash('Введите корректный адрес электронной почты.', 'err')
        elif db.execute('SELECT 1 FROM customers WHERE LOWER_RU(login)=?',
                        (login_name.lower(),)).fetchone():
            flash('Такой логин уже занят.', 'err')
        elif email and db.execute('SELECT 1 FROM customers WHERE LOWER_RU(email)=? OR LOWER_RU(login)=?',
                                (email, email)).fetchone():
            flash('Эта электронная почта уже используется другим покупателем.', 'err')
        else:
            db.execute('INSERT INTO customers(login, email, password_hash, name) VALUES(?,?,?,?)',
                       (login_name, email, generate_password_hash(password), name))
            db.commit()
            flash('Клиент добавлен.', 'ok')
        return redirect(url_for('admin_customers'))

    rows = db.execute('SELECT c.*, (SELECT COUNT(*) FROM orders o '
                      'WHERE o.customer_id=c.id) AS n_orders, '
                      'd.name AS disc_name, d.percent AS disc_percent '
                      'FROM customers c LEFT JOIN discounts d ON d.id=c.discount_id '
                      'ORDER BY c.id').fetchall()
    discounts = db.execute('SELECT * FROM discounts ORDER BY percent').fetchall()
    return render_template('admin/customers.html', tab='customers',
                           rows=rows, discounts=discounts)

@app.route('/admin/customer/<int:cid>/edit', methods=['GET', 'POST'])
def admin_customer_edit(cid):
    db = get_db()
    c = db.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone()
    if not c:
        abort(404)
    if request.method == 'POST':
        # Логин покупателя менять запрещено — берём из БД
        login_name = c['login']
        email = request.form.get('email', '').strip().lower()
        name = request.form.get('name', '').strip()
        password = request.form.get('password', '')

        if '@' not in login_name and not email:
            flash('Для этого логина обязательно должна быть заполнена электронная почта.', 'err')
            return redirect(url_for('admin_customer_edit', cid=cid))
        if email and not EMAIL_RE.match(email):
            flash('Введите корректный адрес электронной почты.', 'err')
            return redirect(url_for('admin_customer_edit', cid=cid))
        if email and db.execute('SELECT 1 FROM customers WHERE LOWER_RU(email)=? AND id<>?',
                                (email, cid)).fetchone():
            flash('Эта электронная почта уже занята другим покупателем.', 'err')
            return redirect(url_for('admin_customer_edit', cid=cid))

        did = request.form.get('discount_id', type=int)
        if did and not db.execute('SELECT 1 FROM discounts WHERE id=?',
                                  (did,)).fetchone():
            did = None
        db.execute('UPDATE customers SET email=?, name=?, discount_id=? WHERE id=?',
                   (email, name, did, cid))
        if password:
            db.execute('UPDATE customers SET password_hash=? WHERE id=?',
                       (generate_password_hash(password), cid))
        db.commit()
        flash('Данные клиента сохранены.', 'ok')
        return redirect(url_for('admin_customers'))

    discounts = db.execute('SELECT * FROM discounts ORDER BY percent').fetchall()
    return render_template('admin/customer_form.html', tab='customers', c=c,
                           discounts=discounts)

@app.route('/admin/customer/<int:cid>/toggle', methods=['POST'])
def admin_customer_toggle(cid):
    db = get_db()
    db.execute('UPDATE customers SET is_blocked = 1 - is_blocked WHERE id=?', (cid,))
    db.commit()
    return redirect(url_for('admin_customers'))

@app.route('/admin/customer/<int:cid>/delete', methods=['POST'])
def admin_customer_delete(cid):
    db = get_db()
    db.execute('DELETE FROM order_items WHERE order_id IN '
               '(SELECT id FROM orders WHERE customer_id=?)', (cid,))
    db.execute('DELETE FROM orders WHERE customer_id=?', (cid,))
    db.execute('DELETE FROM customers WHERE id=?', (cid,))
    db.commit()
    flash('Клиент и его заказы удалены.', 'ok')
    return redirect(url_for('admin_customers'))
