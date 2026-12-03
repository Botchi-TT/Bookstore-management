import hashlib
from datetime import date, datetime, timedelta
from flask_login import current_user
from sqlalchemy import extract, func
from eapp.models import (
    TheLoai, TacGia, Sach, NguoiDung, UserRoleEnum,
    KhachHang, QuanLy, DonDatHang, ChiTietDonHang, ThanhToan,
    HoaDon, ChiTietHoaDon, PhieuNhapSach, ChiTietPhieuNhapSach, QuyDinh
)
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

def get_book_by_id(book_id):
    return Sach.query.get(book_id)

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
        raise ValueError("Giỏ hàng đang trống!")
    kh = KhachHang.query.get(current_user.id)
    if not kh:
        raise ValueError("Chỉ tài khoản Khách hàng mới có thể đặt đơn hàng!")
    if address and address.strip():
        kh.address = address.strip()
    is_pickup = pay_method == "Nhận sách và thanh toán tại quầy"

    now = datetime.now()
    expires_at = None

    if is_pickup:
        rule = get_latest_rule()
        expires_at = now + timedelta(hours=rule.cancel_time)
    total_amount = 0
    items = []
    quantities = {}
    # Kiểm tra số lượng khách đặt
    for c in cart.values():
        book_id = int(c['id'])
        quantity = int(c['quantity'])
        if quantity <= 0:
            raise ValueError("Số lượng sách không hợp lệ!")
        quantities[book_id] = quantities.get(book_id, 0) + quantity
    # Kiểm tra tồn kho và lấy giá từ MySQL
    for book_id, quantity in sorted(quantities.items()):
        sach = Sach.query.filter_by(id=book_id).with_for_update().first()

        if not sach:
            raise ValueError("Không tìm thấy sách!")

        if quantity > sach.quantity:
            raise ValueError(
                f"Sách {sach.book_name} chỉ còn {sach.quantity} cuốn!"
            )

        total_amount += quantity * sach.price
        items.append((sach, quantity))

    order = DonDatHang(
        khach_hang_id=kh.id,
        create_date=now,
        total_amount=total_amount,
        shipping_address=address.strip() if address else None,
        status="Chờ xác nhận",
        expires_at=expires_at,
        stock_reserved=is_pickup
    )
    db.session.add(order)
    for sach, quantity in items:
        detail = ChiTietDonHang(
            quantity=quantity,
            unit_price=sach.price,
            total_money=quantity * sach.price,
            sach_id=sach.id,
            don_dat_hang=order
        )
        db.session.add(detail)
        # Giữ sách đối với đơn nhận tại quầy
        if is_pickup:
            sach.quantity -= quantity

    payment = ThanhToan(
        pay_method=pay_method,
        total_amount=total_amount,
        status="Chờ thanh toán",
        don_dat_hang=order
    )

    db.session.add(payment)
    db.session.commit()

    return order.id, order.total_amount

def validate_report_criteria(month_str, year_str, category_id_str):
    """Kiểm tra tiêu chí báo cáo: bắt buộc chọn tháng và không vượt quá hiện tại."""
    if not month_str:
        return None, None, None, "Vui lòng chọn tháng cần xem báo cáo!"

    try:
        month = int(month_str)
        year = int(year_str)
        category_id = int(category_id_str) if category_id_str else None
    except ValueError:
        return None, None, None, "Tiêu chí báo cáo không hợp lệ!"

    today = date.today()
    if (year, month) > (today.year, today.month):
        return None, None, None, "Thời gian báo cáo không được lớn hơn tháng hiện tại!"

    return year, month, category_id, None


