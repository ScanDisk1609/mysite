# -*- coding: utf-8 -*-
from flask import jsonify
from ..core import *  # noqa: F401,F403
from ..mailer import (send_order_created, send_order_admin_notify,
                      send_order_customer_decision)

def _is_ajax():
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest'

def _login_redirect_url():
    nxt = request.referrer or '/'
    if '://' in nxt:
        from urllib.parse import urlparse
        p = urlparse(nxt)
        nxt = p.path + ('?' + p.query if p.query else '')
    if not nxt.startswith('/'):
        nxt = '/'
    return url_for('login', next=nxt)

# ──────────────────────── корзина и заказы ────────────────────────
@app.route('/cart/add/<int:pid>', methods=['GET', 'POST'])
def cart_add(pid):
    if not session.get('customer_id'):
        flash('Войдите, чтобы добавлять товары в корзину.', 'info')
        redir = _login_redirect_url()
        if _is_ajax():
            return jsonify({'ok': False, 'redirect': redir})
        return redirect(redir)
    db = get_db()
    if not db.execute('SELECT 1 FROM products WHERE id=?', (pid,)).fetchone():
        if _is_ajax():
            return jsonify({'ok': False, 'error': 'Товар не найден.'}), 404
        flash('Товар не найден.', 'err')
        return redirect(url_for('index'))
    cart = session.setdefault('cart', {})
    cart[str(pid)] = cart.get(str(pid), 0) + 1
    session.modified = True
    if _is_ajax():
        return jsonify({
            'ok': True,
            'qty': cart[str(pid)],
            'cart_count': sum(cart.values()),
        })
    flash('Товар добавлен в корзину.', 'ok')
    return redirect(request.referrer or url_for('cart'))

def _calc_cart_summary(db, cart_dict, cid):
    items_data = {}
    subtotal = 0.0
    for pid_s, qty in cart_dict.items():
        p = db.execute('SELECT id, price FROM products WHERE id=?', (int(pid_s),)).fetchone()
        if p:
            q = max(1, int(qty))
            row_sum = round(p['price'] * q, 2)
            items_data[str(p['id'])] = {
                'qty': q,
                'sum': row_sum,
                'sum_str': fmt_price(row_sum),
            }
            subtotal += p['price'] * q
    subtotal = round(subtotal, 2)
    disc = customer_discount_percent(db, cid) if cid else 0
    disc_amount = round(subtotal * disc / 100, 2)
    total = round(subtotal - disc_amount, 2)
    return {
        'items': items_data,
        'subtotal': subtotal,
        'subtotal_str': fmt_price(subtotal),
        'disc_percent': disc,
        'disc_amount': disc_amount,
        'disc_amount_str': fmt_price(disc_amount),
        'total': total,
        'total_str': fmt_price(total),
        'cart_count': sum(cart_dict.values()),
    }

@app.route('/cart/update/<int:pid>', methods=['POST'])
def cart_update(pid):
    if not session.get('customer_id'):
        flash('Войдите, чтобы пользоваться корзиной.', 'info')
        redir = _login_redirect_url()
        if _is_ajax():
            return jsonify({'ok': False, 'redirect': redir})
        return redirect(redir)
    qty = request.form.get('qty', type=int, default=1)
    cart = session.setdefault('cart', {})
    if qty <= 0:
        cart.pop(str(pid), None)
        new_qty = 0
    else:
        cart[str(pid)] = qty
        new_qty = qty
    session.modified = True
    if _is_ajax():
        db = get_db()
        summary = _calc_cart_summary(db, cart, session.get('customer_id'))
        item_info = summary['items'].get(str(pid), {'qty': 0, 'sum': 0, 'sum_str': '0'})
        return jsonify({
            'ok': True,
            'qty': new_qty,
            'item_sum_str': item_info['sum_str'],
            'subtotal_str': summary['subtotal_str'],
            'disc_percent': summary['disc_percent'],
            'disc_amount_str': summary['disc_amount_str'],
            'total_str': summary['total_str'],
            'cart_count': summary['cart_count'],
            'empty': len(summary['items']) == 0,
        })
    nxt = request.form.get('next', '')
    if nxt.startswith('/'):
        return redirect(nxt)
    return redirect(url_for('cart'))

