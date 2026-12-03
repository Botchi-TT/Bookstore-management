from datetime import date
from flask import redirect, request, flash, url_for
from flask_admin import Admin, AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from wtforms.fields.numeric import FloatField
from flask_login import current_user, logout_user
from eapp import app, db, dao
from eapp.models import (
    UserRoleEnum, Sach, TheLoai, TacGia,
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
        return self.render('admin/staff/ban_hang.html')


class SalesModelView(RoleModelView):
    allowed_roles = [UserRoleEnum.NHAN_VIEN, UserRoleEnum.QUAN_LY, UserRoleEnum.QUAN_TRI]
    readonly_roles = [UserRoleEnum.QUAN_LY, UserRoleEnum.QUAN_TRI]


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


# --- 3. NHÓM HỆ THỐNG & BÁO CÁO (QUẢN TRỊ) ---

class StatsView(RoleBaseView):
    allowed_roles = [UserRoleEnum.QUAN_TRI]

    @expose('/')
    def index(self):
        today = date.today()
        available_years = list(range(today.year, today.year - 6, -1))

        selected_month = request.args.get('month', str(today.month)).strip()
        selected_year = request.args.get('year', str(today.year)).strip()

        year, month, err_msg = dao.validate_report_month(selected_month, selected_year)
        report_data = dao.get_monthly_reports(year, month) if not err_msg else None

        return self.render(
            'admin/stats.html',
            available_years=available_years,
            selected_month=selected_month,
            selected_year=selected_year,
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
admin.add_view(BanHangView(name="Bán sách tại quầy", endpoint="ban_hang", category="Bán hàng"))
admin.add_view(SalesModelView(DonDatHang, db.session, name="Đơn đặt hàng", category="Bán hàng"))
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