from functools import wraps
from flask import abort, redirect, request
from flask_login import current_user


def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect('/login?next=' + request.url)
            if current_user.user_role not in roles:
                abort(403)  # Chặn truy cập trái quyền
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def count_cart(cart):
    total_amount, total_quantity = 0, 0

    if cart:
        for c in cart.values():
            total_quantity += c['quantity']
            total_amount += c['quantity'] * c['price']

    return {
        'total_amount': total_amount,
        'total_quantity': total_quantity
    }