from datetime import date
from flask import redirect, request, flash, url_for, session, abort
from secrets import token_hex, compare_digest
from flask_admin import Admin, AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from wtforms.fields.numeric import FloatField
from flask_login import current_user, logout_user
from eapp import app, db, dao
from eapp.models import (
    UserRoleEnum, Sach, TheLoai, TacGia,ChiTietDonHang, ChiTietHoaDon,
    HoaDon, DonDatHang, PhieuNhapSach, QuyDinh, NguoiDung
)


class MyAdminIndexView(AdminIndexView):
    @expose('/')
    def index(self):
        return self.render('admin/index.html')


admin = Admin(
    app=app,
    name="Bookstore Management",
    index_view=MyAdminIndexView()
)


# --- CÁC LỚP PHÂN QUYỀN DÙNG CHUNG ---

class RoleModelView(ModelView):
    allowed_roles = []
    readonly_roles = []  # Các vai trò chỉ được xem, không thêm/sửa/xóa

    def is_accessible(self):
        return (
            current_user.is_authenticated
            and current_user.user_role in self.allowed_roles
        )

    def inaccessible_callback(self, name, **kwargs):
        return redirect('/login?next=' + request.url)

    def _is_readonly(self):
        return (
            current_user.is_authenticated
            and current_user.user_role in self.readonly_roles
        )

    @property
    def can_create(self):
        return not self._is_readonly()

    @property
    def can_edit(self):
        return not self._is_readonly()

    @property
    def can_delete(self):
        return not self._is_readonly()


class RoleBaseView(BaseView):
    allowed_roles = []

    def is_accessible(self):
        return (
            current_user.is_authenticated
            and current_user.user_role in self.allowed_roles
        )

    def inaccessible_callback(self, name, **kwargs):
        return redirect('/login?next=' + request.url)


# --- 1. NHÓM BÁN HÀNG (NHÂN VIÊN) ---

class BanHangView(RoleBaseView):
    allowed_roles = [UserRoleEnum.NHAN_VIEN]

    @expose('/')
    def index(self):
        order_code = request.args.get('order_code', '').strip()

        order = None
        payment = None
        details = []
        err_msg = None

        if order_code:
            try:
                order, payment, details = dao.find_pickup_order(order_code)
            except ValueError as ex:
                err_msg = str(ex)

        return self.render(
            'admin/staff/ban_hang.html',
            order_code=order_code,
            order=order,
            payment=payment,
            details=details,
            err_msg=err_msg,
            confirm_token=session.setdefault(
            "pickup_confirm_csrf", token_hex(32)
        )
)
    @expose('/confirm', methods=['POST'])
    def confirm_order(self):
        if not self.is_accessible():
            abort(403)

        expected_token = session.get("pickup_confirm_csrf")
        submitted_token = request.form.get("csrf_token", "")

        if not expected_token or not compare_digest(expected_token, submitted_token):
            abort(403)

        order_code = request.form.get('order_code', '').strip()

        try:
            dao.confirm_pickup_order(order_code)

            flash("Xác nhận đơn hàng thành công!", "success")

        except ValueError as ex:
            flash(str(ex), "danger")

        return redirect(
            url_for('ban_hang.index', order_code=order_code)
        )
    
    @expose('/pay', methods=['POST'])
    def pay_order(self):
        if not self.is_accessible():
            abort(403)

        expected_token = session.get("pickup_confirm_csrf")
        submitted_token = request.form.get("csrf_token", "")

        if not expected_token or not compare_digest(
            expected_token, submitted_token
        ):
            abort(403)

        order_code = request.form.get('order_code', '').strip()

        try:
            dao.pay_pickup_order(order_code)

            flash("Xác nhận thu tiền thành công!", "success")

        except ValueError as ex:
            flash(str(ex), "danger")

        return redirect(
            url_for('ban_hang.index', order_code=order_code)
        )
    
    @expose('/create-invoice', methods=['POST'])
    def create_invoice(self):
        if not self.is_accessible():
            abort(403)

        expected_token = session.get("pickup_confirm_csrf")
        submitted_token = request.form.get("csrf_token", "")

        if not expected_token or not compare_digest(
            expected_token, submitted_token
        ):
            abort(403)

        order_code = request.form.get('order_code', '').strip()

        try:
            invoice_id = dao.create_pickup_invoice(order_code)

            flash(
                f"Lập hóa đơn HD{invoice_id:06d} thành công!",
                "success"
            )

        except ValueError as ex:
            flash(str(ex), "danger")

        return redirect(
            url_for('ban_hang.index', order_code=order_code)
        )
    @expose('/invoice/<int:invoice_id>')
    def print_invoice(self, invoice_id):
        if not self.is_accessible():
            abort(403)

        invoice = HoaDon.query.get_or_404(invoice_id)

        details = db.session.query(
            ChiTietHoaDon, Sach.book_name
        ).join(
            Sach, ChiTietHoaDon.sach_id == Sach.id
        ).filter(
            ChiTietHoaDon.hoa_don_id == invoice.id
        ).all()

        total_quantity = sum(
            detail.quantity for detail, book_name in details
        )

        if invoice.don_dat_hang_id:
            order_code = f"NSBST{invoice.don_dat_hang_id:06d}"

            back_url = url_for(
                'ban_hang.index',
                order_code=order_code
            )
        else:
            back_url = url_for('ban_truc_tiep.index')

        return self.render(
            'admin/staff/in_hoa_don.html',
            invoice=invoice,
            details=details,
            total_quantity=total_quantity,
            back_url=back_url
        )
    
