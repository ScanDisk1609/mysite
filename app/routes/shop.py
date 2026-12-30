# -*- coding: utf-8 -*-
import math
from flask import jsonify
from ..core import *  # noqa: F401,F403

ALLOWED_PER_PAGE = (12, 24, 36, 48)

def _build_products_query(db, cat_id, q):
    where, params = [], []
    if cat_id:
        ids = subtree_ids(db, cat_id) or [-1]
        where.append('p.category_id IN (%s)' % ','.join('?' * len(ids)))
        params += ids
    if q:
        like = '%' + lower_ru(q) + '%'
        where.append("(LOWER_RU(p.name) LIKE ? OR LOWER_RU(p.description) LIKE ?)")
        params += [like, like]
    cond = (' WHERE ' + ' AND '.join(where)) if where else ''
    return cond, params

def _build_page_range(current_page, total_pages):
    """Формирует компактный список номеров страниц с многоточиями (None)."""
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

# ───────────────────────── витрина ────────────────────────────────
@app.route('/')
def index():
    q = request.args.get('q', '').strip()
    cat_id = request.args.get('cat', type=int)
    view = request.args.get('view', 'tile')
    if view not in ('tile', 'list'):
        view = 'tile'

    per_page = request.args.get('per_page', type=int, default=12)
    if per_page not in ALLOWED_PER_PAGE:
        per_page = 12

    db = get_db()
    tree_nodes, totals = category_tree(db)
    cond, params = _build_products_query(db, cat_id, q)

    total_count = db.execute('SELECT COUNT(*) FROM products p%s' % cond, params).fetchone()[0]
    total_pages = max(1, math.ceil(total_count / per_page)) if total_count else 1

    page = request.args.get('page', type=int, default=1)
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages

    offset = (page - 1) * per_page

    products = db.execute(
        'SELECT p.*, %s AS img FROM products p%s ORDER BY p.id DESC LIMIT ? OFFSET ?'
        % (main_img_subquery(), cond),
        params + [per_page, offset]
    ).fetchall()

    crumbs = [{'id': None, 'name': 'Каталог'}]
    open_ids = set()
    if cat_id:
        path = category_path(db, cat_id)
        crumbs += [{'id': r['id'], 'name': r['name']} for r in path]
        open_ids = {r['id'] for r in path}

    def make_url(**overrides):
        u = {'view': view, 'per_page': per_page}
        if cat_id:
            u['cat'] = cat_id
        if q:
            u['q'] = q
        u.update(overrides)
        if u.get('page') == 1:
            u.pop('page', None)
        return url_for('index', **u)

    tile_url = make_url(view='tile', page=page)
    list_url = make_url(view='list', page=page)

    per_page_urls = {opt: make_url(per_page=opt, page=1) for opt in ALLOWED_PER_PAGE}

    page_items = []
    for p_num in _build_page_range(page, total_pages):
        if p_num is None:
            page_items.append({'num': None, 'url': ''})
        else:
            page_items.append({'num': p_num, 'url': make_url(page=p_num)})

    prev_page_url = make_url(page=page - 1) if page > 1 else ''
    next_page_url = make_url(page=page + 1) if page < total_pages else ''

    loaded_end = offset + len(products)
    has_more = loaded_end < total_count
    total_str = '%d %s' % (total_count, plural(total_count, 'товар', 'товара', 'товаров'))
    empty_text = 'Ничего не найдено' if (q or cat_id) else 'Товаров пока нет'

    return render_template('shop/index.html', products=products, q=q, cat_id=cat_id,
                           view=view, tree_nodes=tree_nodes, totals=totals,
                           crumbs=crumbs, open_ids=open_ids,
                           tile_url=tile_url, list_url=list_url,
                           per_page=per_page, allowed_per_page=ALLOWED_PER_PAGE,
                           per_page_urls=per_page_urls,
                           page=page, total_pages=total_pages, page_items=page_items,
                           prev_page_url=prev_page_url, next_page_url=next_page_url,
                           loaded_offset=loaded_end,
                           total_count=total_count, has_more=has_more,
                           total_str=total_str, empty_text=empty_text)

@app.route('/api/products/more')
def products_more():
    q = request.args.get('q', '').strip()
    cat_id = request.args.get('cat', type=int)
    offset = max(0, request.args.get('offset', type=int, default=0))
    limit = max(1, min(48, request.args.get('limit', type=int, default=12)))

    db = get_db()
    cond, params = _build_products_query(db, cat_id, q)
    total_count = db.execute('SELECT COUNT(*) FROM products p%s' % cond, params).fetchone()[0]
    rows = db.execute(
        'SELECT p.*, %s AS img FROM products p%s ORDER BY p.id DESC LIMIT ? OFFSET ?'
        % (main_img_subquery(), cond),
        params + [limit, offset]
    ).fetchall()

    cart = session.get('cart', {})
    is_admin = bool(session.get('admin'))
    is_customer = bool(session.get('customer_name'))

    items = []
    for p in rows:
        pid = p['id']
        items.append({
            'id': pid,
            'name': p['name'],
            'price_str': fmt_price(p['price']),
            'img_url': url_for('uploads', filename=p['img']) if p['img'] else '',
            'product_url': url_for('product', pid=pid),
            'add_url': url_for('cart_add', pid=pid),
            'update_url': url_for('cart_update', pid=pid),
            'cart_url': url_for('cart'),
            'qty': int(cart.get(str(pid), 0)),
        })

    new_loaded = offset + len(items)
    return jsonify({
        'ok': True,
        'items': items,
        'loaded': new_loaded,
        'total': total_count,
        'has_more': new_loaded < total_count,
        'is_admin': is_admin,
        'is_customer': is_customer,
    })

@app.route('/product/<int:pid>')
def product(pid):
    db = get_db()
    p = db.execute(
        'SELECT p.*, c.name AS cat_name FROM products p '
        'LEFT JOIN categories c ON c.id=p.category_id WHERE p.id=?', (pid,)).fetchone()
    if not p:
        abort(404)
    images = db.execute('SELECT * FROM product_images WHERE product_id=? '
                        'ORDER BY is_main DESC, id', (pid,)).fetchall()
    crumbs = [{'id': None, 'name': 'Каталог'}]
    for r in category_path(db, p['category_id']) if p['category_id'] else []:
        crumbs.append({'id': r['id'], 'name': r['name']})
    return render_template('shop/product.html', p=p, images=images, crumbs=crumbs,
                           description=render_description(p['description']))

@app.route('/uploads/<path:filename>')
def uploads(filename):
    return send_from_directory(UPLOAD_DIR, filename)
