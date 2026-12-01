import math
from flask import render_template, request, redirect, session
from eapp import app, login, dao
from flask_login import login_user, logout_user, login_required

@app.route("/")
def index():
    count = dao.count_books()
    page_size = app.config['PAGE_SIZE']
    books = dao.load_books(
        kw=request.args.get('kw'),
        cate_id=request.args.get('category_id'),
        page=int(request.args.get('page', 1))
    )
    return render_template(
        'index.html',
        books=books,
        pages=math.ceil(count / page_size)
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
            return redirect(next_url or '/')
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


@app.route('/logout')
def logout_view():
    logout_user()
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True)