class SalesModelView(RoleModelView):
    allowed_roles = [UserRoleEnum.NHAN_VIEN, UserRoleEnum.QUAN_LY, UserRoleEnum.QUAN_TRI]
    readonly_roles = [UserRoleEnum.QUAN_LY, UserRoleEnum.QUAN_TRI]

class BanTrucTiepView(RoleBaseView):
    allowed_roles = [UserRoleEnum.NHAN_VIEN]

    @expose('/', methods=['GET', 'POST'])
    def index(self):

        # Giỏ hàng riêng theo ID nhân viên
        cart_key = f"staff_cart_{current_user.id}"
        token_key = f"staff_sale_csrf_{current_user.id}"

        cart = dict(session.get(cart_key, {}))

        csrf_token = session.setdefault(
            token_key, token_hex(32)
        )

        if request.method == 'POST':

            if not self.is_accessible():
                abort(403)

            submitted_token = request.form.get('csrf_token', '')

            if not compare_digest(csrf_token, submitted_token):
                abort(403)

            action = request.form.get('action')
            book_id = request.form.get('book_id', '')
            kw = request.form.get('kw', '')

            try:
                # Thêm sách vào giỏ hàng
                if action == 'add':
                    quantity = request.form.get('quantity', type=int)

                    if not quantity or quantity <= 0:
                        raise ValueError("Số lượng không hợp lệ!")

                    sach = Sach.query.get(int(book_id))

                    if not sach:
                        raise ValueError("Không tìm thấy sách!")

                    new_quantity = cart.get(book_id, 0) + quantity

                    if new_quantity > sach.quantity:
                        raise ValueError("Không đủ sách trong kho!")

                    cart[book_id] = new_quantity
                    session[cart_key] = cart

                    flash("Đã thêm sách vào giỏ hàng!", "success")

                # Xóa sách khỏi giỏ hàng
                elif action == 'remove':
                    cart.pop(book_id, None)
                    session[cart_key] = cart

                # Xóa toàn bộ giỏ hàng
                elif action == 'clear':
                    session.pop(cart_key, None)

                # Thanh toán và lập hóa đơn
                elif action == 'checkout':
                    invoice_id = dao.create_direct_invoice(cart)

                    session.pop(cart_key, None)
                    session[token_key] = token_hex(32)

                    session[f"last_invoice_{current_user.id}"] = invoice_id

                    return redirect(
                        url_for(
                            'ban_hang.print_invoice',
                            invoice_id=invoice_id
                        )
                    )

            except ValueError as ex:
                flash(str(ex), "danger")

            return redirect(
                url_for('ban_truc_tiep.index', kw=kw)
            )

        # Tìm kiếm sách theo tên
        kw = request.args.get('kw', '').strip()
        books = []

        if kw:
            books = Sach.query.filter(
                Sach.book_name.contains(kw, autoescape=True)
            ).order_by(Sach.book_name).limit(30).all()

        # Lấy thông tin giỏ hàng
        cart_items = []
        total_amount = 0

        for book_id, quantity in cart.items():
            sach = Sach.query.get(int(book_id))

            cart_items.append({
                'id': book_id,
                'sach': sach,
                'quantity': quantity
            })

            if sach:
                total_amount += sach.price * quantity

        return self.render(
                'admin/staff/ban_truc_tiep.html',
                books=books,
                kw=kw,
                cart_items=cart_items,
                total_amount=total_amount,
                csrf_token=csrf_token,
                last_invoice_id=session.get(
                f"last_invoice_{current_user.id}"
        )
            )

