import asyncio
import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, MessageEntity
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from digital_perks.commerce import deliver_order, settle_verified_payment
from digital_perks.config import get_settings
from digital_perks.database import SessionLocal, engine
from digital_perks.models import (
    Campaign,
    Category,
    Coupon,
    CouponRedemption,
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
from digital_perks.payment_monitor import payment_monitor
from digital_perks.payments.binance_pay import BinancePay
from digital_perks.payments.bsc import BscVerifier
from digital_perks.telegram_format import render_custom_emojis

logging.basicConfig(level=get_settings().log_level.upper())
logger = logging.getLogger("digital_perks.bot")
settings = get_settings()
router = Router()


class CheckoutState(StatesGroup):
    waiting_for_coupon = State()
    waiting_for_hash = State()
    waiting_for_support = State()


def main_menu() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="Shop", callback_data="menu:shop"),
            InlineKeyboardButton(text="Categories", callback_data="menu:categories"),
        ],
        [
            InlineKeyboardButton(text="Hot Deals", callback_data="menu:hot"),
            InlineKeyboardButton(text="Orders", callback_data="menu:orders"),
        ],
        [
            InlineKeyboardButton(text="Profile", callback_data="menu:profile"),
            InlineKeyboardButton(text="Referral", callback_data="menu:referral"),
        ],
        [
            InlineKeyboardButton(text="Statistics", callback_data="menu:stats"),
            InlineKeyboardButton(text="Support", callback_data="menu:support"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _setting(session, key: str, default: str) -> str:
    row = await session.get(ShopSetting, key)
    return row.value if row else default


async def _emoji_ids(session) -> dict[str, str]:
    rows = (await session.scalars(select(CustomEmoji))).all()
    return {row.label: row.emoji_id for row in rows}


async def _send_formatted(message: Message, text: str, emoji_ids: dict[str, str], **kwargs) -> None:
    rendered, entity_data = render_custom_emojis(text, emoji_ids)
    entities = [MessageEntity(**entity) for entity in entity_data]
    await message.answer(rendered, entities=entities or None, **kwargs)


async def ensure_customer(user, start_param: str | None = None) -> Customer:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL is required to run the bot")
    async with SessionLocal() as session:
        customer = await session.get(Customer, user.id)
        if customer:
            customer.username = user.username
            customer.first_name = user.first_name or ""
            await session.commit()
            await session.refresh(customer)
            return customer
        referrer = None
        if start_param:
            referrer = await session.scalar(
                select(Customer).where(Customer.referral_code == start_param.strip())
            )
            if referrer and referrer.telegram_id == user.id:
                referrer = None
        customer = Customer(
            telegram_id=user.id,
            username=user.username,
            first_name=user.first_name or "",
            referral_code=secrets.token_urlsafe(8),
            referrer_id=referrer.telegram_id if referrer else None,
        )
        session.add(customer)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            customer = await session.get(Customer, user.id)
            if customer:
                return customer
            raise
        await session.refresh(customer)
        return customer


@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    args = (message.text or "").split(maxsplit=1)
    start_param = args[1] if len(args) > 1 else None
    await ensure_customer(message.from_user, start_param)
    async with SessionLocal() as session:
        shop_name = await _setting(session, "shop_name", settings.shop_name)
    await message.answer(f"Welcome to {shop_name}. Choose an option:", reply_markup=main_menu())


@router.message(Command("menu"))
async def menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Choose an option:", reply_markup=main_menu())


@router.message(Command("subscribe"))
async def subscribe(message: Message):
    customer = await ensure_customer(message.from_user)
    async with SessionLocal() as session:
        row = await session.get(Customer, customer.telegram_id)
        row.marketing_opt_in = True
        await session.commit()
    await message.answer("You are subscribed to shop updates. Use /unsubscribe at any time.")


@router.message(Command("unsubscribe"))
async def unsubscribe(message: Message):
    customer = await ensure_customer(message.from_user)
    async with SessionLocal() as session:
        row = await session.get(Customer, customer.telegram_id)
        row.marketing_opt_in = False
        await session.commit()
    await message.answer("Shop updates have been turned off.")


@router.callback_query(F.data.startswith("menu:"))
async def menu_action(callback: CallbackQuery, state: FSMContext, bot: Bot):
    await callback.answer()
    await state.clear()
    action = callback.data.split(":", 1)[1]
    if action == "shop":
        await show_products(callback.message, query=None)
    elif action == "hot":
        await show_products(callback.message, hot=True)
    elif action == "categories":
        await show_categories(callback.message)
    elif action == "orders":
        await show_orders(callback.from_user.id, callback.message)
    elif action == "profile":
        await show_profile(callback.from_user.id, callback.message)
    elif action == "referral":
        await show_referral(callback.from_user.id, callback.message, bot)
    elif action == "stats":
        await show_stats(callback.message)
    elif action == "support":
        await state.set_state(CheckoutState.waiting_for_support)
        async with SessionLocal() as session:
            support = await _setting(session, "support_username", settings.support_username)
        direct_contact = f"\nDirect support: @{support.lstrip('@')}" if support else ""
        await callback.message.answer(
            "Send your support message. A ticket will be opened for this account." + direct_contact
        )


async def show_products(message: Message, query=None, *, hot: bool = False, category_id: int | None = None):
    async with SessionLocal() as session:
        statement = select(Product).where(Product.is_active.is_(True), Product.stock > 0)
        if hot:
            statement = statement.where(Product.is_hot.is_(True))
        if category_id is not None:
            statement = statement.where(Product.category_id == category_id)
        products = (await session.scalars(statement.order_by(Product.created_at.desc()).limit(50))).all()
    if not products:
        await message.answer("There are no available products in this section yet.", reply_markup=main_menu())
        return
    for product in products:
        title = f"⭐ {product.name} — {product.price_usdt} USDT"
        title_entities = (
            [MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=product.custom_emoji_id)]
            if product.custom_emoji_id
            else None
        )
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="View product", callback_data=f"product:{product.id}")]]
        )
        if product.image_url:
            await message.answer_photo(product.image_url, caption=title, caption_entities=title_entities, reply_markup=keyboard)
        else:
            await message.answer(title, entities=title_entities, reply_markup=keyboard)