def _query_sales_by_source(
    year, month, category_id, doc_model, detail_model, detail_fk_col, price_col, extra_filters=None
):
    """Hàm dùng chung để truy vấn doanh thu và số lượng bán theo từng nguồn (Hóa đơn hoặc Đơn đặt hàng)."""
    filters = [
        extract("year", doc_model.create_date) == year,
        extract("month", doc_model.create_date) == month,
    ]
    if extra_filters:
        filters.extend(extra_filters)
    if category_id is not None:
        # Lọc các sách thuộc loại đã chọn qua quan hệ nhiều-nhiều
        filters.append(Sach.the_loais.any(TheLoai.id == category_id))

    # Truy vấn thống kê gom nhóm theo từng đầu sách
    rows = (
        db.session.query(
            Sach.id.label("book_id"),
            Sach.book_name.label("book_name"),
            func.sum(detail_model.quantity).label("total_quantity"),
            func.sum(detail_model.quantity * price_col).label("total_revenue"),
            func.count(func.distinct(doc_model.id)).label("doc_count"),
        )
        .join(detail_model, detail_model.sach_id == Sach.id)
        .join(doc_model, doc_model.id == detail_fk_col)
        .filter(*filters)
        .group_by(Sach.id, Sach.book_name)
        .all()
    )

    # Đếm tổng số chứng từ (hóa đơn/đơn hàng) duy nhất thỏa điều kiện để không đếm trùng khi 1 đơn có nhiều sách
    distinct_doc_count = (
        db.session.query(func.count(func.distinct(doc_model.id)))
        .join(detail_model, detail_fk_col == doc_model.id)
        .join(Sach, Sach.id == detail_model.sach_id)
        .filter(*filters)
        .scalar()
    )

    return rows, int(distinct_doc_count or 0)


def get_revenue_stats(year, month, category_id=None):
    """Tổng hợp thống kê từ cả Hóa đơn (HoaDon) và Đơn đặt hàng chưa xuất hóa đơn (DonDatHang)."""
    # Nguồn 1: Các hóa đơn bán trực tiếp hoặc đã xuất hóa đơn
    invoice_rows, invoice_doc_count = _query_sales_by_source(
        year=year,
        month=month,
        category_id=category_id,
        doc_model=HoaDon,
        detail_model=ChiTietHoaDon,
        detail_fk_col=ChiTietHoaDon.hoa_don_id,
        price_col=ChiTietHoaDon.selling_price,
    )

    # Nguồn 2: Các đơn đặt hàng online chưa gắn với Hóa đơn nào (tránh đếm trùng dữ liệu)
    order_rows, order_doc_count = _query_sales_by_source(
        year=year,
        month=month,
        category_id=category_id,
        doc_model=DonDatHang,
        detail_model=ChiTietDonHang,
        detail_fk_col=ChiTietDonHang.dot_dat_hang_id,
        price_col=ChiTietDonHang.unit_price,
        extra_filters=[~DonDatHang.hoa_don.has()],
    )

    # Gộp số liệu từ cả 2 nguồn theo từng đầu sách (book_id)
    merged_by_book = {}
    for row in invoice_rows + order_rows:
        entry = merged_by_book.setdefault(
            row.book_id,
            {
                "book_id": row.book_id,
                "book_name": row.book_name,
                "total_quantity": 0,
                "total_revenue": 0.0,
                "invoice_count": 0,
            },
        )
        entry["total_quantity"] += int(row.total_quantity or 0)
        entry["total_revenue"] += float(row.total_revenue or 0)
        entry["invoice_count"] += int(row.doc_count or 0)

    # Sắp xếp danh sách giảm dần theo doanh thu
    stats_items = sorted(
        merged_by_book.values(),
        key=lambda item: item["total_revenue"],
        reverse=True,
    )

    # Tính các chỉ số tổng quan cho toàn bộ kỳ báo cáo
    grand_total_revenue = sum(item["total_revenue"] for item in stats_items)
    grand_total_quantity = sum(item["total_quantity"] for item in stats_items)
    total_invoices = invoice_doc_count + order_doc_count

    # Tính tỷ lệ % đóng góp doanh thu của từng sách
    for item in stats_items:
        item["revenue_percent"] = (
            round((item["total_revenue"] / grand_total_revenue) * 100, 2)
            if grand_total_revenue > 0
            else 0
        )

    return {
        "items": stats_items,
        "grand_total_revenue": grand_total_revenue,
        "grand_total_quantity": grand_total_quantity,
        "total_invoices": total_invoices,
    }


def load_authors():
    return TacGia.query.order_by(TacGia.id).all()


