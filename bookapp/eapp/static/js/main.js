function addToCart(id, name, price) {
    fetch('/api/cart', {
        method: 'POST',
        body: JSON.stringify({ id: id, name: name, price: price }),
        headers: { 'Content-Type': 'application/json' }
    })
    .then(res => res.json())
    .then(data => {
        for (let e of document.getElementsByClassName('cart-counter')) {
            e.innerText = data.total_quantity;
        }
    });
}

function buyNow(id, name, price) {
    fetch('/api/cart', {
        method: 'POST',
        body: JSON.stringify({ id: id, name: name, price: price }),
        headers: { 'Content-Type': 'application/json' }
    })
    .then(res => res.json())
    .then(() => {
        window.location.href = '/cart';
    });
}

function updateCart(id, obj) {
    fetch(`/api/cart/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ quantity: obj.value }),
        headers: { 'Content-Type': 'application/json' }
    })
    .then(res => res.json())
    .then(data => {
        for (let e of document.getElementsByClassName('cart-counter')) {
            e.innerText = data.total_quantity;
        }
        for (let e of document.getElementsByClassName('cart-amount')) {
            e.innerText = data.total_amount.toLocaleString('en');
        }
    });
}

function deleteCart(id) {
    if (confirm('Bạn chắc chắn muốn xóa sách này khỏi giỏ?')) {
        fetch(`/api/cart/${id}`, { method: 'DELETE' })
        .then(res => res.json())
        .then(data => {
            const row = document.getElementById(`cart${id}`);
            if (row) row.style.display = 'none';

            for (let e of document.getElementsByClassName('cart-counter')) {
                e.innerText = data.total_quantity;
            }
            for (let e of document.getElementsByClassName('cart-amount')) {
                e.innerText = data.total_amount.toLocaleString('en');
            }
        });
    }
}

function pay() {
    const addressInput = document.getElementById('shipping_address');
    const payMethodInput = document.getElementById('pay_method');

    if (!addressInput.value.trim()) {
        alert('Vui lòng nhập địa chỉ giao hàng trước khi thanh toán!');
        addressInput.focus();
        return;
    }

    if (confirm('Bạn chắc chắn muốn đặt hàng và thanh toán?')) {
        fetch('/api/pay', {
            method: 'POST',
            body: JSON.stringify({
                address: addressInput.value.trim(),
                pay_method: payMethodInput.value
            }),
            headers: { 'Content-Type': 'application/json' }
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === 200) {
                alert('Đặt hàng thành công!');
                location.reload();
            } else {
                alert(`Không thể thanh toán: ${data.err_msg}`);
            }
        });
    }
}