async def show_categories(message: Message):
    async with SessionLocal() as session:
        categories = (
            await session.scalars(
                select(Category).where(Category.is_active.is_(True)).order_by(Category.sort_order, Category.name)
            )
        ).all()
    if not categories:
        await message.answer("Categories are not available yet.", reply_markup=main_menu())
        return
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=category.name, callback_data=f"category:{category.id}")]
            for category in categories
        ]
    )
    await message.answer("Browse a category:", reply_markup=keyboard)


@router.callback_query(F.data.startswith("category:"))
async def category_action(callback: CallbackQuery):
    await callback.answer()
    category_id = int(callback.data.split(":", 1)[1])
    await show_products(callback.message, category_id=category_id)


@router.callback_query(F.data.startswith("product:"))
async def product_detail(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    product_id = int(callback.data.split(":", 1)[1])
    async with SessionLocal() as session:
        product = await session.get(Product, product_id)
        emoji_ids = await _emoji_ids(session)
        available = bool(product and product.is_active and product.stock > 0)
        if not product or not available:
            await callback.message.answer("This product is currently unavailable.")
            return
        text = f"⭐ {product.name}\n\n{product.description}\n\nPrice: {product.price_usdt} USDT\nAvailable: {product.stock}"
        rendered, entity_data = render_custom_emojis(text, emoji_ids)
        entities = [MessageEntity(**entity) for entity in entity_data]
        if product.custom_emoji_id:
            entities.insert(
                0,
                MessageEntity(type="custom_emoji", offset=0, length=1, custom_emoji_id=product.custom_emoji_id),
            )
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Continue to payment", callback_data=f"buy:{product.id}")],
                [InlineKeyboardButton(text="Back to shop", callback_data="menu:shop")],
            ]
        )
        if product.image_url:
            await callback.message.answer_photo(
                product.image_url, caption=rendered, caption_entities=entities or None, reply_markup=keyboard
            )
        else:
            await callback.message.answer(rendered, entities=entities or None, reply_markup=keyboard)


