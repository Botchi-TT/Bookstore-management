import hashlib
from datetime import date, datetime
from flask_login import current_user
from sqlalchemy import extract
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


def validate_report_month(month_str, year_str):
    """Kiểm tra tháng/năm báo cáo hợp lệ và không vượt quá tháng hiện tại."""
    try:
        month = int(month_str)
        year = int(year_str)
    except (TypeError, ValueError):
        return None, None, "Tháng hoặc năm báo cáo không hợp lệ!"

    if not 1 <= month <= 12:
        return None, None, "Tháng báo cáo phải nằm trong khoảng từ 1 đến 12!"

    today = date.today()
    if (year, month) > (today.year, today.month):
        return None, None, "Thời gian báo cáo không được lớn hơn tháng hiện tại!"

    return year, month, None


def _get_monthly_sale_lines(year, month):
    """Lấy các dòng bán sách trong tháng từ Hóa đơn và Đơn đặt hàng chưa xuất hóa đơn."""
    invoice_lines = (
        db.session.query(
            HoaDon.id.label("doc_id"),
            ChiTietHoaDon.sach_id,
            ChiTietHoaDon.quantity,
            (ChiTietHoaDon.quantity * ChiTietHoaDon.selling_price).label("revenue"),
        )
        .join(HoaDon, HoaDon.id == ChiTietHoaDon.hoa_don_id)
        .filter(
            extract("year", HoaDon.create_date) == year,
            extract("month", HoaDon.create_date) == month,
        )
        .all()
    )

    order_lines = (
        db.session.query(
            DonDatHang.id.label("doc_id"),
            ChiTietDonHang.sach_id,
            ChiTietDonHang.quantity,
            (ChiTietDonHang.quantity * ChiTietDonHang.unit_price).label("revenue"),
        )
        .join(DonDatHang, DonDatHang.id == ChiTietDonHang.dot_dat_hang_id)
        .filter(
            extract("year", DonDatHang.create_date) == year,
            extract("month", DonDatHang.create_date) == month,
            ~DonDatHang.hoa_don.has(),
            DonDatHang.status != "Đã hủy",
        )
        .all()
    )

    sale_lines = [("hd", line.doc_id, line) for line in invoice_lines]
    sale_lines.extend(("ddh", line.doc_id, line) for line in order_lines)
    return sale_lines


def get_monthly_reports(year, month):
    """Tổng hợp 2 báo cáo theo tháng: doanh thu theo thể loại và tần suất sách bán."""
    sale_lines = _get_monthly_sale_lines(year, month)
    if not sale_lines:
        return {
            "category_items": [],
            "total_revenue": 0.0,
            "book_items": [],
            "total_quantity": 0,
        }

    book_ids = {line.sach_id for _, _, line in sale_lines}
    book_map = {
        book.id: book for book in Sach.query.filter(Sach.id.in_(book_ids)).all()
    }

    category_stats = {}
    book_stats = {}
    total_revenue = 0.0

    for doc_type, doc_id, line in sale_lines:
        doc_key = (doc_type, doc_id)
        quantity = int(line.quantity or 0)
        revenue = float(line.revenue or 0)
        total_revenue += revenue

        book = book_map.get(line.sach_id)
        category_names = (
            [tl.category_name for tl in book.the_loais]
            if book and book.the_loais
            else ["Chưa phân loại"]
        )

        # Gom doanh thu và số lượt bán theo từng thể loại sách
        for category_name in category_names:
            cat_entry = category_stats.setdefault(
                category_name,
                {"category_name": category_name, "revenue": 0.0, "doc_keys": set()},
            )
            cat_entry["revenue"] += revenue
            cat_entry["doc_keys"].add(doc_key)

        # Gom số lượng bán theo từng đầu sách
        book_entry = book_stats.setdefault(
            line.sach_id,
            {
                "book_name": book.book_name if book else f"Sách #{line.sach_id}",
                "categories": ", ".join(category_names),
                "quantity": 0,
            },
        )
        book_entry["quantity"] += quantity

    category_items = [
        {
            "category_name": entry["category_name"],
            "revenue": entry["revenue"],
            "sale_count": len(entry["doc_keys"]),
        }
        for entry in category_stats.values()
    ]
    category_items.sort(key=lambda item: item["revenue"], reverse=True)

    category_revenue_sum = sum(item["revenue"] for item in category_items)
    for item in category_items:
        item["percent"] = (
            round(item["revenue"] / category_revenue_sum * 100, 2)
            if category_revenue_sum > 0
            else 0
        )

    book_items = sorted(
        book_stats.values(), key=lambda item: item["quantity"], reverse=True
    )
    total_quantity = sum(item["quantity"] for item in book_items)
    for item in book_items:
        item["percent"] = (
            round(item["quantity"] / total_quantity * 100, 2)
            if total_quantity > 0
            else 0
        )

    return {
        "category_items": category_items,
        "total_revenue": total_revenue,
        "book_items": book_items,
        "total_quantity": total_quantity,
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
    return QuyDinh(quantity_entry_min=150, inventory_quantity_min=300, cancel_time=24)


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