# --- 2. NHÓM KHO & DANH MỤC (QUẢN LÝ) ---

class NhapSachView(RoleBaseView):
    allowed_roles = [UserRoleEnum.QUAN_LY]

    @expose('/', methods=['GET', 'POST'])
    def index(self):
        if request.method == 'POST':
            book_ids = request.form.getlist('book_id[]')
            book_names = request.form.getlist('book_name[]')
            categories_list = request.form.getlist('categories[]')
            authors_list = request.form.getlist('authors[]')
            prices_entry = request.form.getlist('price_entry[]')
            selling_prices = request.form.getlist('selling_price[]')
            quantities = request.form.getlist('quantity[]')
            images = request.form.getlist('image[]')

            items = []
            for i in range(len(book_names)):
                if not book_names[i].strip() and not book_ids[i]:
                    continue
                items.append({
                    'book_id': book_ids[i],
                    'book_name': book_names[i],
                    'categories': categories_list[i],
                    'authors': authors_list[i],
                    'price_entry': prices_entry[i],
                    'selling_price': selling_prices[i],
                    'quantity': quantities[i],
                    'image': images[i] if i < len(images) else ''
                })

            try:
                phieu = dao.create_import_receipt(current_user.id, items)
                flash(f'Lập phiếu nhập sách #{phieu.id} thành công!', 'success')
                return redirect(url_for('.index'))
            except Exception as ex:
                flash(str(ex), 'error')

        rule = dao.get_latest_rule()
        books = dao.load_all_books()
        categories = dao.load_categories()
        authors = dao.load_authors()

        books_data = [
            {
                'id': b.id,
                'book_name': b.book_name,
                'price': b.price,
                'quantity': b.quantity,
                'image': b.image or '',
                'categories': ', '.join(tl.category_name for tl in b.the_loais),
                'authors': ', '.join(tg.author_name for tg in b.tac_gias)
            }
            for b in books
        ]

        return self.render(
            'admin/manager/nhap_sach.html',
            rule=rule,
            books=books,
            books_data=books_data,
            categories=categories,
            authors=authors
        )


class ManagerModelView(RoleModelView):
    allowed_roles = [UserRoleEnum.QUAN_LY, UserRoleEnum.QUAN_TRI]
    readonly_roles = [UserRoleEnum.QUAN_TRI]
    can_create = False


class SachView(ManagerModelView):
    column_list = ['id', 'book_name', 'price', 'quantity']
    column_searchable_list = ['book_name']
    column_filters = ['book_name', 'price', 'quantity']
    can_export = True

    form_columns = ['book_name', 'price', 'quantity', 'image', 'the_loais', 'tac_gias']
    form_overrides = {
        'price': FloatField
    }

    column_labels = {
        'book_name': 'Tên sách',
        'price': 'Giá bán',
        'quantity': 'Số lượng tồn',
        'image': 'Link ảnh (Cloudinary)',
        'the_loais': 'Thể loại',
        'tac_gias': 'Tác giả'
    }

class OrderModelView(SalesModelView):
    can_create = False
    can_edit = False
    can_delete = False


# --- 3. NHÓM HỆ THỐNG & BÁO CÁO (QUẢN TRỊ) ---