def load_all_books():
    return Sach.query.order_by(Sach.book_name).all()


def get_latest_rule():
    rule = QuyDinh.query.order_by(QuyDinh.id.desc()).first()
    if rule:
        return rule
    # Giá trị mặc định nếu bảng quy_dinh chưa có dữ liệu
    return QuyDinh(quantity_entry_min=150, inventory_quantity_min=300, cancel_time=48)


def _get_or_create_categories(raw_names):
    result = []
    for name in [n.strip() for n in (raw_names or '').split(',') if n.strip()]:
        tl = TheLoai.query.filter(
            db.func.lower(TheLoai.category_name) == name.lower()
        ).first()
        if not tl:
            tl = TheLoai(category_name=name)
            db.session.add(tl)
            db.session.flush()
        if tl not in result:
            result.append(tl)
    return result


def _get_or_create_authors(raw_names):
    result = []
    for name in [n.strip() for n in (raw_names or '').split(',') if n.strip()]:
        tg = TacGia.query.filter(
            db.func.lower(TacGia.author_name) == name.lower()
        ).first()
        if not tg:
            tg = TacGia(author_name=name)
            db.session.add(tg)
            db.session.flush()
        if tg not in result:
            result.append(tg)
    return result


def create_import_receipt(quan_ly_id, items):
    """
    items: list[dict] gồm book_id, book_name, categories, authors,
           price_entry, selling_price, quantity, image
    """
    ql = QuanLy.query.get(quan_ly_id)
    if not ql:
        raise ValueError("Chỉ tài khoản Quản lý hợp lệ mới được lập phiếu nhập sách!")

    if not items:
        raise ValueError("Vui lòng thêm ít nhất 1 đầu sách vào phiếu nhập!")

    rule = get_latest_rule()
    qty_min = rule.quantity_entry_min
    inv_min = rule.inventory_quantity_min

    try:
        phieu = PhieuNhapSach(quan_ly_id=ql.id)
        db.session.add(phieu)
        db.session.flush()

        for idx, item in enumerate(items, start=1):
            book_id = item.get('book_id')
            book_name = (item.get('book_name') or '').strip()
            qty = int(item.get('quantity') or 0)
            price_entry = float(item.get('price_entry') or 0)
            selling_price = float(item.get('selling_price') or 0)
            raw_cates = item.get('categories', '')
            raw_authors = item.get('authors', '')
            image = (item.get('image') or '').strip() or None

            if not book_name:
                raise ValueError(f"Dòng {idx}: Vui lòng nhập tên sách!")
            if qty < qty_min or qty > inv_min:
                raise ValueError(
                    f"Dòng {idx} ({book_name}): Số lượng nhập ({qty}) phải nằm trong khoảng từ {qty_min} đến {inv_min} theo quy định!"
                )
            if price_entry <= 0:
                raise ValueError(f"Dòng {idx} ({book_name}): Giá nhập phải lớn hơn 0!")

            # Tìm sách cũ theo ID hoặc trùng tên (không phân biệt hoa/thường)
            sach = Sach.query.get(int(book_id)) if book_id else None
            if not sach:
                sach = Sach.query.filter(
                    db.func.lower(Sach.book_name) == book_name.lower()
                ).first()

            categories = _get_or_create_categories(raw_cates)
            authors = _get_or_create_authors(raw_authors)

            if sach:
                if sach.quantity >= inv_min:
                    raise ValueError(
                        f"Dòng {idx} ({sach.book_name}): Tồn kho hiện tại là {sach.quantity} "
                        f"(>= {inv_min}), không được phép nhập thêm theo quy định!"
                    )
                sach.quantity += qty
                if selling_price > 0:
                    sach.price = selling_price
                if image:
                    sach.image = image
                for tl in categories:
                    if tl not in sach.the_loais:
                        sach.the_loais.append(tl)
                for tg in authors:
                    if tg not in sach.tac_gias:
                        sach.tac_gias.append(tg)
            else:
                if not categories:
                    raise ValueError(f"Dòng {idx} ({book_name}): Sách mới cần có ít nhất 1 thể loại!")
                if not authors:
                    raise ValueError(f"Dòng {idx} ({book_name}): Sách mới cần có ít nhất 1 tác giả!")

                sach = Sach(
                    book_name=book_name,
                    price=selling_price if selling_price > 0 else price_entry,
                    quantity=qty,
                    image=image,
                    the_loais=categories,
                    tac_gias=authors
                )
                db.session.add(sach)
                db.session.flush()

            detail = ChiTietPhieuNhapSach(
                price_entry=price_entry,
                quantity=qty,
                total_amount_entry=price_entry * qty,
                phieu_nhap_id=phieu.id,
                sach_id=sach.id
            )
            db.session.add(detail)

        db.session.commit()
        return phieu
    except Exception:
        db.session.rollback()
        raise

