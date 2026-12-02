import hashlib
from flask_login import current_user
from eapp.models import TheLoai, Sach, NguoiDung, UserRoleEnum, KhachHang, DonDatHang, ChiTietDonHang, ThanhToan, KhachHang
from eapp import app, db


def load_categories():
    return TheLoai.query.order_by(TheLoai.id).all()


def load_books(kw=None, cate_id=None, page=1):
    query = Sach.query

    if kw:
        query = query.filter(Sach.book_name.contains(kw))

    if cate_id:
        # Sach và TheLoai là quan hệ nhiều-nhiều nên dùng .any()
        query = query.filter(Sach.the_loais.any(TheLoai.id == int(cate_id)))

    page_size = app.config['PAGE_SIZE']
    start = (page - 1) * page_size
    return query.slice(start, start + page_size).all()


def count_books(kw=None, cate_id=None):
    query = Sach.query
    if kw:
        query = query.filter(Sach.book_name.contains(kw))

    if cate_id:
        query = query.filter(Sach.the_loais.any(TheLoai.id == int(cate_id)))

    return query.count()



def get_user_by_id(user_id):
    return NguoiDung.query.get(user_id)

def authorize(username, password):
    password = hashlib.md5(password.strip().encode('utf-8')).hexdigest()
    return NguoiDung.query.filter(
        NguoiDung.user_name == username.strip(),
        NguoiDung.password == password
    ).first()


def add_customer(name, user_name, email, phone, password, address=None):
    if NguoiDung.query.filter(NguoiDung.user_name == user_name.strip()).first():
        return False, "Tên đăng nhập đã tồn tại!"

    

    hashed_pw = hashlib.md5(password.strip().encode('utf-8')).hexdigest()
    kh = KhachHang(
        name=name.strip(),
        user_name=user_name.strip(),
        email=email.strip(),
        phone=phone.strip(),
        address=address.strip() if address else None,
        password=hashed_pw,
        user_role=UserRoleEnum.KHACH_HANG
    )

    if user_name.strip().lower() == name.strip().lower():
        return False, "Tên đăng nhập không được trùng với họ và tên!"

    db.session.add(kh)
    db.session.commit()
    return True, None

def add_order(cart, address, pay_method="Thanh toán khi nhận hàng"):
    if not cart:
        return

    kh = KhachHang.query.get(current_user.id)
    if not kh:
        raise ValueError("Chỉ tài khoản Khách hàng mới có thể đặt đơn hàng!")

    if address and address.strip():
        kh.address = address.strip()

    total_amount = sum(c['quantity'] * c['price'] for c in cart.values())
    order = DonDatHang(khach_hang_id=kh.id, total_amount=total_amount, shipping_address=address.strip())
    db.session.add(order)

    for c in cart.values():
        detail = ChiTietDonHang(
            quantity=c['quantity'],
            unit_price=c['price'],
            total_money=c['quantity'] * c['price'],
            sach_id=int(c['id']),
            don_dat_hang=order
        )
        db.session.add(detail)

    payment = ThanhToan(
        pay_method=pay_method,
        total_amount=total_amount,
        status="Chờ xác nhận",
        don_dat_hang=order
    )
    db.session.add(payment)
    db.session.commit()