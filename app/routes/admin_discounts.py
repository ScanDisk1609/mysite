# -*- coding: utf-8 -*-
from ..core import *  # noqa: F401,F403

# ───────────────────────── скидки ────────────────────────────────
@app.route('/admin/discounts', methods=['GET', 'POST'])
def admin_discounts():
    db = get_db()
    if request.method == 'POST':
        if request.form.get('action') == 'assign':
            cid = request.form.get('cid', type=int)
            did = request.form.get('discount_id', type=int)
            q_back = request.form.get('q', '').strip()
            db.execute('UPDATE customers SET discount_id=? WHERE id=?', (did, cid))
            db.commit()
            flash('Скидка клиента обновлена.', 'ok')
            if q_back:
                return redirect(url_for('admin_discounts', q=q_back))
            return redirect(url_for('admin_discounts'))
        name = request.form.get('name', '').strip()
        percent = parse_price(request.form.get('percent'))
        if not name or percent is None or not (0 < percent < 100):
            flash('Укажите название и процент больше 0 и меньше 100.', 'err')
        elif db.execute('SELECT 1 FROM discounts WHERE LOWER_RU(name)=?',
                        (name.lower(),)).fetchone():
            flash('Скидка с таким названием уже есть.', 'err')
        else:
            db.execute('INSERT INTO discounts(name, percent) VALUES(?,?)',
                       (name, percent))
            db.commit()
            flash('Скидка добавлена.', 'ok')
        return redirect(url_for('admin_discounts'))

    q = request.args.get('q', '').strip()
    rows = db.execute('SELECT d.*, (SELECT COUNT(*) FROM customers c '
                      'WHERE c.discount_id=d.id) AS n_clients '
                      'FROM discounts d ORDER BY d.percent').fetchall()

    if q:
        like = '%' + lower_ru(q) + '%'
        customers = db.execute(
            'SELECT c.*, d.name AS disc_name, d.percent AS disc_percent '
            'FROM customers c LEFT JOIN discounts d ON d.id=c.discount_id '
            'WHERE LOWER_RU(c.login) LIKE ? OR LOWER_RU(c.email) LIKE ? OR LOWER_RU(c.name) LIKE ? '
            'ORDER BY c.login',
            (like, like, like)
        ).fetchall()
    else:
        customers = db.execute(
            'SELECT c.*, d.name AS disc_name, d.percent AS disc_percent '
            'FROM customers c LEFT JOIN discounts d ON d.id=c.discount_id '
            'ORDER BY c.login'
        ).fetchall()

    return render_template('admin/discounts.html', tab='discounts',
                           rows=rows, customers=customers, q=q)

@app.route('/admin/discount/<int:did>/edit', methods=['POST'])
def admin_discount_edit(did):
    db = get_db()
    if not db.execute('SELECT 1 FROM discounts WHERE id=?', (did,)).fetchone():
        abort(404)
    name = request.form.get('name', '').strip()
    percent = parse_price(request.form.get('percent'))
    if not name or percent is None or not (0 < percent < 100):
        flash('Укажите название и процент больше 0 и меньше 100.', 'err')
    elif db.execute('SELECT 1 FROM discounts WHERE LOWER_RU(name)=? AND id<>?',
                    (name.lower(), did)).fetchone():
        flash('Скидка с таким названием уже есть.', 'err')
    else:
        db.execute('UPDATE discounts SET name=?, percent=? WHERE id=?',
                   (name, percent, did))
        db.commit()
        flash('Скидка сохранена.', 'ok')
    return redirect(url_for('admin_discounts'))

@app.route('/admin/discount/<int:did>/delete', methods=['POST'])
def admin_discount_delete(did):
    db = get_db()
    db.execute('UPDATE customers SET discount_id=NULL WHERE discount_id=?', (did,))
    db.execute('DELETE FROM discounts WHERE id=?', (did,))
    db.commit()
    flash('Скидка удалена и снята со всех клиентов.', 'ok')
    return redirect(url_for('admin_discounts'))

@app.route('/admin/customer/<int:cid>/discount', methods=['POST'])
def admin_customer_discount(cid):
    db = get_db()
    if not db.execute('SELECT 1 FROM customers WHERE id=?', (cid,)).fetchone():
        abort(404)
    did = request.form.get('discount_id', type=int)
    if did and not db.execute('SELECT 1 FROM discounts WHERE id=?', (did,)).fetchone():
        did = None
    db.execute('UPDATE customers SET discount_id=? WHERE id=?', (did, cid))
    db.commit()
    flash('Скидка клиента обновлена.', 'ok')
    return redirect(url_for('admin_customers'))