@app.route('/cart/remove/<int:pid>', methods=['GET', 'POST'])
def cart_remove(pid):
    if not session.get('customer_id'):
        flash('Войдите, чтобы пользоваться корзиной.', 'info')
        redir = _login_redirect_url()
        if _is_ajax():
            return jsonify({'ok': False, 'redirect': redir})
        return redirect(redir)
    cart = session.setdefault('cart', {})
    cart.pop(str(pid), None)
    session.modified = True
    if _is_ajax():
        db = get_db()
        summary = _calc_cart_summary(db, cart, session.get('customer_id'))
        return jsonify({
            'ok': True,
            'qty': 0,
            'subtotal_str': summary['subtotal_str'],
            'disc_percent': summary['disc_percent'],
            'disc_amount_str': summary['disc_amount_str'],
            'total_str': summary['total_str'],
            'cart_count': summary['cart_count'],
            'empty': len(summary['items']) == 0,
        })
    return redirect(url_for('cart'))

@app.route('/cart')
def cart():
    db = get_db()
    items, total = [], 0
    for pid_s, qty in session.get('cart', {}).items():
        p = db.execute('SELECT p.*, %s AS img FROM products p WHERE p.id=?'
                       % main_img_subquery(), (int(pid_s),)).fetchone()
        if p:
            qty = max(1, int(qty))
            items.append({'p': p, 'qty': qty, 'sum': p['price'] * qty})
            total += p['price'] * qty
    cid = session.get('customer_id')
    disc = customer_discount_percent(db, cid) if cid else 0
    disc_amount = round(total * disc / 100, 2)
    total = round(total - disc_amount, 2)
    customer = db.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone() if cid else None
    return render_template('shop/cart.html', items=items, total=total,
                           subtotal=round(total + disc_amount, 2),
                           disc_percent=disc, disc_amount=disc_amount,
                           customer=customer)

@app.route('/checkout', methods=['POST'])
def checkout():
    if not session.get('customer_id'):
        return redirect(url_for('login', next='/cart'))
    db = get_db()
    name = request.form.get('name', '').strip()
    phone = request.form.get('phone', '').strip()
    address = request.form.get('address', '').strip()
    if not (name and phone and address):
        flash('Заполните имя, телефон и адрес.', 'err')
        return redirect(url_for('cart'))
    cart = session.get('cart', {})
    if not cart:
        flash('Корзина пуста.', 'err')
        return redirect(url_for('cart'))
    total, rows, mail_items = 0, [], []
    for pid_s, qty in cart.items():
        p = db.execute('SELECT * FROM products WHERE id=?', (int(pid_s),)).fetchone()
        if p:
            qty = max(1, int(qty))
            item_sum = round(p['price'] * qty, 2)
            rows.append((p['id'], p['name'], p['price'], qty))
            mail_items.append({
                'name': p['name'],
                'qty': qty,
                'price_str': fmt_price(p['price']),
                'sum_str': fmt_price(item_sum),
            })
            total += p['price'] * qty
    if not rows:
        flash('Корзина пуста.', 'err')
        return redirect(url_for('cart'))
    disc = customer_discount_percent(db, session['customer_id'])
    disc_amount = round(total * disc / 100, 2)
    total = round(total - disc_amount, 2)
    cur = db.execute(
        'INSERT INTO orders(customer_id, created_at, name, phone, address, '
        'total, status, discount_percent) VALUES(?,?,?,?,?,?,?,?)',
        (session['customer_id'], datetime.now().strftime('%d.%m.%Y %H:%M'),
         name, phone, address, total, ORDER_STATUSES[0], disc))
    oid = cur.lastrowid
    for pid, pname, price, qty in rows:
        db.execute('INSERT INTO order_items(order_id, product_id, product_name, price, qty) '
                   'VALUES(?,?,?,?,?)', (oid, pid, pname, price, qty))
    cust = db.execute('SELECT * FROM customers WHERE id=?',
                      (session['customer_id'],)).fetchone()
    if cust and (not cust['phone'] or not cust['address']):
        db.execute('UPDATE customers SET phone=?, address=? WHERE id=?',
                   (cust['phone'] or phone, cust['address'] or address, session['customer_id']))
    db.commit()

    session['cart'] = {}
    session.modified = True

    cust_email = (cust['email'] if cust and 'email' in cust.keys() and cust['email'] else (cust['login'] if cust else ''))
    total_str = fmt_price(total)

    sent_cust = send_order_created(
        to_email=cust_email,
        order_id=oid,
        customer_name=name,
        phone=phone,
        address=address,
        items=mail_items,
        total_str=total_str,
        disc_percent=disc,
    )

    contacts = get_contacts()
    admin_email = (contacts.get('email') or '').strip()
    if admin_email and admin_email.lower() != cust_email.lower():
        send_order_admin_notify(
            admin_email=admin_email,
            order_id=oid,
            customer_login=cust['login'] if cust else cust_email,
            customer_name=name,
            phone=phone,
            address=address,
            items=mail_items,
            total_str=total_str,
            disc_percent=disc,
        )

    if sent_cust and '@' in cust_email:
        flash(f'Заказ №{oid} оформлен! Письмо с деталями отправлено на {cust_email}.', 'ok')
    else:
        flash(f'Заказ №{oid} оформлен! Он появился в разделе «Мои заказы».', 'ok')
    return redirect(url_for('my_orders'))

