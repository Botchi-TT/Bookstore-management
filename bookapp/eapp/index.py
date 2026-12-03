import math
from flask import render_template, request, redirect, session, abort

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eapp import app, login, dao, utils
from flask_login import login_user, logout_user, login_required, current_user
from eapp.models import UserRoleEnum
from flask import abort
from eapp.models import UserRoleEnum
from datetime import datetime
from flask import flash, redirect, url_for, session, abort, request
from secrets import token_hex, compare_digest

@app.route("/")
def index():
    kw = request.args.get('kw')
    cate_id = request.args.get('category_id')
    page = int(request.args.get('page', 1))

    count = dao.count_books(kw=kw, cate_id=cate_id)
    page_size = app.config['PAGE_SIZE']
    books = dao.load_books(kw=kw, cate_id=cate_id, page=page)

    return render_template(
        'index.html',
        books=books,
        pages=math.ceil(count / page_size),
        current_page=page
    )


@app.context_processor
def common_responses():
    return {
        'categories': dao.load_categories()
    }


@login.user_loader
def load_user(user_id):
    return dao.get_user_by_id(user_id)

@app.route('/login', methods=['GET', 'POST'])
def login_view():
    err_msg = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        u = dao.authorize(username=username, password=password)
        if u:
            login_user(user=u)
            next_url = request.args.get('next')
            if next_url:
                return redirect(next_url)
            if u.user_role == UserRoleEnum.KHACH_HANG:
                return redirect('/')
            return redirect('/admin')
        err_msg = "Sai tên đăng nhập hoặc mật khẩu!"

    return render_template('login.html', err_msg=err_msg)


@app.route('/register', methods=['GET', 'POST'])
def register_view():
    msg = None
    if request.method == 'POST':
        password = request.form.get('password')
        confirm = request.form.get('confirm')
        if not password or password != confirm:
            msg = "Mật khẩu xác nhận KHÔNG khớp!"
        else:
            ok, err = dao.add_customer(
                name=request.form.get('name'),
                user_name=request.form.get('user_name'),
                email=request.form.get('email'),
                phone=request.form.get('phone'),
                password=password
            )
            if ok:
                return redirect('/login')
            msg = err

    return render_template('register.html', msg=msg)

@app.route('/books/<int:book_id>')
def book_detail(book_id):
    book = dao.get_book_by_id(book_id)
    if not book:
        abort(404)
    return render_template('book_detail.html', book=book)

@app.route('/cart')
def cart_view():
    return render_template('cart.html')

@app.route('/api/cart', methods=['POST'])
def add_to_cart():
    cart = session.get('cart') or {}
    data = request.json or {}
    book_id = str(request.json.get('id'))
    qty = max(1, int(data.get('quantity', 1)))

    book = dao.get_book_by_id(int(book_id))
    if not book:
        return {'err_msg': 'Không tìm thấy sách!'}, 404

    current_in_cart = cart[book_id]['quantity'] if book_id in cart else 0
    if current_in_cart + qty > book.quantity:
        return {
            'err_msg': f'Kho chỉ còn {book.quantity} cuốn (trong giỏ đã có {current_in_cart} cuốn)!'
        }, 400

    if book_id in cart:
        cart[book_id]['quantity'] += qty
    else:
        cart[book_id] = {
            'id': book_id,
            'name': data.get('name'),
            'price': float(data.get('price')),
            'quantity': qty
        }

    session['cart'] = cart
    return utils.count_cart(cart)


@app.route('/api/cart/<book_id>', methods=['PATCH'])
def update_cart(book_id):
    cart = session.get('cart')
    if cart and book_id in cart:
        qty = int(request.json.get('quantity', 1))
        cart[book_id]['quantity'] = max(1, qty)
        book = dao.get_book_by_id(int(book_id))
        if book and qty > book.quantity:
            return {
                'err_msg': f'Kho chỉ còn {book.quantity} cuốn!',
                'max_quantity': book.quantity
            }, 400
        cart[book_id]['quantity'] = qty

    session['cart'] = cart
    return utils.count_cart(cart)