class StatsView(RoleBaseView):
    allowed_roles = [UserRoleEnum.QUAN_TRI, UserRoleEnum.QUAN_LY]

    @expose('/')
    def index(self):
        # Tải toàn bộ loại sách để hiển thị trong danh sách lựa chọn tiêu chí
        categories = dao.load_categories()
        current_year = date.today().year
        # Tạo danh sách 6 năm gần nhất (từ năm hiện tại lùi về trước) cho dropdown chọn năm
        available_years = list(range(current_year, current_year - 6, -1))

        # Đọc các tham số tiêu chí do người dùng gửi lên từ form lọc (method GET)
        selected_month = request.args.get('month', '').strip()
        selected_year = request.args.get('year', str(current_year)).strip()
        selected_category_id = request.args.get('category_id', '').strip()
        is_confirmed = request.args.get('confirm') == '1'

        err_msg = None
        report_data = None
        selected_category_name = "Tất cả loại sách"

        # Chỉ kiểm tra và truy vấn thống kê khi người dùng đã bấm nút "Xác nhận xem báo cáo"
        if is_confirmed:
            year, month, category_id, err_msg = dao.validate_report_criteria(
                selected_month, selected_year, selected_category_id
            )

            # Nếu tiêu chí hợp lệ thì lấy dữ liệu hóa đơn/đơn hàng và tính thống kê
            if not err_msg:
                report_data = dao.get_revenue_stats(
                    year=year, month=month, category_id=category_id
                )

                # Lấy tên loại sách tương ứng để hiển thị tiêu đề báo cáo rõ ràng hơn
                if category_id is not None:
                    matched_category = next(
                        (c for c in categories if c.id == category_id), None
                    )
                    if matched_category:
                        selected_category_name = matched_category.category_name

        return self.render(
            'admin/stats.html',
            categories=categories,
            available_years=available_years,
            selected_month=selected_month,
            selected_year=selected_year,
            selected_category_id=selected_category_id,
            selected_category_name=selected_category_name,
            is_confirmed=is_confirmed,
            err_msg=err_msg,
            report_data=report_data,
        )


class AdminOnlyView(RoleModelView):
    allowed_roles = [UserRoleEnum.QUAN_TRI]


class NguoiDungView(AdminOnlyView):
    column_list = ['id', 'name', 'user_name', 'email', 'user_role']
    column_searchable_list = ['name', 'user_name', 'email']
    column_filters = ['user_role']


# --- ĐĂNG XUẤT ---

class LogoutView(BaseView):
    @expose('/')
    def index(self):
        logout_user()
        return redirect('/login')

    def is_accessible(self):
        return current_user.is_authenticated


# --- ĐĂNG KÝ MENU THEO CATEGORY ---

# Nhóm Bán hàng
admin.add_view(BanHangView(name="Tra cứu đơn đặt hàng", endpoint="ban_hang", category="Bán hàng"))
admin.add_view(BanTrucTiepView(name="Bán sách trực tiếp tại quầy", endpoint="ban_truc_tiep", category="Bán hàng"))
admin.add_view(OrderModelView(DonDatHang, db.session, name="Đơn đặt hàng", category="Bán hàng"))
admin.add_view(SalesModelView(HoaDon, db.session, name="Hóa đơn", category="Bán hàng"))

# Nhóm Kho & Danh mục
admin.add_view(NhapSachView(name="Lập phiếu nhập sách", endpoint="nhap_sach", category="Kho & Danh mục"))
admin.add_view(SachView(Sach, db.session, name="Sách", category="Kho & Danh mục"))
admin.add_view(ManagerModelView(TheLoai, db.session, name="Thể loại", category="Kho & Danh mục"))
admin.add_view(ManagerModelView(TacGia, db.session, name="Tác giả", category="Kho & Danh mục"))
admin.add_view(ManagerModelView(PhieuNhapSach, db.session, name="Lịch sử phiếu nhập", category="Kho & Danh mục"))

# Nhóm Hệ thống & Báo cáo
admin.add_view(StatsView(name="Thống kê & Báo cáo", endpoint="stats", category="Hệ thống & Báo cáo"))
admin.add_view(AdminOnlyView(QuyDinh, db.session, name="Quy định", category="Hệ thống & Báo cáo"))
admin.add_view(NguoiDungView(NguoiDung, db.session, name="Tài khoản", category="Hệ thống & Báo cáo"))

# Nút đăng xuất
admin.add_view(LogoutView(name="Đăng xuất"))