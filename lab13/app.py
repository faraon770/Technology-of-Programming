"""ElectroStock: учебный склад электроники, Flask + SQLite."""
import csv
import io
import json
import os
import secrets
import shutil
import sqlite3
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from flask import Flask, abort, flash, redirect, render_template, request, Response, session, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE = Path(__file__).resolve().parent
DB = BASE / 'electrostock.db'
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', MAX_CONTENT_LENGTH=3 * 1024 * 1024)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','staff')), active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS warehouses(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, sku TEXT UNIQUE NOT NULL, name TEXT NOT NULL, category_id INTEGER, supplier_id INTEGER, purchase REAL NOT NULL DEFAULT 0, price REAL NOT NULL DEFAULT 0, min_qty INTEGER DEFAULT 5, description TEXT DEFAULT '', brand TEXT DEFAULT '', model TEXT DEFAULT '', color TEXT DEFAULT '', specs TEXT DEFAULT '', condition TEXT DEFAULT 'Новый', kit TEXT DEFAULT '', warranty_months INTEGER DEFAULT 12, image TEXT DEFAULT '', active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS stocks(product_id INTEGER, warehouse_id INTEGER, qty INTEGER NOT NULL DEFAULT 0 CHECK(qty>=0), PRIMARY KEY(product_id,warehouse_id));
CREATE TABLE IF NOT EXISTS operations(id INTEGER PRIMARY KEY, created TEXT NOT NULL, user_id INTEGER, type TEXT NOT NULL, product_id INTEGER, warehouse_id INTEGER, qty INTEGER DEFAULT 0, amount REAL DEFAULT 0, cost REAL DEFAULT 0, details TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS serials(id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL, serial TEXT UNIQUE NOT NULL, warranty_end TEXT DEFAULT '', status TEXT DEFAULT 'На складе');
CREATE TABLE IF NOT EXISTS reservations(id INTEGER PRIMARY KEY, product_id INTEGER, warehouse_id INTEGER, qty INTEGER, customer TEXT, status TEXT DEFAULT 'active');
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, created TEXT, name TEXT, amount REAL, user_id INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
'''

def conn():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=10000')
    return db

def now(): return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
def money(v): return f'{float(v or 0):,.0f}'.replace(',', ' ') + ' ₸'
app.jinja_env.filters['money'] = money

def init_db():
    with conn() as db:
        db.executescript(SCHEMA)
        if not db.execute('SELECT 1 FROM users').fetchone():
            password = os.environ.get('ADMIN_PASSWORD') or secrets.token_urlsafe(12)
            db.execute('INSERT INTO users(username,password,role) VALUES(?,?,?)', ('admin',generate_password_hash(password),'admin'))
            (BASE / 'FIRST_LOGIN.txt').write_text('Логин: admin\nПароль: '+password+'\nУдалите этот файл после первого входа и смените пароль.\n', encoding='utf-8')
        for category in ['Смартфоны','Ноутбуки','Наушники','Планшеты','Умные часы','Аксессуары','Компьютерная техника','Игровые устройства']:
            db.execute('INSERT OR IGNORE INTO categories(name) VALUES(?)',(category,))
        db.execute('INSERT OR IGNORE INTO warehouses(id,name) VALUES(1,?)',('Главный склад',))
        if not db.execute('SELECT 1 FROM products').fetchone():
            names = [('iPhone 15 128GB','Смартфоны',320000,390000),('Samsung Galaxy S24','Смартфоны',260000,325000),('Xiaomi Redmi Note 13','Смартфоны',75000,105000),('Acer Nitro V 15','Ноутбуки',360000,440000),('ASUS Vivobook 15','Ноутбуки',230000,295000),('Lenovo IdeaPad Slim','Ноутбуки',210000,275000),('Apple AirPods Pro 2','Наушники',85000,120000),('JBL Tune 720BT','Наушники',23000,35000),('Sony WH-1000XM5','Наушники',120000,165000),('iPad 10','Планшеты',165000,210000),('Galaxy Tab S9 FE','Планшеты',150000,205000),('Xiaomi Pad 6','Планшеты',110000,150000),('Apple Watch SE','Умные часы',90000,130000),('Galaxy Watch 6','Умные часы',75000,110000),('Huawei Watch GT4','Умные часы',65000,95000),('USB-C кабель','Аксессуары',1200,3500),('Зарядное устройство 20W','Аксессуары',3500,7500),('Чехол MagSafe','Аксессуары',2500,6500),('Монитор LG 27','Компьютерная техника',65000,95000),('Клавиатура Logitech','Компьютерная техника',18000,27000),('Мышь Razer DeathAdder','Компьютерная техника',14000,23000),('PlayStation 5 Slim','Игровые устройства',230000,290000),('DualSense','Игровые устройства',24000,37000),('Xbox Series S','Игровые устройства',145000,195000),('Nintendo Switch OLED','Игровые устройства',130000,180000),('MacBook Air M2','Ноутбуки',390000,490000),('iPhone 14','Смартфоны',240000,295000),('Samsung Galaxy Buds FE','Наушники',32000,49000),('Power Bank 20000','Аксессуары',8000,15000),('SSD Kingston 1TB','Компьютерная техника',25000,39000)]
            for i,(name,cat,purchase,price) in enumerate(names,1):
                catid=db.execute('SELECT id FROM categories WHERE name=?',(cat,)).fetchone()['id']
                cur=db.execute('INSERT INTO products(sku,name,category_id,purchase,price,brand,model) VALUES(?,?,?,?,?,?,?)',(f'EL-{i:04}',name,catid,purchase,price,name.split()[0],name))
                db.execute('INSERT INTO stocks(product_id,warehouse_id,qty) VALUES(?,?,?)',(cur.lastrowid,1,5+i%13))

def csrf():
    if 'csrf' not in session: session['csrf']=secrets.token_hex(24)
    return session['csrf']
app.jinja_env.globals['csrf_token']=csrf

@app.before_request
def check_csrf():
    if request.method=='POST' and request.form.get('csrf') != csrf(): abort(400,'Неверный CSRF-токен')

def current_user():
    if not session.get('uid'): return None
    with conn() as db: return db.execute('SELECT * FROM users WHERE id=? AND active=1',(session['uid'],)).fetchone()

@app.context_processor
def inject(): return {'me':current_user(), 'today':datetime.now().strftime('%d.%m.%Y')}

def login_required(f):
    @wraps(f)
    def wrapper(*args,**kwargs):
        if not current_user(): return redirect(url_for('login'))
        return f(*args,**kwargs)
    return wrapper

def admin_required(f):
    @wraps(f)
    @login_required
    def wrapper(*args,**kwargs):
        if current_user()['role']!='admin': abort(403)
        return f(*args,**kwargs)
    return wrapper

def log(db,typ,pid=None,wid=None,qty=0,amount=0,cost=0,details=''):
    db.execute('INSERT INTO operations(created,user_id,type,product_id,warehouse_id,qty,amount,cost,details) VALUES(?,?,?,?,?,?,?,?,?)',(now(),session.get('uid'),typ,pid,wid,qty,amount,cost,details))

def num(value,kind=float,minimum=0):
    n=kind(value)
    if n<minimum or n!=n or n==float('inf'): raise ValueError('Число вне допустимого диапазона')
    return n

def form_int(name,minimum=0): return num(request.form.get(name,'0'),int,minimum)
def form_float(name,minimum=0): return num(request.form.get(name,'0'),float,minimum)

def get_stock(db,pid,wid):
    r=db.execute('SELECT qty FROM stocks WHERE product_id=? AND warehouse_id=?',(pid,wid)).fetchone()
    return r['qty'] if r else 0

def change_stock(db,pid,wid,delta):
    current=get_stock(db,pid,wid)
    if current+delta<0: raise ValueError('Недостаточно товара на складе')
    db.execute('INSERT INTO stocks(product_id,warehouse_id,qty) VALUES(?,?,?) ON CONFLICT(product_id,warehouse_id) DO UPDATE SET qty=excluded.qty',(pid,wid,current+delta))

def product(db,pid):
    row=db.execute('SELECT * FROM products WHERE id=? AND active=1',(pid,)).fetchone()
    if not row: raise ValueError('Товар не найден')
    return row

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        with conn() as db: u=db.execute('SELECT * FROM users WHERE username=? AND active=1',(request.form.get('username',''),)).fetchone()
        if u and check_password_hash(u['password'],request.form.get('password','')):
            session.clear(); session['uid']=u['id']; csrf(); return redirect(url_for('dashboard'))
        flash('Неверный логин или пароль','error')
    return render_template('login.html')

@app.post('/logout')
@login_required
def logout(): session.clear(); return redirect(url_for('login'))

@app.route('/')
@login_required
def dashboard():
    with conn() as db:
        totals=db.execute('SELECT COUNT(*) count, COALESCE(SUM(s.qty),0) qty, COALESCE(SUM(s.qty*p.purchase),0) cost, COALESCE(SUM(s.qty*p.price),0) retail FROM products p LEFT JOIN stocks s ON p.id=s.product_id WHERE p.active=1').fetchone()
        sales=db.execute("SELECT COALESCE(SUM(amount),0) revenue, COALESCE(SUM(amount-cost),0) profit FROM operations WHERE type='sale'").fetchone()
        low=db.execute('SELECT p.sku,p.name,p.min_qty,COALESCE(SUM(s.qty),0) qty FROM products p LEFT JOIN stocks s ON p.id=s.product_id WHERE p.active=1 GROUP BY p.id HAVING qty<=p.min_qty ORDER BY qty LIMIT 12').fetchall()
        recent=db.execute('SELECT o.*,p.name product_name,u.username FROM operations o LEFT JOIN products p ON p.id=o.product_id LEFT JOIN users u ON u.id=o.user_id ORDER BY o.id DESC LIMIT 10').fetchall()
        trend=db.execute("SELECT substr(created,1,10) day,ROUND(SUM(amount),2) total FROM operations WHERE type='sale' AND created>=? GROUP BY day ORDER BY day",((datetime.now()-timedelta(days=13)).strftime('%Y-%m-%d'),)).fetchall()
    return render_template('dashboard.html',totals=totals,sales=sales,low=low,recent=recent,trend=trend)

@app.route('/products')
@login_required
def products():
    q=request.args.get('q',''); category=request.args.get('category',''); sort=request.args.get('sort','name')
    sorts={'name':'p.name ASC','price':'p.price DESC','quantity':'qty ASC','sku':'p.sku ASC'}
    with conn() as db:
        rows=db.execute(f'''SELECT p.*,c.name category,COALESCE(SUM(s.qty),0) qty FROM products p LEFT JOIN categories c ON c.id=p.category_id LEFT JOIN stocks s ON s.product_id=p.id WHERE p.active=1 AND (p.name LIKE ? OR p.sku LIKE ? OR p.brand LIKE ?) AND (?='' OR c.name=?) GROUP BY p.id ORDER BY {sorts.get(sort,'p.name ASC')}''',(f'%{q}%',)*3+(category,category)).fetchall()
        cats=db.execute('SELECT * FROM categories ORDER BY name').fetchall()
        suppliers=db.execute('SELECT * FROM suppliers ORDER BY name').fetchall()
    return render_template('products.html',rows=rows,cats=cats,suppliers=suppliers,q=q,category=category,sort=sort)

@app.post('/products/add')
@login_required
def add_product():
    try:
        with conn() as db:
            sku=request.form.get('sku','').strip() or ('EL-'+secrets.token_hex(4).upper())
            name=request.form['name'].strip()
            if not name: raise ValueError('Укажите название')
            cur=db.execute('''INSERT INTO products(sku,name,category_id,supplier_id,purchase,price,min_qty,brand,model,color,specs,condition,kit,warranty_months,description,image) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(sku,name,request.form.get('category_id') or None,request.form.get('supplier_id') or None,form_float('purchase'),form_float('price'),form_int('min_qty'),request.form.get('brand',''),request.form.get('model',''),request.form.get('color',''),request.form.get('specs',''),request.form.get('condition','Новый'),request.form.get('kit',''),form_int('warranty_months'),request.form.get('description',''),request.form.get('image','')))
            log(db,'create',cur.lastrowid,details=sku)
        flash('Товар добавлен','ok')
    except (ValueError,sqlite3.IntegrityError) as e: flash(str(e),'error')
    return redirect(url_for('products'))

@app.post('/products/<int:pid>/edit')
@admin_required
def edit_product(pid):
    try:
        with conn() as db:
            product(db,pid)
            db.execute('UPDATE products SET name=?,price=?,purchase=?,min_qty=?,category_id=?,supplier_id=?,brand=?,model=?,color=?,specs=?,condition=?,kit=?,warranty_months=?,description=?,image=? WHERE id=?',(request.form['name'].strip(),form_float('price'),form_float('purchase'),form_int('min_qty'),request.form.get('category_id') or None,request.form.get('supplier_id') or None,request.form.get('brand',''),request.form.get('model',''),request.form.get('color',''),request.form.get('specs',''),request.form.get('condition','Новый'),request.form.get('kit',''),form_int('warranty_months'),request.form.get('description',''),request.form.get('image',''),pid))
            log(db,'edit',pid)
        flash('Товар обновлён','ok')
    except (ValueError,sqlite3.IntegrityError) as e: flash(str(e),'error')
    return redirect(url_for('products'))

@app.post('/products/<int:pid>/delete')
@admin_required
def delete_product(pid):
    with conn() as db:
        db.execute('UPDATE products SET active=0 WHERE id=?',(pid,)); log(db,'delete',pid)
    flash('Товар архивирован','ok'); return redirect(url_for('products'))

@app.route('/movements',methods=['GET','POST'])
@login_required
def movements():
    if request.method=='POST':
        try:
            typ=request.form['type']; pid=form_int('product_id',1); wid=form_int('warehouse_id',1); qty=form_int('qty',1)
            if typ not in ('receive','sale','return','transfer','reserve','unreserve','adjust'): raise ValueError('Недопустимая операция')
            if typ in ('adjust','transfer') and current_user()['role']!='admin': abort(403)
            with conn() as db:
                p=product(db,pid); db.execute('BEGIN IMMEDIATE')
                amount=cost=0
                if typ in ('receive','return'):
                    change_stock(db,pid,wid,qty)
                    if typ=='return': amount=-qty*p['price']; cost=-qty*p['purchase']
                elif typ=='sale':
                    change_stock(db,pid,wid,-qty)
                    discount=form_float('discount')
                    if discount>100: raise ValueError('Скидка не может превышать 100%')
                    amount=round(qty*p['price']*(1-discount/100),2); cost=qty*p['purchase']
                elif typ=='transfer':
                    dest=form_int('destination_id',1)
                    if dest==wid: raise ValueError('Выберите другой склад')
                    if not db.execute('SELECT 1 FROM warehouses WHERE id=?',(dest,)).fetchone(): raise ValueError('Склад назначения не найден')
                    change_stock(db,pid,wid,-qty); change_stock(db,pid,dest,qty)
                elif typ=='reserve':
                    change_stock(db,pid,wid,-qty)
                    db.execute('INSERT INTO reservations(product_id,warehouse_id,qty,customer) VALUES(?,?,?,?)',(pid,wid,qty,request.form.get('customer','')))
                elif typ=='unreserve':
                    rid=form_int('reservation_id',1)
                    r=db.execute("SELECT * FROM reservations WHERE id=? AND status='active'",(rid,)).fetchone()
                    if not r: raise ValueError('Активная бронь не найдена')
                    change_stock(db,r['product_id'],r['warehouse_id'],r['qty'])
                    db.execute("UPDATE reservations SET status='cancelled' WHERE id=?",(rid,))
                    pid,wid,qty=r['product_id'],r['warehouse_id'],r['qty']
                elif typ=='adjust':
                    actual=form_int('actual'); qty=actual-get_stock(db,pid,wid); change_stock(db,pid,wid,qty)
                log(db,typ,pid,wid,qty,amount,cost,request.form.get('details',''))
            flash('Операция выполнена','ok')
        except (ValueError,sqlite3.IntegrityError,KeyError) as e: flash(str(e),'error')
        return redirect(url_for('movements'))
    with conn() as db:
        items=db.execute('SELECT id,sku,name FROM products WHERE active=1 ORDER BY name').fetchall()
        wh=db.execute('SELECT * FROM warehouses').fetchall()
        reservations=db.execute("SELECT r.*,p.name FROM reservations r JOIN products p ON p.id=r.product_id WHERE r.status='active'").fetchall()
        ops=db.execute('SELECT o.*,p.name,u.username,w.name warehouse FROM operations o LEFT JOIN products p ON p.id=o.product_id LEFT JOIN users u ON u.id=o.user_id LEFT JOIN warehouses w ON w.id=o.warehouse_id ORDER BY o.id DESC LIMIT 100').fetchall()
    return render_template('movements.html',items=items,wh=wh,reservations=reservations,ops=ops)

@app.route('/analytics')
@admin_required
def analytics():
    date_from=request.args.get('from',''); date_to=request.args.get('to','')
    with conn() as db:
        ops=db.execute("SELECT o.*,p.name FROM operations o LEFT JOIN products p ON p.id=o.product_id WHERE o.type IN ('sale','return') AND (?='' OR substr(o.created,1,10)>=?) AND (?='' OR substr(o.created,1,10)<=?) ORDER BY o.id DESC",(date_from,date_from,date_to,date_to)).fetchall()
        expenses=db.execute('SELECT * FROM expenses ORDER BY id DESC').fetchall()
        top=db.execute("SELECT p.name,SUM(CASE WHEN o.type='sale' THEN o.qty ELSE -o.qty END) qty FROM operations o JOIN products p ON p.id=o.product_id WHERE o.type IN ('sale','return') GROUP BY p.id ORDER BY qty DESC LIMIT 10").fetchall()
    revenue=sum(o['amount'] for o in ops); gross=sum(o['amount']-o['cost'] for o in ops); total_expenses=sum(e['amount'] for e in expenses)
    return render_template('analytics.html',ops=ops,expenses=expenses,top=top,revenue=revenue,gross=gross,total_expenses=total_expenses,date_from=date_from,date_to=date_to)

@app.post('/expenses')
@admin_required
def expense():
    try:
        with conn() as db: db.execute('INSERT INTO expenses(created,name,amount,user_id) VALUES(?,?,?,?)',(now(),request.form['name'].strip(),form_float('amount'),session['uid']))
        flash('Расход добавлен','ok')
    except ValueError as e: flash(str(e),'error')
    return redirect(url_for('analytics'))

@app.route('/management')
@admin_required
def management():
    with conn() as db:
        users=db.execute('SELECT id,username,role,active FROM users ORDER BY id').fetchall()
        categories=db.execute('SELECT * FROM categories ORDER BY name').fetchall()
        suppliers=db.execute('SELECT * FROM suppliers ORDER BY name').fetchall()
        wh=db.execute('SELECT * FROM warehouses ORDER BY name').fetchall()
        serials=db.execute('SELECT s.*,p.name FROM serials s JOIN products p ON p.id=s.product_id ORDER BY s.id DESC LIMIT 60').fetchall()
        items=db.execute('SELECT id,name FROM products WHERE active=1 ORDER BY name').fetchall()
    return render_template('management.html',users=users,categories=categories,suppliers=suppliers,wh=wh,serials=serials,items=items)

@app.post('/management/<kind>')
@admin_required
def manage(kind):
    try:
        with conn() as db:
            if kind=='category': db.execute('INSERT INTO categories(name) VALUES(?)',(request.form['name'].strip(),))
            elif kind=='supplier': db.execute('INSERT INTO suppliers(name,phone,notes) VALUES(?,?,?)',(request.form['name'].strip(),request.form.get('phone',''),request.form.get('notes','')))
            elif kind=='warehouse': db.execute('INSERT INTO warehouses(name) VALUES(?)',(request.form['name'].strip(),))
            elif kind=='user':
                password=request.form['password']
                if len(password)<10: raise ValueError('Пароль должен содержать минимум 10 символов')
                role=request.form['role']
                if role not in ('admin','staff'): raise ValueError('Недопустимая роль')
                db.execute('INSERT INTO users(username,password,role) VALUES(?,?,?)',(request.form['username'].strip(),generate_password_hash(password),role))
            elif kind=='user_toggle':
                uid=form_int('id',1)
                if uid==session['uid']: raise ValueError('Нельзя заблокировать себя')
                db.execute('UPDATE users SET active=1-active WHERE id=?',(uid,))
            elif kind=='user_password':
                uid=form_int('id',1); password=request.form['password']
                if len(password)<10: raise ValueError('Пароль должен содержать минимум 10 символов')
                db.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(password),uid))
            elif kind=='serial':
                product(db,form_int('product_id',1))
                db.execute('INSERT INTO serials(product_id,serial,warranty_end) VALUES(?,?,?)',(form_int('product_id',1),request.form['serial'].strip(),request.form.get('warranty_end','')))
            else: abort(404)
        flash('Изменения сохранены','ok')
    except (ValueError,sqlite3.IntegrityError) as e: flash(str(e),'error')
    return redirect(url_for('management'))