def find_pickup_order(order_code):
    order_code = order_code.strip().upper()

    if not order_code.startswith("NSBST"):
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_number = order_code[5:]

    if not order_number.isascii() or not order_number.isdigit():
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_id = int(order_number)

    order = DonDatHang.query.get(order_id)

    if not order:
        raise ValueError("Không tìm thấy đơn hàng!")

    payment = ThanhToan.query.filter_by(
        don_dat_hang_id=order_id,
        pay_method="Nhận sách và thanh toán tại quầy"
    ).first()

    if not payment:
        raise ValueError("Đây không phải đơn nhận sách tại quầy!")

    details = db.session.query(
    ChiTietDonHang, Sach.book_name
    ).join(
    Sach, ChiTietDonHang.sach_id == Sach.id
    ).filter(
    ChiTietDonHang.dot_dat_hang_id == order_id
    ).all()

    return order, payment, details

def expire_pickup_orders():# Hủy đơn hàng tự động
    now = datetime.now()
    try:
        orders = DonDatHang.query.filter(
            DonDatHang.expires_at <= now,
            DonDatHang.stock_reserved == True,
            DonDatHang.status.in_([
                "Chờ xác nhận",
                "Đã xác nhận",
                "Chờ nhận sách"
            ])
        ).order_by(DonDatHang.id).with_for_update().all()
        count = 0
        for order in orders:
            payment = order.thanh_toan
            if not payment:
                continue
            if payment.pay_method != "Nhận sách và thanh toán tại quầy":
                continue
            if payment.status not in ("Chờ thanh toán", "Chờ xác nhận"):
                continue
            if order.hoa_don:
               continue
            # Hoàn lại sách đã giữ
            details = sorted(
                order.chi_tiet_don_hangs,
                key=lambda detail: detail.sach_id
            )
            for detail in details:
                sach = Sach.query.filter_by(
                    id=detail.sach_id
                ).with_for_update().first()
                if not sach:
                    raise ValueError("Không tìm thấy sách để hoàn kho!")
                sach.quantity += detail.quantity
            order.status = "Đã hủy"
            order.stock_reserved = False
            payment.status = "Đã hủy"
            count += 1
        db.session.commit()
        return count
    except Exception:
        db.session.rollback()
        raise

def confirm_pickup_order(order_code):
    order_code = order_code.strip().upper()

    if not order_code.startswith("NSBST"):
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_number = order_code[5:]

    if not order_number.isascii() or not order_number.isdigit():
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_id = int(order_number)

    try:
        order = DonDatHang.query.filter_by(
            id=order_id
        ).with_for_update().first()

        if not order:
            raise ValueError("Không tìm thấy đơn hàng!")

        if order.status != "Chờ xác nhận":
            raise ValueError("Đơn hàng không ở trạng thái chờ xác nhận!")

        payment = order.thanh_toan

        if not payment or payment.pay_method != "Nhận sách và thanh toán tại quầy":
            raise ValueError("Đây không phải đơn nhận sách tại quầy!")

        if payment.status not in ("Chờ thanh toán", "Chờ xác nhận"):
            raise ValueError("Trạng thái thanh toán không hợp lệ!")

        if not order.stock_reserved:
            raise ValueError("Đơn hàng chưa được giữ sách!")

        if not order.expires_at or order.expires_at <= datetime.now():
            raise ValueError("Đơn hàng không còn trong thời hạn nhận sách!")

        if order.hoa_don:
            raise ValueError("Đơn hàng đã có hóa đơn!")

        order.status = "Đã xác nhận"

        db.session.commit()

        return order.id

    except Exception:
        db.session.rollback()
        raise

