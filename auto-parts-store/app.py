import os
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, Category, Product, User

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'images')
DB_PATH = os.path.join(BASE_DIR, 'database.db')

def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'change-me-in-production'
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + DB_PATH
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

    db.init_app(app)

    with app.app_context():
        if not os.path.exists(UPLOAD_FOLDER):
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)
        if not os.path.exists(DB_PATH):
            db.create_all()
            seed_sample_data()

    # ---------- Public Routes ----------
    @app.route('/')
    def index():
        categories = Category.query.all()
        featured = Product.query.limit(6).all()
        return render_template('index.html', categories=categories, featured=featured)

    @app.route('/products')
    def products():
        q = request.args.get('q', '').strip()
        cat = request.args.get('category')
        sort = request.args.get('sort')

        query = Product.query
        if q:
            query = query.filter(Product.name.ilike(f'%{q}%'))
        if cat:
            query = query.filter_by(category_id=cat)
        if sort == 'price_asc':
            query = query.order_by(Product.price.asc())
        elif sort == 'price_desc':
            query = query.order_by(Product.price.desc())
        elif sort == 'name_asc':
            query = query.order_by(Product.name.asc())
        elif sort == 'name_desc':
            query = query.order_by(Product.name.desc())

        categories = Category.query.all()
        items = query.all()
        return render_template('products.html', products=items, categories=categories, q=q, selected_cat=cat, sort=sort)

    @app.route('/product/<int:product_id>')
    def product_detail(product_id):
        product = Product.query.get_or_404(product_id)
        return render_template('product_detail.html', product=product)

    # ---------- Cart (session) ----------
    def get_cart():
        return session.setdefault('cart', {})

    @app.route('/cart')
    def cart():
        cart = get_cart()
        items = []
        total = 0
        for pid, qty in cart.items():
            p = Product.query.get(int(pid))
            if p:
                subtotal = p.price * qty
                items.append({'product': p, 'qty': qty, 'subtotal': subtotal})
                total += subtotal
        return render_template('cart.html', items=items, total=total)

    @app.route('/cart/add/<int:product_id>', methods=['POST'])
    def cart_add(product_id):
        qty = int(request.form.get('quantity', 1))
        cart = get_cart()
        cart[str(product_id)] = cart.get(str(product_id), 0) + qty
        session['cart'] = cart
        flash('Added to cart', 'success')
        return redirect(request.referrer or url_for('products'))

    @app.route('/cart/remove/<int:product_id>')
    def cart_remove(product_id):
        cart = get_cart()
        cart.pop(str(product_id), None)
        session['cart'] = cart
        return redirect(url_for('cart'))

    # ---------- Contact & About ----------
    @app.route('/contact', methods=['GET', 'POST'])
    def contact():
        if request.method == 'POST':
            name = request.form.get('name')
            email = request.form.get('email')
            message = request.form.get('message')
            if not name or not email or not message:
                flash('Please fill all fields', 'danger')
            else:
                flash('Message received — we will contact you shortly', 'success')
                return redirect(url_for('contact'))
        return render_template('contact.html')

    @app.route('/about')
    def about():
        return render_template('about.html')

    # ---------- Admin ----------
    def admin_required(f):
        from functools import wraps
        @wraps(f)
        def decorated(*args, **kwargs):
            if not session.get('admin_logged_in'):
                return redirect(url_for('admin_login'))
            return f(*args, **kwargs)
        return decorated

    @app.route('/admin/login', methods=['GET', 'POST'])
    def admin_login():
        if request.method == 'POST':
            username = request.form.get('username')
            password = request.form.get('password')
            user = User.query.filter_by(username=username).first()
            if user and check_password_hash(user.password_hash, password):
                session['admin_logged_in'] = True
                session['admin_username'] = user.username
                return redirect(url_for('admin_dashboard'))
            flash('Invalid credentials', 'danger')
        return render_template('admin/login.html')

    @app.route('/admin/logout')
    def admin_logout():
        session.pop('admin_logged_in', None)
        session.pop('admin_username', None)
        return redirect(url_for('admin_login'))

    @app.route('/admin')
    @admin_required
    def admin_dashboard():
        cat_count = Category.query.count()
        prod_count = Product.query.count()
        return render_template('admin/dashboard.html', cat_count=cat_count, prod_count=prod_count)

    # Categories CRUD
    @app.route('/admin/categories')
    @admin_required
    def admin_categories():
        categories = Category.query.all()
        return render_template('admin/categories.html', categories=categories)

    @app.route('/admin/categories/add', methods=['POST'])
    @admin_required
    def admin_category_add():
        name = request.form.get('name')
        if not name:
            flash('Name required', 'danger')
        else:
            c = Category(name=name)
            db.session.add(c)
            db.session.commit()
            flash('Category added', 'success')
        return redirect(url_for('admin_categories'))

    @app.route('/admin/categories/delete/<int:cat_id>')
    @admin_required
    def admin_category_delete(cat_id):
        c = Category.query.get_or_404(cat_id)
        db.session.delete(c)
        db.session.commit()
        flash('Category deleted', 'success')
        return redirect(url_for('admin_categories'))

    # Products CRUD
    @app.route('/admin/products')
    @admin_required
    def admin_products():
        products = Product.query.all()
        categories = Category.query.all()
        return render_template('admin/products.html', products=products, categories=categories)

    @app.route('/admin/products/add', methods=['GET', 'POST'])
    @admin_required
    def admin_product_add():
        categories = Category.query.all()
        if request.method == 'POST':
            name = request.form.get('name')
            category_id = request.form.get('category')
            price = float(request.form.get('price') or 0)
            description = request.form.get('description')
            stock = int(request.form.get('stock') or 0)
            sku = request.form.get('sku')
            image = request.files.get('image')
            filename = None
            if image and image.filename:
                filename = secure_filename(image.filename)
                image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            p = Product(name=name, category_id=category_id, price=price, description=description, image_filename=filename, stock=stock, sku=sku)
            db.session.add(p)
            db.session.commit()
            flash('Product added', 'success')
            return redirect(url_for('admin_products'))
        return render_template('admin/product_form.html', categories=categories)

    @app.route('/admin/products/edit/<int:product_id>', methods=['GET', 'POST'])
    @admin_required
    def admin_product_edit(product_id):
        p = Product.query.get_or_404(product_id)
        categories = Category.query.all()
        if request.method == 'POST':
            p.name = request.form.get('name')
            p.category_id = request.form.get('category')
            p.price = float(request.form.get('price') or 0)
            p.description = request.form.get('description')
            p.stock = int(request.form.get('stock') or 0)
            p.sku = request.form.get('sku')
            image = request.files.get('image')
            if image and image.filename:
                filename = secure_filename(image.filename)
                image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                p.image_filename = filename
            db.session.commit()
            flash('Product updated', 'success')
            return redirect(url_for('admin_products'))
        return render_template('admin/product_form.html', product=p, categories=categories)

    @app.route('/admin/products/delete/<int:product_id>')
    @admin_required
    def admin_product_delete(product_id):
        p = Product.query.get_or_404(product_id)
        db.session.delete(p)
        db.session.commit()
        flash('Product deleted', 'success')
        return redirect(url_for('admin_products'))

    return app


def seed_sample_data():
    # Create a default admin user
    admin = User(username='admin', password_hash=generate_password_hash('admin123'))
    db.session.add(admin)

    # Sample categories
    tires = Category(name='Tires')
    brakes = Category(name='Brakes')
    engine = Category(name='Engine')
    db.session.add_all([tires, brakes, engine])
    db.session.commit()

    # Sample products
    p1 = Product(name='All-Season Tire A1', category_id=tires.id, price=129.99, description='Durable all-season tire', image_filename=None, stock=50, sku='TIRE-A1')
    p2 = Product(name='Brake Pad Premium', category_id=brakes.id, price=59.99, description='High performance brake pads', image_filename=None, stock=100, sku='BRAKE-P1')
    p3 = Product(name='Spark Plug X200', category_id=engine.id, price=9.99, description='Reliable spark plug for many vehicles', image_filename=None, stock=200, sku='SPARK-X200')
    db.session.add_all([p1, p2, p3])
    db.session.commit()


if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