@router.callback_query(F.data.startswith("buy:"))
async def choose_payment(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    product_id = int(callback.data.split(":", 1)[1])
    await state.update_data(product_id=product_id, coupon_id=None)
    async with SessionLocal() as session:
        wallet = await _setting(session, "usdt_wallet", settings.usdt_bep20_wallet)
    options = []
    payment_methods = 0
    if wallet:
        options.append([InlineKeyboardButton(text="USDT BEP20", callback_data=f"checkout:usdt:{product_id}")])
        payment_methods += 1
    if BinancePay(settings).configured and settings.binance_pay_webhook_url:
        options.append([InlineKeyboardButton(text="Binance Pay", callback_data=f"checkout:binance:{product_id}")])
        payment_methods += 1
    options.append([InlineKeyboardButton(text="Apply coupon", callback_data=f"applycoupon:{product_id}")])
    options.append([InlineKeyboardButton(text="Cancel", callback_data="menu:shop")])
    if payment_methods == 0:
        await callback.message.answer(
            "Direct payments are not configured. You can still apply a coupon that covers the full order.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=options),
        )
        return
    await callback.message.answer(
        "Choose a payment method. Payments are confirmed against the provider before delivery.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=options),
    )


@router.callback_query(F.data.startswith("applycoupon:"))
async def prompt_coupon(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    product_id = int(callback.data.split(":", 1)[1])
    await state.update_data(product_id=product_id)
    await state.set_state(CheckoutState.waiting_for_coupon)
    await callback.message.answer("Enter your coupon code, or send /cancel to continue without one.")


@router.message(Command("cancel"))
async def cancel_action(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Checkout was cancelled.", reply_markup=main_menu())


@router.message(CheckoutState.waiting_for_coupon, F.text)
async def apply_coupon(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    product_id = data.get("product_id")
    code = (message.text or "").strip().upper()
    async with SessionLocal() as session:
        product = await session.get(Product, product_id)
        coupon = await session.scalar(
            select(Coupon).where(Coupon.code == code, Coupon.is_active.is_(True))
        )
        if not product or not coupon:
            await message.answer("That coupon could not be applied. Send another code or /cancel.")
            return
        if coupon.expires_at and coupon.expires_at < datetime.now(timezone.utc):
            await message.answer("That coupon has expired. Send another code or /cancel.")
            return
        if coupon.max_uses is not None and coupon.uses >= coupon.max_uses:
            await message.answer("That coupon has reached its use limit.")
            return
        used = await session.scalar(
            select(CouponRedemption.id).where(
                CouponRedemption.coupon_id == coupon.id,
                CouponRedemption.customer_id == message.from_user.id,
            )
        )
        if used:
            await message.answer("This account has already used that coupon.")
            return
        discount = (
            product.price_usdt * coupon.discount_value / Decimal("100")
            if coupon.discount_type == "percent"
            else coupon.discount_value
        )
        total = (product.price_usdt - discount).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
        if total < 0:
            await message.answer("That coupon exceeds the product price. Send another code or /cancel.")
            return
        if total == 0:
            try:
                order = await _make_order(session, message.from_user.id, product, coupon.id, "coupon")
                await session.commit()
                await session.refresh(order)
            except (ValueError, IntegrityError) as exc:
                await session.rollback()
                await message.answer(str(exc) if isinstance(exc, ValueError) else "Could not reserve the coupon.")
                return
            await state.clear()
            if order.delivery_status == "manual":
                await message.answer(
                    f"Your coupon covered order {order.order_code}. No payment was created. Contact support for manual delivery.",
                    reply_markup=main_menu(),
                )
            else:
                delivered = await deliver_order(bot, order.id)
                message_text = (
                    f"Your coupon covered order {order.order_code}. "
                    + ("The digital product has been sent." if delivered else "Delivery is being prepared; check Orders for updates.")
                )
                await message.answer(message_text, reply_markup=main_menu())
            return
        wallet = await _setting(session, "usdt_wallet", settings.usdt_bep20_wallet)
    await state.update_data(coupon_id=coupon.id)
    await state.set_state(None)
    payment_rows = []
    if wallet:
        payment_rows.append([InlineKeyboardButton(text="USDT BEP20", callback_data=f"checkout:usdt:{product_id}")])
    if BinancePay(settings).configured and settings.binance_pay_webhook_url:
        payment_rows.append([InlineKeyboardButton(text="Binance Pay", callback_data=f"checkout:binance:{product_id}")])
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            *payment_rows,
            [InlineKeyboardButton(text="Change coupon", callback_data=f"applycoupon:{product_id}")],
            [InlineKeyboardButton(text="Cancel", callback_data="menu:shop")],
        ]
    )
    suffix = "" if payment_rows else " Payments are not configured; contact the shop owner to complete this order."
    await message.answer(f"Coupon applied. Discounted total: {total} USDT.{suffix}", reply_markup=keyboard)


async def _make_order(
    session,
    customer_id: int,
    product: Product,
    coupon_id: int | None,
    method: str,
    payment_wallet: str | None = None,
) -> Order:
    locked_product = await session.scalar(select(Product).where(Product.id == product.id).with_for_update())
    if not locked_product or not locked_product.is_active or locked_product.stock < 1:
        raise ValueError("This product just sold out.")
    amount = locked_product.price_usdt
    coupon = None
    if coupon_id:
        coupon = await session.scalar(select(Coupon).where(Coupon.id == coupon_id).with_for_update())
        if not coupon or not coupon.is_active:
            raise ValueError("This coupon is no longer available.")
        now = datetime.now(timezone.utc)
        if coupon.expires_at and coupon.expires_at < now:
            raise ValueError("This coupon has expired.")
        if coupon.max_uses is not None:
            reserved = await session.scalar(
                select(func.count(CouponRedemption.id)).where(CouponRedemption.coupon_id == coupon.id)
            )
            if int(reserved or 0) >= coupon.max_uses:
                raise ValueError("This coupon has reached its use limit.")
        already_used = await session.scalar(
            select(CouponRedemption.id).where(
                CouponRedemption.coupon_id == coupon.id,
                CouponRedemption.customer_id == customer_id,
            )
        )
        if already_used:
            raise ValueError("This account has already used this coupon.")
        discount = (
            amount * coupon.discount_value / Decimal("100")
            if coupon.discount_type == "percent"
            else coupon.discount_value
        )
        amount = (amount - discount).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    if amount < 0:
        raise ValueError("Discounted total cannot be negative.")
    now = datetime.now(timezone.utc)
    locked_product.stock -= 1
    order = Order(
        order_code=f"DP-{secrets.token_hex(4).upper()}",
        customer_id=customer_id,
        product_id=locked_product.id,
        coupon_id=coupon.id if coupon else None,
        amount_usdt=amount,
        payment_wallet=payment_wallet if amount > 0 and method == "usdt_bep20" else None,
        payment_method="coupon" if amount == 0 else method,
        status="complimentary" if amount == 0 else "pending",
        delivery_status="manual" if amount == 0 and locked_product.delivery_type == "manual" else "pending",
        paid_at=None,
        expires_at=now + timedelta(minutes=30) if amount > 0 else None,
    )
    session.add(order)
    await session.flush()
    if coupon:
        if amount == 0:
            coupon.uses += 1
        session.add(
            CouponRedemption(
                coupon_id=coupon.id, customer_id=customer_id, order_id=order.id
            )
        )
    return order


@router.callback_query(F.data.startswith("checkout:"))
async def checkout(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    _, method, product_id_raw = callback.data.split(":")
    product_id = int(product_id_raw)
    data = await state.get_data()
    coupon_id = data.get("coupon_id")
    customer = await ensure_customer(callback.from_user)

    async with SessionLocal() as session:
        wallet = await _setting(session, "usdt_wallet", settings.usdt_bep20_wallet)
        shop_name = await _setting(session, "shop_name", settings.shop_name)
        if method == "usdt" and not wallet:
            await callback.message.answer("USDT BEP20 payments are not configured.")
            return
        if method == "binance" and not (
            BinancePay(settings).configured and settings.binance_pay_webhook_url
        ):
            await callback.message.answer("Binance Pay is not configured.")
            return
        product = await session.get(Product, product_id)
        if not product:
            await callback.message.answer("Product not found.")
            return
        try:
            order = await _make_order(
                session,
                customer.telegram_id,
                product,
                coupon_id,
                "binance_pay" if method == "binance" else "usdt_bep20",
                payment_wallet=wallet if method == "usdt" else None,
            )
            await session.commit()
            await session.refresh(order)
        except (ValueError, IntegrityError) as exc:
            await session.rollback()
            await callback.message.answer(str(exc) if isinstance(exc, ValueError) else "Could not reserve the coupon.")
            return

    if method == "usdt":
        await state.set_state(CheckoutState.waiting_for_hash)
        await state.update_data(order_id=order.id)
        await callback.message.answer(
            f"Order {order.order_code}\nPay exactly {order.amount_usdt} USDT on BNB Smart Chain (BEP20) to:\n{wallet}\n\n"
            "Then send the transaction hash here. The bot checks the token contract, wallet, amount, chain and confirmation count before delivery. "
            "This order expires in 30 minutes."
        )
        return

    trade_no = f"DP{order.id}"
    try:
        checkout_data = await BinancePay(settings).create_order(
            trade_no, format(order.amount_usdt, "f"), f"{shop_name} order {order.order_code}"
        )
        async with SessionLocal() as session:
            session.add(
                Payment(
                    order_id=order.id,
                    method="binance_pay",
                    amount=order.amount_usdt,
                    status="pending",
                    provider_order_id=trade_no,
                )
            )
            await session.commit()
        await state.clear()
        await callback.message.answer(
            f"Order {order.order_code}\nComplete the USDT payment using Binance Pay. Delivery starts only after Binance confirms the exact amount.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Open Binance Pay checkout", url=checkout_data["checkoutUrl"])]
                ]
            ),
        )
    except Exception:
        logger.warning("Binance Pay order creation failed for order_id=%s", order.id)
        async with SessionLocal() as session:
            failed_order = await session.get(Order, order.id)
            if failed_order and failed_order.status == "pending":
                failed_order.status = "cancelled"
                product_row = await session.scalar(
                    select(Product).where(Product.id == failed_order.product_id).with_for_update()
                )
                if product_row:
                    product_row.stock += 1
                if failed_order.coupon_id:
                    redemption = await session.scalar(
                        select(CouponRedemption).where(CouponRedemption.order_id == failed_order.id)
                    )
                    if redemption:
                        await session.delete(redemption)
                await session.commit()
        await callback.message.answer("Binance Pay is temporarily unavailable. No payment was confirmed. Try USDT BEP20 or contact support.")