def pay_pickup_order(order_code):
    order_code = order_code.strip().upper()

    if not order_code.startswith("NSBST"):
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_number = order_code[5:]

    if not order_number.isascii() or not order_number.isdigit():
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_id = int(order_number)

    try:
        order = DonDatHang.query.filter_by(
            id=order_id
        ).with_for_update().first()

        if not order:
            raise ValueError("Không tìm thấy đơn hàng!")

        if order.status != "Đã xác nhận":
            raise ValueError("Đơn hàng chưa được xác nhận hoặc đã được xử lý!")

        payment = order.thanh_toan

        if not payment:
            raise ValueError("Không tìm thấy thông tin thanh toán!")

        if payment.pay_method != "Nhận sách và thanh toán tại quầy":
            raise ValueError("Đây không phải đơn nhận sách tại quầy!")

        if payment.status not in ("Chờ thanh toán", "Chờ xác nhận"):
            raise ValueError("Trạng thái thanh toán không hợp lệ!")

        if not order.stock_reserved:
            raise ValueError("Đơn hàng chưa được giữ sách!")

        if not order.expires_at or order.expires_at <= datetime.now():
            raise ValueError("Đơn hàng đã quá hạn nhận sách!")

        if order.hoa_don:
            raise ValueError("Đơn hàng đã có hóa đơn!")

        # Cập nhật trạng thái thanh toán
        payment.status = "Đã thanh toán"
        order.status = "Đã thanh toán"

        db.session.commit()

        return order.id

    except Exception:
        db.session.rollback()
        raise

def create_pickup_invoice(order_code):
    order_code = order_code.strip().upper()

    if not order_code.startswith("NSBST"):
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_number = order_code[5:]

    if not order_number.isascii() or not order_number.isdigit():
        raise ValueError("Mã đơn hàng không hợp lệ!")

    order_id = int(order_number)

    try:
        # Kiểm tra quyền nhân viên
        if not current_user.is_authenticated or \
                current_user.user_role != UserRoleEnum.NHAN_VIEN:
            raise ValueError("Bạn không có quyền lập hóa đơn!")

        # Tìm đơn hàng
        order = DonDatHang.query.filter_by(
            id=order_id
        ).with_for_update().first()

        if not order:
            raise ValueError("Không tìm thấy đơn hàng!")

        if order.hoa_don:
            raise ValueError("Đơn hàng đã được lập hóa đơn!")

        if order.status != "Đã thanh toán":
            raise ValueError("Đơn hàng chưa thanh toán!")

        payment = order.thanh_toan

        if not payment or payment.status != "Đã thanh toán":
            raise ValueError("Khách hàng chưa thanh toán!")

        if payment.pay_method != "Nhận sách và thanh toán tại quầy":
            raise ValueError("Đây không phải đơn nhận tại quầy!")

        if not order.stock_reserved:
            raise ValueError("Đơn hàng chưa được giữ sách!")

        if not order.chi_tiet_don_hangs:
            raise ValueError("Đơn hàng không có sách!")

        # Tạo hóa đơn
        invoice = HoaDon(
            create_date=datetime.now().date(),
            total_amount=order.total_amount,
            nhan_vien_id=current_user.id,
            don_dat_hang_id=order.id
        )

        db.session.add(invoice)
        db.session.flush()

        # Tạo chi tiết hóa đơn
        for detail in order.chi_tiet_don_hangs:
            invoice_detail = ChiTietHoaDon(
                quantity=detail.quantity,
                selling_price=detail.unit_price,
                hoa_don_id=invoice.id,
                sach_id=detail.sach_id
            )

            db.session.add(invoice_detail)

        # Kết thúc giữ sách
        # Không trừ tồn kho lần nữa
        order.stock_reserved = False
        order.status = "Hoàn thành"

        invoice_id = invoice.id

        db.session.commit()

        return invoice_id

    except Exception:
        db.session.rollback()
        raise