@app.route('/my-orders')
def my_orders():
    db = get_db()
    orders = []
    for o in db.execute('SELECT * FROM orders WHERE customer_id=? ORDER BY id DESC',
                        (session['customer_id'],)).fetchall():
        d = dict(o)
        d['status'] = normalize_status(o['status'])
        d['changes'] = []
        d['changes_map'] = {}
        orders.append(d)
    items = {}
    for r in db.execute('SELECT oi.* FROM order_items oi '
                        'JOIN orders o ON o.id=oi.order_id '
                        'WHERE o.customer_id=?',
                        (session['customer_id'],)).fetchall():
        items.setdefault(r['order_id'], []).append(r)
    for o in orders:
        if not o.get('pending_confirm'):
            continue
        try:
            saved = json.loads(o['pending_changes'] or '{}')
        except ValueError:
            saved = {}
        for it in items.get(o['id'], []):
            if str(it['id']) in saved:
                o['changes'].append({'name': it['product_name'],
                                     'old': saved[str(it['id'])],
                                     'new': it['qty']})
                o['changes_map'][it['id']] = saved[str(it['id'])]
    return render_template('shop/my_orders.html', orders=orders, items=items)

def _client_order(db, oid):
    return db.execute('SELECT * FROM orders WHERE id=? AND customer_id=?',
                      (oid, session['customer_id'])).fetchone()

@app.route('/order/<int:oid>/confirm', methods=['POST'])
def order_confirm(oid):
    db = get_db()
    o = _client_order(db, oid)
    if not o:
        abort(404)
    if o['pending_confirm']:
        db.execute('DELETE FROM order_items WHERE order_id=? AND qty=0', (oid,))
        left = db.execute('SELECT COUNT(*) FROM order_items WHERE order_id=?',
                          (oid,)).fetchone()[0]
        if left == 0:
            db.rollback()
            flash('Нельзя удалить все позиции заказа.', 'err')
            return redirect(url_for('my_orders'))
        new_status = 'Согласовано' if o['status'] == 'Согласование' else normalize_status(o['status'])
        db.execute(
            "UPDATE orders SET pending_confirm=0, pending_changes='', status=? WHERE id=?",
            (new_status, oid))
        cust = db.execute('SELECT login, email FROM customers WHERE id=?',
                          (session['customer_id'],)).fetchone()
        db.commit()

        contacts = get_contacts()
        admin_email = (contacts.get('email') or '').strip()
        cust_login = cust['login'] if cust else ''
        if admin_email:
            send_order_customer_decision(
                admin_email=admin_email,
                order_id=oid,
                customer_login=cust_login,
                customer_name=o['name'],
                accepted=True,
                new_status=new_status,
                total_str=fmt_price(o['total']),
            )
        flash('Изменения подтверждены.', 'ok')
    return redirect(url_for('my_orders'))

@app.route('/order/<int:oid>/reject', methods=['POST'])
def order_reject(oid):
    db = get_db()
    o = _client_order(db, oid)
    if not o:
        abort(404)
    if o['pending_confirm']:
        try:
            saved = json.loads(o['pending_changes'] or '{}')
        except ValueError:
            saved = {}
        total = 0
        for it in db.execute('SELECT * FROM order_items WHERE order_id=?',
                             (oid,)).fetchall():
            if str(it['id']) in saved:
                db.execute('UPDATE order_items SET qty=? WHERE id=?',
                           (saved[str(it['id'])], it['id']))
                total += (it['price'] or 0) * saved[str(it['id'])]
            else:
                total += (it['price'] or 0) * (it['qty'] or 0)
        total = round(total * (1 - (o['discount_percent'] or 0) / 100), 2)
        db.execute('UPDATE orders SET total=?, pending_confirm=0, pending_changes=? WHERE id=?',
                   (total, '', oid))
        cust = db.execute('SELECT login, email FROM customers WHERE id=?',
                          (session['customer_id'],)).fetchone()
        db.commit()

        contacts = get_contacts()
        admin_email = (contacts.get('email') or '').strip()
        cust_login = cust['login'] if cust else ''
        if admin_email:
            send_order_customer_decision(
                admin_email=admin_email,
                order_id=oid,
                customer_login=cust_login,
                customer_name=o['name'],
                accepted=False,
                new_status=normalize_status(o['status']),
                total_str=fmt_price(total),
            )
        flash('Изменения отклонены — количество возвращено к прежнему.', 'info')
    return redirect(url_for('my_orders'))
