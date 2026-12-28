"""Product catalog with in-memory stock."""
import copy


class NotFound(LookupError):
    pass


_SEED = {
    "P1": {"name": "Áo thun", "price": 150_000, "stock": 10},
    "P2": {"name": "Giày chạy bộ", "price": 1_200_000, "stock": 3},
    "P3": {"name": "Mũ lưỡi trai", "price": 90_000, "stock": 0},
}
PRODUCTS: dict = {}


def reset():
    PRODUCTS.clear()
    PRODUCTS.update(copy.deepcopy(_SEED))


def get_product(pid):
    if pid not in PRODUCTS:
        raise NotFound(f"Không tìm thấy sản phẩm {pid}")
    return PRODUCTS[pid]


def in_stock(pid, qty):
    return get_product(pid)["stock"] >= qty


def reserve(pid, qty):
    product = get_product(pid)
    if product["stock"] < qty:
        raise NotFound(f"Sản phẩm {pid} không đủ hàng")
    product["stock"] -= qty


reset()
