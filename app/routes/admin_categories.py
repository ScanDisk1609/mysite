# -*- coding: utf-8 -*-
from ..core import *  # noqa: F401,F403

# ───────────────────── админка: каталоги ──────────────────────────
@app.route('/admin/categories', methods=['GET', 'POST'])
def admin_categories():
    db = get_db()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        parent_raw = request.form.get('parent_id')
        parent = int(parent_raw) if parent_raw else None
        if not name:
            flash('Введите название каталога.', 'err')
        else:
            low = lower_ru(name)
            if parent is None:
                dup = db.execute('SELECT 1 FROM categories WHERE LOWER_RU(name)=? '
                                 'AND parent_id IS NULL', (low,)).fetchone()
            else:
                dup = db.execute('SELECT 1 FROM categories WHERE LOWER_RU(name)=? '
                                 'AND parent_id=?', (low, parent)).fetchone()
            if dup:
                flash('Такой каталог уже есть на этом уровне.', 'err')
            else:
                db.execute('INSERT INTO categories(name, parent_id) VALUES(?,?)',
                           (name, parent))
                db.commit()
                flash('Каталог создан.', 'ok')
        return redirect(url_for('admin_categories'))
    tree_nodes, _ = category_tree(db)
    return render_template('admin/categories.html', tab='categories',
                           tree_nodes=tree_nodes, cats=flat_categories(db))

@app.route('/admin/category/<int:cid>/delete', methods=['POST'])
def admin_category_delete(cid):
    db = get_db()
    if db.execute('SELECT 1 FROM categories WHERE parent_id=?', (cid,)).fetchone():
        flash('У каталога есть вложенные подкаталоги — сначала удалите их (снизу вверх).', 'err')
    else:
        db.execute('UPDATE products SET category_id=NULL WHERE category_id=?', (cid,))
        db.execute('DELETE FROM categories WHERE id=?', (cid,))
        db.commit()
        flash('Каталог удалён. Его товары остались без каталога.', 'ok')
    return redirect(url_for('admin_categories'))


@app.route('/admin/category/<int:cid>/rename', methods=['POST'])
def admin_category_rename(cid):
    """Переименование каталога. Товары связаны по id, поэтому в товарах название меняется само."""
    db = get_db()
    name = request.form.get('name', '').strip()
    cat = db.execute('SELECT * FROM categories WHERE id=?', (cid,)).fetchone()
    if not cat:
        flash('Каталог не найден.', 'err')
    elif not name:
        flash('Введите название каталога.', 'err')
    else:
        if cat['parent_id'] is None:
            dup = db.execute('SELECT 1 FROM categories WHERE LOWER_RU(name)=? AND parent_id IS NULL AND id<>?',
                             (lower_ru(name), cid)).fetchone()
        else:
            dup = db.execute('SELECT 1 FROM categories WHERE LOWER_RU(name)=? AND parent_id=? AND id<>?',
                             (lower_ru(name), cat['parent_id'], cid)).fetchone()
        if dup:
            flash('Такой каталог уже есть на этом уровне.', 'err')
        else:
            db.execute('UPDATE categories SET name=? WHERE id=?', (name, cid))
            db.commit()
            flash('Каталог переименован.', 'ok')
    return redirect(url_for('admin_categories'))