@app.post('/password')
@login_required
def change_password():
    password=request.form.get('password','')
    if len(password)<10: flash('Минимум 10 символов','error')
    else:
        with conn() as db: db.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(password),session['uid']))
        flash('Пароль изменён','ok')
    return redirect(request.referrer or url_for('dashboard'))

@app.route('/export/<kind>')
@admin_required
def export(kind):
    with conn() as db:
        if kind=='products': rows=db.execute('SELECT p.sku,p.name,p.purchase,p.price,COALESCE(SUM(s.qty),0) quantity FROM products p LEFT JOIN stocks s ON s.product_id=p.id WHERE p.active=1 GROUP BY p.id').fetchall()
        elif kind=='operations': rows=db.execute('SELECT created,type,product_id,warehouse_id,qty,amount,cost,details FROM operations ORDER BY id').fetchall()
        else: abort(404)
    out=io.StringIO(); writer=csv.writer(out,delimiter=';')
    if rows:
        writer.writerow(rows[0].keys()); writer.writerows([tuple(r) for r in rows])
    return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename={kind}.csv'})

@app.post('/import')
@admin_required
def import_products():
    file=request.files.get('file')
    if not file: flash('Выберите CSV','error'); return redirect(url_for('products'))
    try:
        content=file.read().decode('utf-8-sig'); reader=csv.DictReader(io.StringIO(content),delimiter=';')
        if not {'sku','name','purchase','price'}.issubset(reader.fieldnames or []): raise ValueError('Нужны колонки sku;name;purchase;price')
        with conn() as db:
            for r in reader:
                db.execute('INSERT INTO products(sku,name,purchase,price) VALUES(?,?,?,?) ON CONFLICT(sku) DO UPDATE SET name=excluded.name,purchase=excluded.purchase,price=excluded.price',(r['sku'],r['name'],num(r['purchase']),num(r['price'])))
        flash('Импорт завершён','ok')
    except (ValueError,UnicodeError,sqlite3.IntegrityError) as e: flash(str(e),'error')
    return redirect(url_for('products'))

