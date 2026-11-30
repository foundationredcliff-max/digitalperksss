import asyncio
import hashlib
import hmac
import json
import logging
import re
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from itsdangerous import BadSignature, URLSafeTimedSerializer

from digital_perks.config import get_settings
from digital_perks.database import engine, get_session
from digital_perks.models import (
    Campaign,
    CampaignDelivery,
    Category,
    Coupon,
    Customer,
    CustomEmoji,
    Order,
    Payment,
    PaymentVerificationLog,
    Product,
    ShopSetting,
    SupportTicket,
    TicketMessage,
)
from digital_perks.payments.binance_pay import BinancePay, valid_webhook_timestamp
from digital_perks.telegram_format import render_custom_emojis

logging.basicConfig(level=get_settings().log_level.upper())
logger = logging.getLogger("digital_perks.api")
settings = get_settings()
COOKIE_NAME = "digital_perks_admin"
COOKIE_MAX_AGE = 8 * 60 * 60


class TelegramLogin(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int
    first_name: str
    username: str | None = None
    photo_url: str | None = None
    auth_date: int
    hash: str


class ProductInput(BaseModel):
    category_id: int | None = None
    name: str = Field(min_length=1, max_length=180)
    description: str = ""
    price_usdt: Decimal
    stock: int = Field(ge=0)
    delivery_type: str
    delivery_content: str = ""
    image_url: str | None = None
    custom_emoji_id: str | None = None
    is_active: bool = True
    is_hot: bool = False

    @field_validator("price_usdt")
    @classmethod
    def positive_price(cls, value: Decimal) -> Decimal:
        if value <= 0 or not value.is_finite():
            raise ValueError("Price must be a positive finite amount")
        return value

    @field_validator("delivery_type")
    @classmethod
    def valid_delivery(cls, value: str) -> str:
        if value not in {"text", "file", "manual"}:
            raise ValueError("Delivery type must be text, file, or manual")
        return value

    @field_validator("image_url")
    @classmethod
    def valid_image_url(cls, value: str | None) -> str | None:
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Image URL must use http or https")
        return value

    @field_validator("custom_emoji_id")
    @classmethod
    def valid_custom_emoji_id(cls, value: str | None) -> str | None:
        if value and not re.fullmatch(r"\d{1,128}", value):
            raise ValueError("Custom emoji ID must contain only digits")
        return value


class CategoryInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    sort_order: int = 0
    is_active: bool = True


class CouponInput(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    discount_type: str
    discount_value: Decimal
    max_uses: int | None = Field(default=None, ge=1)
    expires_at: datetime | None = None

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("discount_type")
    @classmethod
    def valid_discount_type(cls, value: str) -> str:
        if value not in {"percent", "fixed"}:
            raise ValueError("Discount type must be percent or fixed")
        return value

    @field_validator("discount_value")
    @classmethod
    def valid_discount_value(cls, value: Decimal, info) -> Decimal:
        if value <= 0 or not value.is_finite():
            raise ValueError("Discount must be a positive finite amount")
        if info.data.get("discount_type") == "percent" and value > 100:
            raise ValueError("Percentage discounts cannot exceed 100")
        return value


class CouponUpdate(BaseModel):
    discount_type: str | None = None
    discount_value: Decimal | None = None
    max_uses: int | None = Field(default=None, ge=1)
    expires_at: datetime | None = None
    is_active: bool | None = None

    @field_validator("discount_type")
    @classmethod
    def valid_discount_type(cls, value: str | None) -> str | None:
        if value is not None and value not in {"percent", "fixed"}:
            raise ValueError("Discount type must be percent or fixed")
        return value

    @field_validator("discount_value")
    @classmethod
    def valid_discount_value(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and (value <= 0 or not value.is_finite()):
            raise ValueError("Discount must be a positive finite amount")
        return value

    @model_validator(mode="after")
    def valid_percentage_limit(self):
        if self.discount_type == "percent" and self.discount_value is not None and self.discount_value > 100:
            raise ValueError("Percentage discounts cannot exceed 100")
        return self


class TicketReply(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class CustomEmojiInput(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    emoji_id: str = Field(min_length=1, max_length=128)

    @field_validator("emoji_id")
    @classmethod
    def valid_emoji_id(cls, value: str) -> str:
        if not re.fullmatch(r"\d{1,128}", value):
            raise ValueError("Custom emoji ID must contain only digits")
        return value


class CampaignInput(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    message: str = Field(min_length=1, max_length=4000)
    image_url: str | None = None
    button_text: str | None = Field(default=None, max_length=64)
    button_url: str | None = None

    @field_validator("image_url")
    @classmethod
    def safe_image_url(cls, value: str | None) -> str | None:
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Image URL must use http or https")
        return value

    @field_validator("button_url")
    @classmethod
    def safe_button_url(cls, value: str | None) -> str | None:
        if value and not value.startswith(("https://", "http://", "tg://")):
            raise ValueError("Button URL must use https, http, or tg")
        return value

    @model_validator(mode="after")
    def button_pair(self):
        if bool(self.button_text) != bool(self.button_url):
            raise ValueError("Button label and link must be provided together")
        return self


class ShopSettingsInput(BaseModel):
    shop_name: str = Field(min_length=1, max_length=120)
    support_username: str | None = None
    usdt_wallet: str | None = None
    bsc_confirmations: int = Field(ge=1, le=1000)
    referrals_enabled: bool
    referral_reward_percent: Decimal = Field(ge=0, le=100)


async def get_db() -> AsyncSession:
    if engine is None:
        raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")
    async for session in get_session():
        yield session


def _serializer() -> URLSafeTimedSerializer:
    if not settings.session_secret:
        raise HTTPException(status_code=503, detail="SESSION_SECRET is not configured")
    return URLSafeTimedSerializer(settings.session_secret, salt="digital-perks-admin")


async def require_admin(request: Request) -> int:
    if not settings.admin_ids:
        raise HTTPException(status_code=503, detail="ADMIN_TELEGRAM_IDS is not configured")
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Sign in with an authorized Telegram account")
    try:
        payload = _serializer().loads(token, max_age=COOKIE_MAX_AGE)
        admin_id = int(payload["telegram_id"])
    except (BadSignature, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Administrator session expired")
    if admin_id not in settings.admin_ids:
        raise HTTPException(status_code=403, detail="Administrator access is not allowed")
    return admin_id


Admin = Annotated[int, Depends(require_admin)]
DB = Annotated[AsyncSession, Depends(get_db)]
router = APIRouter(prefix="/api")


def _money(value: Decimal | int | float | None) -> str:
    return format(Decimal(value or 0), "f")


async def _product(session: AsyncSession, row: Product) -> dict:
    category = await session.get(Category, row.category_id) if row.category_id else None
    return {
        "id": row.id,
        "category_id": row.category_id,
        "category_name": category.name if category else None,
        "name": row.name,
        "description": row.description,
        "price_usdt": _money(row.price_usdt),
        "stock": row.stock,
        "delivery_type": row.delivery_type,
        "delivery_content": row.delivery_content,
        "image_url": row.image_url,
        "custom_emoji_id": row.custom_emoji_id,
        "is_active": row.is_active,
        "is_hot": row.is_hot,
        "created_at": row.created_at,
    }


def _category(row: Category) -> dict:
    return {"id": row.id, "name": row.name, "sort_order": row.sort_order, "is_active": row.is_active}


async def _order_dict(session: AsyncSession, row: Order) -> dict:
    customer = await session.get(Customer, row.customer_id)
    product = await session.get(Product, row.product_id)
    payment = await session.scalar(
        select(Payment).where(Payment.order_id == row.id).order_by(Payment.created_at.desc()).limit(1)
    )
    return {
        "id": row.id,
        "order_code": row.order_code,
        "product_name": product.name if product else "Archived product",
        "customer_name": (customer.first_name or customer.username or str(row.customer_id)) if customer else str(row.customer_id),
        "telegram_id": row.customer_id,
        "amount_usdt": _money(row.amount_usdt),
        "payment_method": row.payment_method,
        "status": row.status,
        "delivery_status": row.delivery_status,
        "transaction_hash": payment.transaction_hash if payment else None,
        "provider_order_id": payment.provider_order_id if payment else None,
        "created_at": row.created_at,
    }


async def _setting(session: AsyncSession, key: str, default: str) -> str:
    value = await session.get(ShopSetting, key)
    return value.value if value else default


async def _emoji_lookup(session: AsyncSession) -> dict[str, str]:
    rows = (await session.scalars(select(CustomEmoji))).all()
    return {row.label: row.emoji_id for row in rows}


@router.get("/healthz")
async def healthz(db: DB):
    await db.execute(select(1))
    return {"status": "healthy"}


@router.get("/auth/me")
async def get_admin_session(request: Request):
    try:
        payload = _serializer().loads(request.cookies.get(COOKIE_NAME, ""), max_age=COOKIE_MAX_AGE)
        admin_id = int(payload["telegram_id"])
        if admin_id in settings.admin_ids:
            return {"authenticated": True, "telegram_id": admin_id, "first_name": payload.get("first_name")}
    except (BadSignature, KeyError, TypeError, ValueError, HTTPException):
        pass
    return {"authenticated": False, "telegram_id": None, "first_name": None}


@router.get("/auth/config")
async def get_admin_login_config():
    return {"bot_username": settings.telegram_bot_username or None}


@router.post("/auth/telegram")
async def login_with_telegram(body: TelegramLogin, request: Request, response: Response):
    if not settings.bot_token or not settings.admin_ids:
        raise HTTPException(status_code=503, detail="Telegram administrator login is not configured")
    if body.id not in settings.admin_ids:
        raise HTTPException(status_code=403, detail="This Telegram account is not an administrator")
    now = int(time.time())
    if body.auth_date > now + 60 or now - body.auth_date > 86_400:
        raise HTTPException(status_code=401, detail="Telegram login data has expired")
    fields = body.model_dump(exclude={"hash"}, exclude_none=True)
    check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hashlib.sha256(settings.bot_token.encode()).digest()
    expected = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, body.hash):
        raise HTTPException(status_code=401, detail="Telegram login signature is invalid")
    token = _serializer().dumps({"telegram_id": body.id, "first_name": body.first_name})
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    return {"authenticated": True, "telegram_id": body.id, "first_name": body.first_name}


@router.post("/auth/logout", status_code=204)
async def logout(response: Response, _admin: Admin):
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/dashboard")
async def dashboard(db: DB, _admin: Admin):
    revenue = await db.scalar(select(func.coalesce(func.sum(Order.amount_usdt), 0)).where(Order.status.in_(["paid", "delivered"])))
    orders_total = await db.scalar(select(func.count(Order.id)))
    pending = await db.scalar(select(func.count(Order.id)).where(Order.status == "pending"))
    customers = await db.scalar(select(func.count(Customer.telegram_id)))
    referrals = await db.scalar(select(func.count(Customer.telegram_id)).where(Customer.referrer_id.is_not(None)))
    products = await db.scalar(select(func.count(Product.id)).where(Product.is_active.is_(True)))
    recent_rows = (await db.scalars(select(Order).order_by(Order.created_at.desc()).limit(8))).all()
    recent_orders = [await _order_dict(db, row) for row in recent_rows]
    top_query = (
        select(Product.name, func.count(Order.id), func.coalesce(func.sum(Order.amount_usdt), 0))
        .join(Order, Order.product_id == Product.id)
        .where(Order.status.in_(["paid", "delivered"]))
        .group_by(Product.id, Product.name)
        .order_by(func.count(Order.id).desc())
        .limit(5)
    )
    top_products = [
        {"product_name": name, "units_sold": int(count), "revenue_usdt": _money(total)}
        for name, count, total in (await db.execute(top_query)).all()
    ]
    return {
        "revenue_usdt": _money(revenue),
        "orders_total": int(orders_total or 0),
        "orders_pending": int(pending or 0),
        "customers_total": int(customers or 0),
        "referrals_total": int(referrals or 0),
        "products_total": int(products or 0),
        "recent_orders": recent_orders,
        "top_products": top_products,
    }


@router.get("/products")
async def list_products(db: DB, _admin: Admin):
    rows = (await db.scalars(select(Product).order_by(Product.created_at.desc()))).all()
    return [await _product(db, row) for row in rows]


@router.post("/products", status_code=201)
async def create_product(body: ProductInput, db: DB, _admin: Admin):
    row = Product(**body.model_dump())
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return await _product(db, row)


@router.patch("/products/{product_id}")
async def update_product(product_id: int, body: ProductInput, db: DB, _admin: Admin):
    row = await db.get(Product, product_id)
    if not row:
        raise HTTPException(status_code=404, detail="Product not found")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    await db.commit()
    await db.refresh(row)
    return await _product(db, row)


@router.delete("/products/{product_id}", status_code=204)
async def archive_product(product_id: int, db: DB, _admin: Admin):
    row = await db.get(Product, product_id)
    if not row:
        raise HTTPException(status_code=404, detail="Product not found")
    row.is_active = False
    await db.commit()


@router.get("/categories")
async def list_categories(db: DB, _admin: Admin):
    rows = (await db.scalars(select(Category).order_by(Category.sort_order, Category.name))).all()
    return [_category(row) for row in rows]


@router.post("/categories", status_code=201)
async def create_category(body: CategoryInput, db: DB, _admin: Admin):
    row = Category(**body.model_dump())
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A category with this name already exists")
    await db.refresh(row)
    return _category(row)


@router.patch("/categories/{category_id}")
async def update_category(category_id: int, body: CategoryInput, db: DB, _admin: Admin):
    row = await db.get(Category, category_id)
    if not row:
        raise HTTPException(status_code=404, detail="Category not found")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A category with this name already exists")
    await db.refresh(row)
    return _category(row)


@router.delete("/categories/{category_id}", status_code=204)
async def archive_category(category_id: int, db: DB, _admin: Admin):
    row = await db.get(Category, category_id)
    if not row:
        raise HTTPException(status_code=404, detail="Category not found")
    row.is_active = False
    await db.commit()


@router.get("/orders")
async def list_orders(db: DB, _admin: Admin):
    rows = (await db.scalars(select(Order).order_by(Order.created_at.desc()).limit(500))).all()
    return [await _order_dict(db, row) for row in rows]


@router.post("/orders/{order_id}/mark-delivered")
async def mark_manual_order_delivered(order_id: int, db: DB, _admin: Admin):
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in {"paid", "complimentary"} or order.delivery_status != "manual":
        raise HTTPException(status_code=409, detail="Order is not awaiting manual delivery")
    order.status = "delivered"
    order.delivery_status = "sent"
    order.delivered_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(order)
    return await _order_dict(db, order)


@router.get("/customers")
async def list_customers(db: DB, _admin: Admin):
    rows = (await db.scalars(select(Customer).order_by(Customer.joined_at.desc()).limit(500))).all()
    result = []
    for row in rows:
        order_count = await db.scalar(
            select(func.count(Order.id)).where(Order.customer_id == row.telegram_id, Order.status.in_(["paid", "delivered"]))
        )
        spent = await db.scalar(
            select(func.coalesce(func.sum(Order.amount_usdt), 0)).where(Order.customer_id == row.telegram_id, Order.status.in_(["paid", "delivered"]))
        )
        referrals = await db.scalar(select(func.count(Customer.telegram_id)).where(Customer.referrer_id == row.telegram_id))
        result.append(
            {
                "telegram_id": row.telegram_id,
                "username": row.username,
                "first_name": row.first_name,
                "orders_total": int(order_count or 0),
                "spent_usdt": _money(spent),
                "referral_count": int(referrals or 0),
                "joined_at": row.joined_at,
            }
        )
    return result


@router.get("/customers/{customer_id}")
async def get_customer_profile(customer_id: int, db: DB, _admin: Admin):
    customer = await db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    orders = (
        await db.scalars(
            select(Order)
            .where(Order.customer_id == customer_id)
            .order_by(Order.created_at.desc())
            .limit(100)
        )
    ).all()
    referral_rows = (
        await db.scalars(
            select(Customer)
            .where(Customer.referrer_id == customer_id)
            .order_by(Customer.joined_at.desc())
            .limit(100)
        )
    ).all()
    referrer = await db.get(Customer, customer.referrer_id) if customer.referrer_id else None
    order_count = await db.scalar(
        select(func.count(Order.id)).where(
            Order.customer_id == customer_id,
            Order.status.in_(["paid", "delivered"]),
        )
    )
    spent = await db.scalar(
        select(func.coalesce(func.sum(Order.amount_usdt), 0)).where(
            Order.customer_id == customer_id,
            Order.status.in_(["paid", "delivered"]),
        )
    )
    referral_count = await db.scalar(
        select(func.count(Customer.telegram_id)).where(Customer.referrer_id == customer_id)
    )
    return {
        "telegram_id": customer.telegram_id,
        "username": customer.username,
        "first_name": customer.first_name,
        "joined_at": customer.joined_at,
        "orders_total": int(order_count or 0),
        "spent_usdt": _money(spent),
        "referral_count": int(referral_count or 0),
        "referral_balance_usdt": _money(customer.referral_balance),
        "referrer": {
            "telegram_id": referrer.telegram_id,
            "username": referrer.username,
            "first_name": referrer.first_name,
            "joined_at": referrer.joined_at,
        } if referrer else None,
        "referrals": [
            {
                "telegram_id": row.telegram_id,
                "username": row.username,
                "first_name": row.first_name,
                "joined_at": row.joined_at,
            }
            for row in referral_rows
        ],
        "orders": [await _order_dict(db, row) for row in orders],
    }


def _coupon(row: Coupon) -> dict:
    return {
        "id": row.id,
        "code": row.code,
        "discount_type": row.discount_type,
        "discount_value": _money(row.discount_value),
        "max_uses": row.max_uses,
        "uses": row.uses,
        "expires_at": row.expires_at,
        "is_active": row.is_active,
    }


@router.get("/coupons")
async def list_coupons(db: DB, _admin: Admin):
    return [_coupon(row) for row in (await db.scalars(select(Coupon).order_by(Coupon.created_at.desc()))).all()]


@router.post("/coupons", status_code=201)
async def create_coupon(body: CouponInput, db: DB, _admin: Admin):
    row = Coupon(**body.model_dump())
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Coupon code already exists")
    await db.refresh(row)
    return _coupon(row)


@router.patch("/coupons/{coupon_id}")
async def update_coupon(coupon_id: int, body: CouponUpdate, db: DB, _admin: Admin):
    row = await db.get(Coupon, coupon_id)
    if not row:
        raise HTTPException(status_code=404, detail="Coupon not found")
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    if row.discount_type == "percent" and row.discount_value > 100:
        raise HTTPException(status_code=422, detail="Percentage discounts cannot exceed 100")
    await db.commit()
    await db.refresh(row)
    return _coupon(row)


@router.delete("/coupons/{coupon_id}", status_code=204)
async def deactivate_coupon(coupon_id: int, db: DB, _admin: Admin):
    row = await db.get(Coupon, coupon_id)
    if not row:
        raise HTTPException(status_code=404, detail="Coupon not found")
    row.is_active = False
    await db.commit()


@router.get("/support")
async def list_support_tickets(db: DB, _admin: Admin):
    rows = (await db.scalars(select(SupportTicket).order_by(SupportTicket.updated_at.desc()).limit(300))).all()
    results = []
    for row in rows:
        customer = await db.get(Customer, row.customer_id)
        latest_customer_message = await db.scalar(
            select(TicketMessage)
            .where(TicketMessage.ticket_id == row.id, TicketMessage.is_admin.is_(False))
            .order_by(TicketMessage.created_at.desc())
            .limit(1)
        )
        latest_reply = await db.scalar(
            select(TicketMessage)
            .where(TicketMessage.ticket_id == row.id, TicketMessage.is_admin.is_(True))
            .order_by(TicketMessage.created_at.desc())
            .limit(1)
        )
        results.append(
            {
                "id": row.id,
                "telegram_id": row.customer_id,
                "customer_name": (customer.first_name or customer.username or str(row.customer_id)) if customer else str(row.customer_id),
                "message": latest_customer_message.message if latest_customer_message else "",
                "latest_reply": latest_reply.message if latest_reply else None,
                "status": row.status,
                "created_at": row.created_at,
            }
        )
    return results


@router.post("/support/{ticket_id}/reply")
async def reply_to_ticket(ticket_id: int, body: TicketReply, db: DB, _admin: Admin):
    ticket = await db.get(SupportTicket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found")
    if not settings.bot_token:
        raise HTTPException(status_code=503, detail="BOT_TOKEN is not configured")
    message = TicketMessage(ticket_id=ticket.id, sender_id=_admin, is_admin=True, message=body.message)
    db.add(message)
    ticket.status = "answered"
    await db.flush()
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                f"https://api.telegram.org/bot{settings.bot_token}/sendMessage",
                json={"chat_id": ticket.customer_id, "text": body.message},
            )
        response.raise_for_status()
        if not response.json().get("ok"):
            raise RuntimeError("Telegram did not accept the support reply")
        await db.commit()
    except Exception:
        await db.rollback()
        logger.warning("Telegram support delivery failed for ticket_id=%s", ticket_id)
        raise HTTPException(status_code=502, detail="Reply was not sent; the ticket was not changed")
    return {
        "id": ticket.id,
        "telegram_id": ticket.customer_id,
        "customer_name": str(ticket.customer_id),
        "message": body.message,
        "status": ticket.status,
        "created_at": ticket.created_at,
    }


def _custom_emoji(row: CustomEmoji) -> dict:
    return {"id": row.id, "label": row.label, "emoji_id": row.emoji_id, "created_at": row.created_at}


@router.get("/emojis")
async def list_custom_emojis(db: DB, _admin: Admin):
    rows = (await db.scalars(select(CustomEmoji).order_by(CustomEmoji.label))).all()
    return [_custom_emoji(row) for row in rows]


@router.post("/emojis", status_code=201)
async def create_custom_emoji(body: CustomEmojiInput, db: DB, _admin: Admin):
    row = CustomEmoji(label=body.label.strip(), emoji_id=body.emoji_id.strip())
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This custom emoji ID is already saved")
    await db.refresh(row)
    return _custom_emoji(row)


@router.patch("/emojis/{emoji_id}")
async def update_custom_emoji(emoji_id: int, body: CustomEmojiInput, db: DB, _admin: Admin):
    row = await db.get(CustomEmoji, emoji_id)
    if not row:
        raise HTTPException(status_code=404, detail="Custom emoji not found")
    row.label = body.label.strip()
    row.emoji_id = body.emoji_id.strip()
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This custom emoji ID is already saved")
    await db.refresh(row)
    return _custom_emoji(row)


@router.delete("/emojis/{emoji_id}", status_code=204)
async def delete_custom_emoji(emoji_id: int, db: DB, _admin: Admin):
    row = await db.get(CustomEmoji, emoji_id)
    if not row:
        raise HTTPException(status_code=404, detail="Custom emoji not found")
    await db.delete(row)
    await db.commit()


def _campaign(row: Campaign) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "message": row.message,
        "image_url": row.image_url,
        "button_text": row.button_text,
        "button_url": row.button_url,
        "status": row.status,
        "sent_count": row.sent_count,
        "failed_count": row.failed_count,
        "created_at": row.created_at,
    }


@router.get("/campaigns")
async def list_campaigns(db: DB, _admin: Admin):
    rows = (await db.scalars(select(Campaign).order_by(Campaign.created_at.desc()))).all()
    return [_campaign(row) for row in rows]


@router.post("/campaigns", status_code=201)
async def create_campaign(body: CampaignInput, db: DB, _admin: Admin):
    if body.button_url:
        if not body.button_url.startswith(("https://", "http://", "tg://")):
            raise HTTPException(status_code=422, detail="Button link must use https, http, or tg")
    row = Campaign(**body.model_dump())
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _campaign(row)


@router.post("/campaigns/{campaign_id}/send")
async def send_campaign(campaign_id: int, db: DB, _admin: Admin):
    campaign = await db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if campaign.status != "draft":
        raise HTTPException(status_code=409, detail="This campaign has already been sent or attempted")
    if not settings.bot_token:
        raise HTTPException(status_code=503, detail="BOT_TOKEN is not configured")
    customers = (await db.scalars(select(Customer).where(Customer.marketing_opt_in.is_(True), Customer.is_blocked.is_(False)))).all()
    emoji_ids = await _emoji_lookup(db)
    text, entities = render_custom_emojis(campaign.message, emoji_ids)
    if campaign.image_url and len(text) > 1024:
        raise HTTPException(status_code=422, detail="Image campaign captions must be 1024 characters or fewer")
    sent = failed = 0
    campaign.status = "sending"
    await db.commit()
    async with httpx.AsyncClient(timeout=20) as client:
        for customer in customers:
            try:
                payload: dict = {"chat_id": customer.telegram_id, "caption" if campaign.image_url else "text": text}
                if entities:
                    payload["caption_entities" if campaign.image_url else "entities"] = entities
                if campaign.image_url:
                    payload["photo"] = campaign.image_url
                if campaign.button_text and campaign.button_url:
                    payload["reply_markup"] = {
                        "inline_keyboard": [[{"text": campaign.button_text, "url": campaign.button_url}]]
                    }
                method = "sendPhoto" if campaign.image_url else "sendMessage"
                result = await client.post(
                    f"https://api.telegram.org/bot{settings.bot_token}/{method}", json=payload
                )
                result.raise_for_status()
                if not result.json().get("ok"):
                    raise RuntimeError("Telegram rejected the campaign message")
                db.add(CampaignDelivery(campaign_id=campaign.id, customer_id=customer.telegram_id, status="sent"))
                sent += 1
            except Exception:
                db.add(
                    CampaignDelivery(
                        campaign_id=campaign.id,
                        customer_id=customer.telegram_id,
                        status="failed",
                        error="Telegram delivery failed",
                    )
                )
                failed += 1
            await db.commit()
            await asyncio.sleep(0.04)
    campaign.sent_count += sent
    campaign.failed_count += failed
    campaign.status = "sent" if not failed else ("partial" if sent else "failed")
    await db.commit()
    return {"sent": sent, "failed": failed}


async def _payment(session: AsyncSession, row: Payment) -> dict:
    order = await session.get(Order, row.order_id)
    return {
        "id": row.id,
        "order_code": order.order_code if order else "Unknown order",
        "telegram_id": order.customer_id if order else 0,
        "method": row.method,
        "amount": _money(row.amount),
        "status": row.status,
        "transaction_hash": row.transaction_hash,
        "provider_order_id": row.provider_order_id,
        "confirmations": row.confirmations,
        "details": None,
        "created_at": row.created_at,
    }


@router.get("/payments")
async def list_payments(db: DB, _admin: Admin):
    rows = (
        await db.scalars(select(Payment).order_by(Payment.created_at.desc()).limit(500))
    ).all()
    payment_hashes = {row.transaction_hash.lower() for row in rows if row.transaction_hash}
    output = [await _payment(db, row) for row in rows]
    attempts = (
        await db.scalars(
            select(PaymentVerificationLog)
            .where(PaymentVerificationLog.transaction_hash.is_not(None))
            .order_by(PaymentVerificationLog.created_at.desc())
            .limit(500)
        )
    ).all()
    for attempt in attempts:
        transaction_hash = attempt.transaction_hash or ""
        if transaction_hash.lower() in payment_hashes:
            continue
        order = await db.get(Order, attempt.order_id)
        details = attempt.details or {}
        output.append(
            {
                "id": -attempt.id,
                "order_code": order.order_code if order else "Unknown order",
                "telegram_id": order.customer_id if order else 0,
                "method": attempt.method,
                "amount": str(details.get("amount") or "0"),
                "status": attempt.outcome,
                "transaction_hash": transaction_hash or None,
                "provider_order_id": None,
                "confirmations": int(details.get("confirmations") or 0),
                "details": details.get("reason"),
                "created_at": attempt.created_at,
            }
        )
    output.sort(key=lambda row: row["created_at"], reverse=True)
    return output[:500]


@router.get("/settings")
async def get_shop_settings(db: DB, _admin: Admin):
    return {
        "shop_name": await _setting(db, "shop_name", settings.shop_name),
        "support_username": await _setting(db, "support_username", settings.support_username) or None,
        "usdt_wallet": await _setting(db, "usdt_wallet", settings.usdt_bep20_wallet) or None,
        "bsc_confirmations": int(await _setting(db, "bsc_confirmations", str(settings.bsc_confirmations))),
        "referrals_enabled": (await _setting(db, "referrals_enabled", "true")).lower() == "true",
        "referral_reward_percent": await _setting(db, "referral_reward_percent", "5"),
        "binance_pay_enabled": BinancePay(settings).configured and bool(settings.binance_pay_webhook_url),
    }


@router.patch("/settings")
async def update_shop_settings(body: ShopSettingsInput, db: DB, _admin: Admin):
    if body.usdt_wallet and not re.fullmatch(r"0x[0-9a-fA-F]{40}", body.usdt_wallet):
        raise HTTPException(status_code=422, detail="USDT wallet must be a BSC address")
    values = body.model_dump()
    for key, value in values.items():
        row = await db.get(ShopSetting, key)
        serialized = str(value) if value is not None else ""
        if row:
            row.value = serialized
        else:
            db.add(ShopSetting(key=key, value=serialized))
    await db.commit()
    return await get_shop_settings(db, _admin)


async def _confirm_binance_order(merchant_trade_no: str, db: AsyncSession) -> None:
    if not merchant_trade_no.startswith("DP"):
        logger.warning("Ignoring malformed Binance Pay merchant trade number")
        return
    try:
        order_id = int(merchant_trade_no[2:])
    except ValueError:
        logger.warning("Ignoring malformed Binance Pay merchant trade number")
        return
    try:
        details = await BinancePay(settings).query_order(merchant_trade_no)
    except Exception:
        logger.warning("Binance Pay verification unavailable for trade number ending %s", order_id)
        return
    if details.get("status") != "PAID" or details.get("currency") != "USDT":
        return
    try:
        paid_amount = Decimal(str(details.get("orderAmount")))
    except InvalidOperation:
        return
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order_id, Payment.method == "binance_pay").with_for_update()
    )
    if not order or not payment or order.status != "pending":
        return
    if paid_amount != order.amount_usdt:
        logger.error("Binance Pay amount mismatch for order_id=%s", order_id)
        payment.status = "rejected"
        db.add(
            PaymentVerificationLog(
                order_id=order.id,
                method=payment.method,
                outcome="rejected",
                details={"reason": "Binance Pay amount mismatch"},
            )
        )
        await db.commit()
        return
    from digital_perks.commerce import settle_verified_payment

    await settle_verified_payment(db, order.id, payment.id, paid_amount)
    await db.commit()


@router.post("/payments/binance/webhook")
async def binance_pay_webhook(request: Request, db: DB):
    body = await request.body()
    timestamp = request.headers.get("BinancePay-Timestamp", "")
    nonce = request.headers.get("BinancePay-Nonce", "")
    new_signature = request.headers.get("BinancePay-Signature-New", "")
    new_serial = request.headers.get("BinancePay-Certificate-SN-New", "")
    signature = new_signature or request.headers.get("BinancePay-Signature", "")
    serial = new_serial or request.headers.get("BinancePay-Certificate-SN", "")
    adapter = BinancePay(settings)
    if (
        len(nonce) != 32
        or not signature
        or not serial
        or not valid_webhook_timestamp(timestamp)
        or not await adapter.verify_webhook(
            body,
            timestamp,
            nonce,
            signature,
            serial,
            new_signature=bool(new_signature and new_serial),
        )
    ):
        raise HTTPException(status_code=401, detail="Invalid Binance Pay notification signature")
    try:
        payload = json.loads(body)
        trade_no = payload["data"]["merchantTradeNo"]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="Malformed Binance Pay notification")
    await _confirm_binance_order(str(trade_no), db)
    return {"returnCode": "SUCCESS", "returnMessage": None}


app = FastAPI(title="Digital Perks API", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router, prefix="/digital-perks-api")


@app.get("/healthz")
async def root_healthz():
    if engine is None:
        raise HTTPException(status_code=503, detail="DATABASE_URL is not configured")
    from sqlalchemy import text

    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "healthy"}


@app.get("/")
async def root():
    return RedirectResponse("/digital-perks/")


from pathlib import Path

STATIC_DIR = Path("artifacts/digital-perks/dist/public").resolve()


@app.get("/digital-perks", include_in_schema=False)
@app.get("/digital-perks/{asset_path:path}", include_in_schema=False)
async def serve_dashboard(asset_path: str = ""):
    index = STATIC_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=503, detail="Admin dashboard has not been built")
    requested = (STATIC_DIR / asset_path).resolve()
    if STATIC_DIR in requested.parents and requested.is_file():
        return FileResponse(requested)
    return FileResponse(index)
