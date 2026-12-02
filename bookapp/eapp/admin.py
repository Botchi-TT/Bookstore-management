from flask import redirect, request
from flask_admin import Admin, AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from wtforms.fields.numeric import FloatField
from flask_login import current_user, logout_user
from eapp import app, db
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

    @expose('/')
    def index(self):
        return self.render('admin/manager/nhap_sach.html')


class ManagerModelView(RoleModelView):
    allowed_roles = [UserRoleEnum.QUAN_LY, UserRoleEnum.QUAN_TRI]
    readonly_roles = [UserRoleEnum.QUAN_TRI]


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
    allowed_roles = [UserRoleEnum.QUAN_TRI, UserRoleEnum.QUAN_LY]

    @expose('/')
    def index(self):
        return self.render('admin/stats.html')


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