@app.post('/backup')
@admin_required
def backup():
    name='backup-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.db'
    dest=BASE/name
    with conn() as source, sqlite3.connect(dest) as target: source.backup(target)
    flash('Резервная копия создана: '+name,'ok')
    return redirect(url_for('management'))

@app.post('/undo')
@admin_required
def undo():
    with conn() as db:
        db.execute('BEGIN IMMEDIATE')
        o=db.execute("SELECT * FROM operations WHERE type IN ('receive','sale','return','adjust') AND details NOT LIKE '%[отменено]%' ORDER BY id DESC LIMIT 1").fetchone()
        if not o: flash('Нет операций для отмены','error'); return redirect(url_for('movements'))
        try:
            change_stock(db,o['product_id'],o['warehouse_id'], -o['qty'] if o['type'] in ('receive','return','adjust') else o['qty'])
            db.execute("UPDATE operations SET details=details||' [отменено]' WHERE id=?",(o['id'],))
            log(db,'undo',o['product_id'],o['warehouse_id'],details=f"Отмена #{o['id']}")
            flash('Операция отменена','ok')
        except ValueError as e: flash(str(e),'error')
    return redirect(url_for('movements'))

if __name__=='__main__':
    init_db()
    app.run(host='127.0.0.1',port=5000,debug=False)
