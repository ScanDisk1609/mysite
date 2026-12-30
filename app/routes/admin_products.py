# -*- coding: utf-8 -*-
import math
from ..core import *  # noqa: F401,F403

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

# ──────────────────────────── админка ─────────────────────────────
@app.route('/admin')
def admin_home():
    return admin_products()

@app.route('/admin/products')
def admin_products():
    db = get_db()
    q = request.args.get('q', '').strip()
    cat = request.args.get('cat', '').strip()

    per_page = request.args.get('per_page', type=int, default=20)
    if per_page not in ALLOWED_ADMIN_PER_PAGE:
        per_page = 20

    where, params = [], []
    if q:
        where.append('LOWER_RU(p.name) LIKE ?')
        params.append('%' + lower_ru(q) + '%')
    if cat == 'none':
        where.append('p.category_id IS NULL')
    elif cat.isdigit():
        ids = subtree_ids(db, int(cat)) or [-1]
        where.append('p.category_id IN (%s)' % ','.join('?' * len(ids)))
        params += ids

    cond = (' WHERE ' + ' AND '.join(where)) if where else ''
    total_count = db.execute('SELECT COUNT(*) FROM products p%s' % cond, params).fetchone()[0]
    total_pages = max(1, math.ceil(total_count / per_page)) if total_count else 1

    page = request.args.get('page', type=int, default=1)
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages

    offset = (page - 1) * per_page

    rows = db.execute(
        'SELECT p.*, c.name AS cat_name, '
        '(SELECT COUNT(*) FROM product_images i WHERE i.product_id=p.id) AS n_imgs, '
        '%s AS img FROM products p '
        'LEFT JOIN categories c ON c.id=p.category_id%s ORDER BY p.id DESC LIMIT ? OFFSET ?'
        % (main_img_subquery(), cond),
        params + [per_page, offset]
    ).fetchall()

    def make_url(**overrides):
        u = {'per_page': per_page}
        if q:
            u['q'] = q
        if cat:
            u['cat'] = cat
        u.update(overrides)
        if u.get('page') == 1:
            u.pop('page', None)
        return url_for('admin_products', **u)

    per_page_urls = {opt: make_url(per_page=opt, page=1) for opt in ALLOWED_ADMIN_PER_PAGE}
    page_items = [
        {'num': p_num, 'url': make_url(page=p_num) if p_num else ''}
        for p_num in _build_admin_page_range(page, total_pages)
    ]
    prev_page_url = make_url(page=page - 1) if page > 1 else ''
    next_page_url = make_url(page=page + 1) if page < total_pages else ''

    return render_template('admin/products.html', tab='products', rows=rows,
                           cats=flat_categories(db), q=q, cat=cat,
                           per_page=per_page, allowed_per_page=ALLOWED_ADMIN_PER_PAGE,
                           per_page_urls=per_page_urls,
                           page=page, total_pages=total_pages, page_items=page_items,
                           prev_page_url=prev_page_url, next_page_url=next_page_url,
                           total_count=total_count)

@app.route('/admin/product/new', methods=['GET', 'POST'])
def admin_product_new():
    db = get_db()
    if request.method == 'POST':
        pid = save_product(db, None)
        if pid:
            db.commit()
            flash('Товар добавлен.', 'ok')
            return redirect(url_for('admin_products'))
        return redirect(url_for('admin_product_new'))
    return render_template('admin/product_form.html', tab='products',
                           p=None, images=[], cats=flat_categories(db),
                           description='')

@app.route('/admin/product/<int:pid>/edit', methods=['GET', 'POST'])
def admin_product_edit(pid):
    db = get_db()
    p = db.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    if not p:
        abort(404)
    if request.method == 'POST':
        if save_product(db, pid):
            db.commit()
            flash('Изменения сохранены.', 'ok')
            return redirect(url_for('admin_product_edit', pid=pid))
        return redirect(url_for('admin_product_edit', pid=pid))
    images = db.execute('SELECT * FROM product_images WHERE product_id=? '
                        'ORDER BY is_main DESC, id', (pid,)).fetchall()
    return render_template('admin/product_form.html', tab='products', p=p,
                           images=images, cats=flat_categories(db),
                           description=p['description'])

def save_product(db, pid):
    name = request.form.get('name', '').strip()
    price = parse_price(request.form.get('price'))
    cat_raw = request.form.get('category_id')
    category_id = int(cat_raw) if cat_raw else None
    desc = sanitize_html(request.form.get('description', ''))
    if not name:
        flash('Укажите название товара.', 'err')
        return None
    if price is None:
        flash('Некорректная цена (пример: 1 200,50).', 'err')
        return None
    if category_id is not None and not db.execute(
            'SELECT 1 FROM categories WHERE id=?', (category_id,)).fetchone():
        category_id = None
    if pid is None:
        cur = db.execute('INSERT INTO products(name, price, description, category_id) '
                         'VALUES(?,?,?,?)', (name, price, desc, category_id))
        pid = cur.lastrowid
    else:
        db.execute('UPDATE products SET name=?, price=?, description=?, category_id=? '
                   'WHERE id=?', (name, price, desc, category_id, pid))
    has_main = db.execute('SELECT 1 FROM product_images WHERE product_id=? AND is_main=1',
                          (pid,)).fetchone()
    main_fn = save_upload(request.files.get('main_photo'))
    if main_fn:
        db.execute('INSERT INTO product_images(product_id, filename, is_main) '
                   'VALUES(?,?,?)', (pid, main_fn, 1 if not has_main else 0))
        has_main = True
    for f in request.files.getlist('photos'):
        fn = save_upload(f)
        if fn:
            is_main = 1 if not has_main else 0
            db.execute('INSERT INTO product_images(product_id, filename, is_main) '
                       'VALUES(?,?,?)', (pid, fn, is_main))
            has_main = has_main or bool(is_main)
    return pid

@app.route('/admin/product/<int:pid>/delete', methods=['POST'])
def admin_product_delete(pid):
    db = get_db()
    for img in db.execute('SELECT * FROM product_images WHERE product_id=?',
                          (pid,)).fetchall():
        delete_upload_file(img['filename'])
    db.execute('DELETE FROM product_images WHERE product_id=?', (pid,))
    db.execute('DELETE FROM products WHERE id=?', (pid,))
    db.commit()
    flash('Товар удалён вместе с фотографиями.', 'ok')
    return redirect(url_for('admin_products'))

@app.route('/admin/image/<int:iid>/delete', methods=['POST'])
def admin_image_delete(iid):
    db = get_db()
    img = db.execute('SELECT * FROM product_images WHERE id=?', (iid,)).fetchone()
    if not img:
        abort(404)
    pid, was_main = img['product_id'], img['is_main']
    delete_upload_file(img['filename'])
    db.execute('DELETE FROM product_images WHERE id=?', (iid,))
    if was_main:
        nxt = db.execute('SELECT id FROM product_images WHERE product_id=? '
                         'ORDER BY id LIMIT 1', (pid,)).fetchone()
        if nxt:
            db.execute('UPDATE product_images SET is_main=1 WHERE id=?', (nxt['id'],))
    db.commit()
    flash('Фото удалено.', 'ok')
    return redirect(url_for('admin_product_edit', pid=pid))
