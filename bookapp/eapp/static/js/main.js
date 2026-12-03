function addToCart(id, name, price, quantity = 1) {
    fetch('/api/cart', {
        method: 'POST',
        body: JSON.stringify({
            id: id,
            name: name,
            price: price,
            quantity: Math.max(1, parseInt(quantity) || 1)
        }),
        headers: { 'Content-Type': 'application/json' }
    })
    .then(async res => {
        const data = await res.json();
        if (!res.ok) {
            alert(data.err_msg || 'Không thể thêm vào giỏ!');
            return;
        }
        for (let e of document.getElementsByClassName('cart-counter')) {
            e.innerText = data.total_quantity;
        }
    });
}

function buyNow(id, name, price, quantity = 1) {
    fetch('/api/cart', {
        method: 'POST',
        body: JSON.stringify({
            id: id,
            name: name,
            price: price,
            quantity: Math.max(1, parseInt(quantity) || 1)
        }),
        headers: { 'Content-Type': 'application/json' }
    })
    .then(async res => {
        const data = await res.json();
        if (!res.ok) {
            alert(data.err_msg || 'Không thể mua ngay!');
            return;
        }
        window.location.href = '/cart';
    });
}

function updateCart(id, obj) {
    fetch(`/api/cart/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ quantity: obj.value }),
        headers: { 'Content-Type': 'application/json' }
    })
    .then(async res => {
        const data = await res.json();
        if (!res.ok) {
            alert(data.err_msg || 'Số lượng không hợp lệ!');
            if (data.max_quantity) obj.value = data.max_quantity;
            return;
        }
        for (let e of document.getElementsByClassName('cart-counter')) {
            e.innerText = data.total_quantity;
        }
        for (let e of document.getElementsByClassName('cart-amount')) {
            e.innerText = data.total_amount.toLocaleString('en');
        }
    });
}

function changeDetailQty(delta, maxQty) {
    const input = document.getElementById('book-qty');
    let val = (parseInt(input.value) || 1) + delta;
    if (val < 1) val = 1;
    if (maxQty > 0 && val > maxQty) val = maxQty;
    input.value = val;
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

    if (payMethodInput.value !== "Nhận sách và thanh toán tại quầy"
        && !addressInput.value.trim()) {
        alert('Vui lòng nhập địa chỉ giao hàng trước khi thanh toán!');
        addressInput.focus();
        return;
    }

    if (confirm('Bạn chắc chắn muốn đặt hàng và thanh toán?')) {
        fetch('/api/pay', {
            method: 'POST',
            body: JSON.stringify({
                address: payMethodInput.value === "Nhận sách và thanh toán tại quầy"
                    ? "" : addressInput.value.trim(),
                pay_method: payMethodInput.value
            }),
            headers: { 'Content-Type': 'application/json' }
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === 200) {
                 alert('Đặt hàng thành công!\n' +
                'Mã đơn hàng: ' + data.order_code + '\n' +
                'Số tiền cần thanh toán: ' +
                Number(data.total_amount).toLocaleString('vi-VN') + ' đ');
            location.reload();

            } else {
                alert(`Không thể thanh toán: ${data.err_msg}`);
            }
        });
    }
}
function changePaymentMethod() {
    let method = document.getElementById("pay_method").value;
    let address = document.getElementById("shipping_address");
    let addressGroup = document.getElementById("address-group");
    let pickupMsg = document.getElementById("pickup-msg");
    let payBtn = document.getElementById("pay-btn");

    if (method === "Nhận sách và thanh toán tại quầy") {
        addressGroup.style.display = "none";
        address.required = false;
        pickupMsg.style.display = "block";
        payBtn.innerText = "Xác nhận đặt sách";
    } else {
        addressGroup.style.display = "";
        address.required = true;
        pickupMsg.style.display = "none";
        payBtn.innerText = "Thanh toán";
    }
}