def create_direct_invoice(cart):
    try:
        if not current_user.is_authenticated or \
                current_user.user_role != UserRoleEnum.NHAN_VIEN:
            raise ValueError("Bạn không có quyền bán hàng!")

        if not cart:
            raise ValueError("Giỏ hàng đang trống!")

        total_amount = 0
        items = []

        # Kiểm tra sách và số lượng tồn kho
        for book_id in sorted(cart, key=int):
            quantity = int(cart[book_id])

            sach = Sach.query.filter_by(
                id=int(book_id)
            ).with_for_update().first()

            if not sach:
                raise ValueError("Không tìm thấy sách!")

            if quantity <= 0:
                raise ValueError("Số lượng không hợp lệ!")

            if quantity > sach.quantity:
                raise ValueError(
                    f"Sách {sach.book_name} chỉ còn {sach.quantity} cuốn!"
                )

            total_amount += sach.price * quantity
            items.append((sach, quantity))

        # Tạo hóa đơn bán trực tiếp
        invoice = HoaDon(
            create_date=datetime.now().date(),
            total_amount=total_amount,
            nhan_vien_id=current_user.id,
            don_dat_hang_id=None
        )

        db.session.add(invoice)
        db.session.flush()

        # Tạo chi tiết hóa đơn và trừ tồn kho
        for sach, quantity in items:
            detail = ChiTietHoaDon(
                quantity=quantity,
                selling_price=sach.price,
                hoa_don_id=invoice.id,
                sach_id=sach.id
            )

            db.session.add(detail)

            sach.quantity -= quantity

        invoice_id = invoice.id
        db.session.commit()

        return invoice_id

    except Exception:
        db.session.rollback()
        raise

def get_customer_orders(customer_id):
    return DonDatHang.query.filter(
        DonDatHang.khach_hang_id == customer_id
    ).order_by(
        DonDatHang.create_date.desc(),
        DonDatHang.id.desc()
    ).all()

def get_customer_order_detail(order_id, customer_id):

    order = DonDatHang.query.filter_by(
        id=order_id,
        khach_hang_id=customer_id
    ).first()

    if not order:
        return None, []

    details = db.session.query(
        ChiTietDonHang, Sach.book_name
    ).join(
        Sach, ChiTietDonHang.sach_id == Sach.id
    ).filter(
        ChiTietDonHang.dot_dat_hang_id == order.id
    ).all()

    return order, details

def can_customer_cancel(order):
    payment = order.thanh_toan

    if not payment or order.hoa_don:
        return False

    if payment.status not in ("Chờ thanh toán", "Chờ xác nhận"):
        return False

    if payment.pay_method == "Nhận sách và thanh toán tại quầy":
        return order.status in ("Chờ xác nhận", "Đã xác nhận")

    if payment.pay_method == "Thanh toán khi nhận hàng":
        return order.status == "Chờ xác nhận"

    return False


def cancel_customer_order(order_id, customer_id):
    try:
        # Tìm đơn hàng thuộc khách hàng đang đăng nhập
        order = DonDatHang.query.filter_by(
            id=order_id,
            khach_hang_id=customer_id
        ).with_for_update().first()

        if not order:
            raise ValueError("Không tìm thấy đơn hàng!")

        # Kiểm tra điều kiện hủy đơn
        if not can_customer_cancel(order):
            raise ValueError("Đơn hàng không thể hủy!")

        payment = order.thanh_toan

        # Hoàn lại tồn kho nếu đơn đã giữ sách
        if order.stock_reserved:

            details = sorted(
                order.chi_tiet_don_hangs,
                key=lambda detail: detail.sach_id
            )

            for detail in details:

                sach = Sach.query.filter_by(
                    id=detail.sach_id
                ).with_for_update().first()

                if not sach:
                    raise ValueError("Không tìm thấy sách để hoàn kho!")

                sach.quantity += detail.quantity

        # Cập nhật trạng thái
        order.stock_reserved = False
        order.status = "Đã hủy"
        payment.status = "Đã hủy"

        db.session.commit()

        return order.id

    except Exception:
        db.session.rollback()
        raise