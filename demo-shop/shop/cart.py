"""Shopping cart: quantity per line is 1..MAX_QTY and limited by stock."""
from shop.catalog import get_product, in_stock

MAX_QTY = 99


class CartError(ValueError):
    pass


class Cart:
    def __init__(self):
        self.items = {}

    def add(self, pid, qty=1):
        if not 1 <= qty <= MAX_QTY:
            raise CartError(f"Số lượng phải từ 1 đến {MAX_QTY}")
        new_qty = self.items.get(pid, 0) + qty
        if new_qty > MAX_QTY:
            raise CartError(f"Tối đa {MAX_QTY} sản phẩm mỗi dòng")
        if not in_stock(pid, new_qty):
            raise CartError("Sản phẩm không đủ hàng")
        self.items[pid] = new_qty

    def remove(self, pid):
        if pid not in self.items:
            raise CartError("Sản phẩm không có trong giỏ")
        del self.items[pid]

    def subtotal(self):
        return sum(get_product(pid)["price"] * qty for pid, qty in self.items.items())
