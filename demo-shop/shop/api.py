"""HTTP API. One in-memory cart per app (ponytail: demo SUT, no sessions)."""
from datetime import datetime

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from shop.auth import Auth, AuthError, LockedError
from shop.cart import Cart, CartError
from shop.catalog import NotFound
from shop.checkout import CheckoutError, checkout
from shop.discount import DiscountError
from shop.payment import PaymentError

app = FastAPI(title="demo-shop")
state = {"cart": Cart(), "auth": Auth()}


class LoginIn(BaseModel):
    email: str
    password: str


class ItemIn(BaseModel):
    pid: str
    qty: int = 1


class CheckoutIn(BaseModel):
    card: str
    code: str | None = None


@app.post("/login")
def login_endpoint(body: LoginIn):
    try:
        return {"token": state["auth"].login(body.email, body.password, datetime.now())}
    except LockedError as e:
        raise HTTPException(423, str(e))
    except AuthError as e:
        raise HTTPException(401, str(e))


@app.post("/cart/items")
def add_item_endpoint(body: ItemIn):
    try:
        state["cart"].add(body.pid, body.qty)
    except NotFound as e:
        raise HTTPException(404, str(e))
    except CartError as e:
        raise HTTPException(400, str(e))
    return {"items": state["cart"].items}


@app.get("/cart")
def get_cart_endpoint():
    cart = state["cart"]
    return {"items": cart.items, "subtotal": cart.subtotal()}


@app.post("/checkout")
def checkout_endpoint(body: CheckoutIn):
    try:
        return checkout(state["cart"], body.card, body.code)
    except (CheckoutError, DiscountError) as e:
        raise HTTPException(400, str(e))
    except PaymentError as e:
        raise HTTPException(402, str(e))