@app.route('/api/cart/<book_id>', methods=['DELETE'])
def delete_cart(book_id):
    cart = session.get('cart')
    if cart and book_id in cart:
        del cart[book_id]

    session['cart'] = cart
    return utils.count_cart(cart)


@app.route('/api/pay', methods=['POST'])
@login_required
def pay():
    cart = session.get('cart')
    data = request.json or {}
    address = (data.get('address') or '').strip()
    pay_method = data.get('pay_method', 'Thanh toán khi nhận hàng')

    if pay_method not in (
        "Thanh toán khi nhận hàng",
        "Chuyển khoản ngân hàng",
        "Nhận sách và thanh toán tại quầy"
    ):
        return {'status': 400, 'err_msg': 'Phương thức thanh toán không hợp lệ!'}

    if pay_method != "Nhận sách và thanh toán tại quầy" and not address:
        return {'status': 400, 'err_msg': 'Vui lòng nhập địa chỉ giao hàng!'}

    if pay_method == "Nhận sách và thanh toán tại quầy":
        address = None

    try:
        order_id, total_amount = dao.add_order(cart=cart, address=address, pay_method=pay_method)
    except Exception as ex:
        import traceback
        traceback.print_exc()
        dao.db.session.rollback()
        return {'status': 500, 'err_msg': str(ex)}
    else:
        session.pop('cart', None)
        return {
                'status': 200,
                'order_id': order_id,
                'order_code': f"NSBST{order_id:06d}",
                'total_amount': float(total_amount),
                'pay_method': pay_method
        }

@app.context_processor
def common_responses():
    return {
        'categories': dao.load_categories(),
        'carts': utils.count_cart(session.get('cart'))
    }

@app.route('/staff/ban-hang')
@utils.role_required(UserRoleEnum.NHAN_VIEN)
def staff_sell_view():
    ...

@app.route('/manager/nhap-sach')
@utils.role_required(UserRoleEnum.QUAN_LY)
def manager_import_view():
    ...


@app.route('/logout')
def logout_view():
    logout_user()
    return redirect('/')

@app.before_request
def check_expired_orders():
    if request.endpoint == 'static':
        return

    dao.expire_pickup_orders()

@app.cli.command("expire-orders")
def expire_orders_command():
    count = dao.expire_pickup_orders()
    print(f"Đã hủy {count} đơn hàng quá hạn.")

@app.route('/my-orders')
@login_required
def my_orders():
    if current_user.user_role != UserRoleEnum.KHACH_HANG:
        abort(403)

    orders = dao.get_customer_orders(current_user.id)

    return render_template(
        'my_orders.html',
        orders=orders,
        now=datetime.now()
    )


@app.route('/my-orders/<int:order_id>')
@login_required
def order_detail(order_id):
    if current_user.user_role != UserRoleEnum.KHACH_HANG:
        abort(403)

    order, details = dao.get_customer_order_detail(
        order_id=order_id,
        customer_id=current_user.id
    )

    if not order:
        abort(404)

    return render_template(
        'order_detail.html',
        order=order,
        details=details,
        can_cancel=dao.can_customer_cancel(order),
        cancel_token=session.setdefault(
            f"cancel_csrf_{current_user.id}",
            token_hex(32)
        )
    )

@app.route('/my-orders/<int:order_id>/cancel', methods=['POST'])
@login_required
def cancel_order(order_id):

    if current_user.user_role != UserRoleEnum.KHACH_HANG:
        abort(403)

    expected_token = session.get(
        f"cancel_csrf_{current_user.id}"
    )

    submitted_token = request.form.get("csrf_token", "")

    if not expected_token or not compare_digest(
        expected_token.encode(),
        submitted_token.encode()
    ):
        abort(403)

    try:
        dao.cancel_customer_order(
            order_id=order_id,
            customer_id=current_user.id
        )

        flash("Hủy đơn hàng thành công!", "success")

    except ValueError as ex:
        flash(str(ex), "danger")

    return redirect(
        url_for('order_detail', order_id=order_id)
    )

if __name__ == '__main__':
    with app.app_context():
        from eapp import admin
        app.run(debug=True)