@router.message(CheckoutState.waiting_for_hash, F.text)
async def verify_usdt_hash(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    order_id = data.get("order_id")
    tx_hash = (message.text or "").strip().lower()
    async with SessionLocal() as session:
        order = await session.get(Order, order_id)
        if not order or order.customer_id != message.from_user.id or order.status != "pending":
            await state.clear()
            await message.answer("This pending order is no longer available.")
            return
        if order.expires_at and order.expires_at < datetime.now(timezone.utc):
            await message.answer("This order has expired. Start checkout again before making a payment.")
            return
        existing = await session.scalar(
            select(Payment).where(func.lower(Payment.transaction_hash) == tx_hash).with_for_update()
        )
        if existing and existing.order_id != order.id:
            await message.answer("That transaction hash has already been used for an order.")
            return
        wallet = order.payment_wallet or await _setting(session, "usdt_wallet", settings.usdt_bep20_wallet)
        required = int(await _setting(session, "bsc_confirmations", str(settings.bsc_confirmations)))
        verifier = BscVerifier(
            settings.bsc_rpc_url, settings.usdt_bep20_contract, wallet, required
        )
        try:
            result = await verifier.verify(tx_hash, order.amount_usdt)
        except Exception:
            logger.warning("BSC RPC verification failed for order_id=%s", order.id)
            await message.answer("The BNB Smart Chain node could not be reached. No payment was accepted. Please retry shortly.")
            return
        prior_log = await session.scalar(
            select(PaymentVerificationLog)
            .where(
                PaymentVerificationLog.order_id == order.id,
                PaymentVerificationLog.transaction_hash == tx_hash[:100],
                PaymentVerificationLog.method == "usdt_bep20",
            )
            .order_by(PaymentVerificationLog.created_at.desc())
        )
        if result.status in {"rejected", "unavailable"}:
            if prior_log:
                prior_log.outcome = result.status
                prior_log.details = {"reason": result.reason, "confirmations": result.confirmations}
            else:
                session.add(PaymentVerificationLog(
                    order_id=order.id,
                    transaction_hash=tx_hash[:100],
                    method="usdt_bep20",
                    outcome=result.status,
                    details={"reason": result.reason, "confirmations": result.confirmations},
                ))
            await session.commit()
            await message.answer(f"Payment not confirmed: {result.reason}. Send a valid transaction hash to retry.")
            return

        if not existing:
            existing = Payment(
                order_id=order.id,
                method="usdt_bep20",
                amount=result.observed_amount or Decimal("0"),
                transaction_hash=tx_hash,
            )
            session.add(existing)
        existing.amount = result.observed_amount or Decimal("0")
        existing.status = result.status
        existing.confirmations = result.confirmations
        if prior_log:
            prior_log.outcome = result.status
            prior_log.details = {"confirmations": result.confirmations, "amount": str(result.observed_amount), "reason": result.reason}
        else:
            session.add(PaymentVerificationLog(
                order_id=order.id,
                transaction_hash=tx_hash,
                method="usdt_bep20",
                outcome=result.status,
                details={"confirmations": result.confirmations, "amount": str(result.observed_amount), "reason": result.reason},
            ))
        if result.status == "confirming":
            order.expires_at = datetime.now(timezone.utc) + timedelta(hours=6)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            await message.answer("That transaction hash has already been used for an order.")
            return
        if result.status == "confirmed" and result.observed_amount == order.amount_usdt:
            await settle_verified_payment(
                session, order.id, existing.id, result.observed_amount, result.confirmations
            )
        await session.commit()
        is_confirmed = result.status == "confirmed" and result.observed_amount == order.amount_usdt
        order_code = order.order_code
        count = result.confirmations
    await state.clear()
    if is_confirmed:
        delivered = await deliver_order(bot, order_id)
        text = f"Payment confirmed for {order_code}."
        if delivered:
            text += " Your digital product has been sent."
        else:
            text += " Delivery is being prepared; check Orders for the latest status."
        await message.answer(text, reply_markup=main_menu())
    else:
        await message.answer(
            f"Transfer found with {count} confirmations. The bot will keep checking and deliver after {required} confirmations.",
            reply_markup=main_menu(),
        )


async def show_orders(user_id: int, message: Message):
    async with SessionLocal() as session:
        rows = (
            await session.scalars(
                select(Order).where(Order.customer_id == user_id).order_by(Order.created_at.desc()).limit(20)
            )
        ).all()
        products = {row.id: await session.get(Product, row.product_id) for row in rows}
    if not rows:
        await message.answer("You do not have any orders yet.", reply_markup=main_menu())
        return
    lines = []
    for order in rows:
        product = products.get(order.id)
        lines.append(
            f"{order.order_code} — {product.name if product else 'Product'} — {order.amount_usdt} USDT — {order.status}"
        )
    await message.answer("\n".join(lines), reply_markup=main_menu())


async def show_profile(user_id: int, message: Message):
    async with SessionLocal() as session:
        customer = await session.get(Customer, user_id)
        count = await session.scalar(
            select(func.count(Order.id)).where(Order.customer_id == user_id, Order.status.in_(["paid", "delivered"]))
        )
        spent = await session.scalar(
            select(func.coalesce(func.sum(Order.amount_usdt), 0)).where(
                Order.customer_id == user_id, Order.status.in_(["paid", "delivered"])
            )
        )
    await message.answer(
        f"Profile\nName: {customer.first_name or 'Customer'}\nTelegram ID: {user_id}\nCompleted orders: {count or 0}\n"
        f"Total spent: {spent or 0} USDT\nReferral balance: {customer.referral_balance} USDT",
        reply_markup=main_menu(),
    )


async def show_referral(user_id: int, message: Message, bot: Bot):
    async with SessionLocal() as session:
        customer = await session.get(Customer, user_id)
        count = await session.scalar(select(func.count(Customer.telegram_id)).where(Customer.referrer_id == user_id))
        enabled = (await _setting(session, "referrals_enabled", "true")).lower() == "true"
        reward = await _setting(session, "referral_reward_percent", "5")
    if not enabled:
        await message.answer("Referrals are currently disabled.", reply_markup=main_menu())
        return
    bot_user = await bot.get_me()
    link = f"https://t.me/{bot_user.username}?start={customer.referral_code}"
    await message.answer(
        f"Your referral link:\n{link}\n\nInvited customers: {count or 0}\nReward rate: {reward}% of eligible completed purchases\n"
        f"Referral balance: {customer.referral_balance} USDT",
        reply_markup=main_menu(),
    )


async def show_stats(message: Message):
    async with SessionLocal() as session:
        order_count = await session.scalar(select(func.count(Order.id)).where(Order.status.in_(["paid", "delivered"])))
        customer_count = await session.scalar(select(func.count(Customer.telegram_id)))
        revenue = await session.scalar(
            select(func.coalesce(func.sum(Order.amount_usdt), 0)).where(Order.status.in_(["paid", "delivered"]))
        )
    await message.answer(
        f"Shop statistics\nCompleted orders: {order_count or 0}\nCustomers: {customer_count or 0}\nVerified revenue: {revenue or 0} USDT",
        reply_markup=main_menu(),
    )


@router.message(CheckoutState.waiting_for_support, F.text)
async def create_support_ticket(message: Message, state: FSMContext, bot: Bot):
    customer = await ensure_customer(message.from_user)
    async with SessionLocal() as session:
        ticket = SupportTicket(customer_id=customer.telegram_id, status="open")
        session.add(ticket)
        await session.flush()
        session.add(
            TicketMessage(
                ticket_id=ticket.id,
                sender_id=customer.telegram_id,
                is_admin=False,
                message=(message.text or "")[:4000],
            )
        )
        await session.commit()
        ticket_id = ticket.id
    await state.clear()
    await message.answer(f"Support ticket #{ticket_id} has been opened. We will reply here.", reply_markup=main_menu())
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(admin_id, f"New support ticket #{ticket_id} from {customer.telegram_id}. Open the admin dashboard to reply.")
        except Exception:
            logger.warning("Could not notify administrator about a support ticket")


@router.message(Command("admin"))
async def admin_command(message: Message):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("Administrator access is not allowed.")
        return
    async with SessionLocal() as session:
        pending = await session.scalar(select(func.count(Order.id)).where(Order.status == "pending"))
        orders = await session.scalar(select(func.count(Order.id)))
        customers = await session.scalar(select(func.count(Customer.telegram_id)))
    await message.answer(
        f"Admin overview\nOrders: {orders or 0}\nPending payment: {pending or 0}\nCustomers: {customers or 0}\n"
        "Manage products, payments, support and campaigns from the secure admin dashboard."
    )


@router.message(Command("stock"))
async def admin_stock(message: Message):
    if message.from_user.id not in settings.admin_ids:
        await message.answer("Administrator access is not allowed.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        await message.answer("Usage: /stock PRODUCT_ID QUANTITY")
        return
    async with SessionLocal() as session:
        product = await session.get(Product, int(parts[1]))
        if not product:
            await message.answer("Product not found.")
            return
        product.stock = int(parts[2])
        await session.commit()
    await message.answer(f"Stock updated for product {product.id}.")


@router.message(CheckoutState.waiting_for_hash)
async def invalid_hash_input(message: Message):
    await message.answer("Send the BNB Smart Chain transaction hash as text, or /cancel to stop.")


@router.message(CheckoutState.waiting_for_support)
async def invalid_support_input(message: Message):
    await message.answer("Send your support request as text, or /cancel to stop.")


async def main():
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is required to start the Telegram worker")
    if not settings.admin_ids:
        raise RuntimeError("Set at least one ADMIN_TELEGRAM_IDS value before starting the bot")
    if SessionLocal is None or engine is None:
        raise RuntimeError("DATABASE_URL is required to start the Telegram worker")
    bot = Bot(settings.bot_token)
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(router)
    monitor_task = asyncio.create_task(payment_monitor(bot))
    try:
        await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
    finally:
        monitor_task.cancel()
        await asyncio.gather(monitor_task, return_exceptions=True)
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
