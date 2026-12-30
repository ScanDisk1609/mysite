# -*- coding: utf-8 -*-
import math
from ..core import *  # noqa: F401,F403
from ..mailer import send_order_changes_proposal, send_order_status_changed

ALLOWED_ADMIN_PER_PAGE = (10, 20, 50, 100)

def _build_admin_page_range(current_page, total_pages):
    if total_pages <= 7:
        return list(range(1, total_pages + 1))
    pages = [1]
    if current_page > 3:
        pages.append(None)
    start = max(2, current_page - 1)
    end = min(total_pages - 1, current_page + 1)
    for p in range(start, end + 1):
        pages.append(p)
    if current_page < total_pages - 2:
        pages.append(None)
    pages.append(total_pages)
    return pages

# ────────────────────── админка: заказы ───────────────────────────
@app.route('/admin/orders')
def admin_orders():
    db = get_db()
    rows = db.execute('SELECT o.*, c.login AS cust_login, c.email AS cust_email '
        'FROM orders o LEFT JOIN customers c ON c.id=o.customer_id '
        'ORDER BY o.id DESC').fetchall()
    cust = request.args.get('cust', '').strip()
    date_from = request.args.get('date_from', '').strip()
    date_to = request.args.get('date_to', '').strip()

    per_page = request.args.get('per_page', type=int, default=20)
    if per_page not in ALLOWED_ADMIN_PER_PAGE:
        per_page = 20

    def parse_date(s):
        for f in ('%Y-%m-%d', '%d.%m.%Y'):
            try:
                return datetime.strptime(s, f).date()
            except ValueError:
                pass
        return None
    d_from, d_to = parse_date(date_from), parse_date(date_to)
    customers = db.execute('SELECT * FROM customers ORDER BY login').fetchall()

    filtered = []
    for o in rows:
        if cust and (o['cust_login'] or '').lower() != cust.lower():
            continue
        od = None
        if o['created_at']:
            try:
                od = datetime.strptime(o['created_at'][:10], '%d.%m.%Y').date()
            except ValueError:
                od = None
        if d_from and (od is None or od < d_from):
            continue
        if d_to and (od is None or od > d_to):
            continue
        filtered.append(o)

    total_count = len(filtered)
    total_pages = max(1, math.ceil(total_count / per_page)) if total_count else 1

    page = request.args.get('page', type=int, default=1)
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages

    offset = (page - 1) * per_page
    page_slice = filtered[offset:offset + per_page]

    out = []
    for o in page_slice:
        d = dict(o)
        d['status'] = normalize_status(o['status'])
        d['positions'] = db.execute(
            'SELECT * FROM order_items WHERE order_id=? ORDER BY id', (o['id'],)).fetchall()
        out.append(d)

    def make_url(**overrides):
        u = {'per_page': per_page}
        if cust:
            u['cust'] = cust
        if date_from:
            u['date_from'] = date_from
        if date_to:
            u['date_to'] = date_to
        u.update(overrides)
        if u.get('page') == 1:
            u.pop('page', None)
        return url_for('admin_orders', **u)

    per_page_urls = {opt: make_url(per_page=opt, page=1) for opt in ALLOWED_ADMIN_PER_PAGE}
    page_items = [
        {'num': p_num, 'url': make_url(page=p_num) if p_num else ''}
        for p_num in _build_admin_page_range(page, total_pages)
    ]
    prev_page_url = make_url(page=page - 1) if page > 1 else ''
    next_page_url = make_url(page=page + 1) if page < total_pages else ''

    return render_template('admin/orders.html', tab='orders', rows=out,
                           customers=customers, cust=cust,
                           date_from=date_from, date_to=date_to,
                           statuses=ORDER_STATUSES,
                           per_page=per_page, allowed_per_page=ALLOWED_ADMIN_PER_PAGE,
                           per_page_urls=per_page_urls,
                           page=page, total_pages=total_pages, page_items=page_items,
                           prev_page_url=prev_page_url, next_page_url=next_page_url,
                           total_count=total_count)

@app.route('/admin/order/<int:oid>/status', methods=['POST'])
def admin_order_status(oid):
    db = get_db()
    new = request.form.get('status', '')
    order = db.execute(
        'SELECT o.*, c.login AS cust_login, c.email AS cust_email '
        'FROM orders o LEFT JOIN customers c ON c.id=o.customer_id WHERE o.id=?',
        (oid,)
    ).fetchone()
    if new in ORDER_STATUSES and order:
        old_status = normalize_status(order['status'])
        db.execute('UPDATE orders SET status=? WHERE id=?', (new, oid))
        db.commit()

        target_email = (order['cust_email'] or '').strip()
        if not target_email and '@' in (order['cust_login'] or ''):
            target_email = order['cust_login'].strip()

        if target_email and new != old_status and new in (
            'Принят на сборку', 'Ожидает оплату', 'Оплачен и готов к выдаче'
        ):
            send_order_status_changed(
                to_email=target_email,
                order_id=oid,
                customer_name=order['name'],
                new_status=new,
            )

        flash('Статус заказа №%d обновлён.' % oid, 'ok')
    else:
        flash('Не удалось изменить статус.', 'err')
    return redirect(url_for('admin_orders'))

@app.route('/admin/order/<int:oid>/qty', methods=['POST'])
def admin_order_qty(oid):
    db = get_db()
    order = db.execute(
        'SELECT o.*, c.login AS cust_login, c.email AS cust_email '
        'FROM orders o LEFT JOIN customers c ON c.id=o.customer_id WHERE o.id=?',
        (oid,)
    ).fetchone()
    if not order:
        abort(404)
    if normalize_status(order['status']) != ORDER_STATUSES[0]:
        flash('Количество можно менять только у заказа со статусом «Согласование».', 'err')
        return redirect(url_for('admin_orders'))
    items = db.execute('SELECT * FROM order_items WHERE order_id=? ORDER BY id',
                       (oid,)).fetchall()
    new_qty = {}
    for it in items:
        try:
            q = max(0, int(request.form.get('qty_%d' % it['id'])))
        except (TypeError, ValueError):
            q = it['qty']
        new_qty[it['id']] = q
    if not any(q > 0 for q in new_qty.values()):
        flash('Нельзя удалить все позиции заказа.', 'err')
        return redirect(url_for('admin_orders'))
    old_qty, total, changes_list = {}, 0, []
    for it in items:
        q = new_qty[it['id']]
        if q != it['qty']:
            old_qty[str(it['id'])] = it['qty']
            changes_list.append({
                'name': it['product_name'],
                'old': it['qty'],
                'new': q,
            })
            db.execute('UPDATE order_items SET qty=? WHERE id=?', (q, it['id']))
        total += (it['price'] or 0) * q
    if not old_qty:
        flash('Количество не изменилось.', 'info')
        return redirect(url_for('admin_orders'))
    total = round(total * (1 - (order['discount_percent'] or 0) / 100), 2)
    db.execute('UPDATE orders SET total=?, pending_confirm=1, pending_changes=? WHERE id=?',
               (total, json.dumps(old_qty, ensure_ascii=False), oid))
    db.commit()

    target_email = (order['cust_email'] or '').strip()
    if not target_email and '@' in (order['cust_login'] or ''):
        target_email = order['cust_login'].strip()

    if target_email:
        send_order_changes_proposal(
            to_email=target_email,
            order_id=oid,
            customer_name=order['name'],
            changes=changes_list,
            new_total_str=fmt_price(total),
        )

    flash('Заказ обновлён. Клиент получил уведомление и должен подтвердить изменения в разделе «Мои заказы».', 'ok')
    return redirect(url_for('admin_orders'))
