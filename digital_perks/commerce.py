import logging
from datetime import datetime, timezone
from decimal import Decimal

from aiogram import Bot
from aiogram.types import MessageEntity
from sqlalchemy import select, update

from digital_perks.config import get_settings
from digital_perks.database import SessionLocal
from digital_perks.models import (
    Customer,
    Coupon,
    CouponRedemption,
    CustomEmoji,
    Order,
    Payment,
    PaymentVerificationLog,
    Product,
    ShopSetting,
)
from digital_perks.telegram_format import render_custom_emojis

logger = logging.getLogger("digital_perks.commerce")


async def settle_verified_payment(
    session,
    order_id: int,
    payment_id: int,
    amount: Decimal,
    confirmations: int = 0,
) -> bool:
    """Move an order to paid only after an adapter independently verifies it."""
    order = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
    payment = await session.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not order or not payment or order.status != "pending":
        return False
    if amount != order.amount_usdt:
        payment.status = "rejected"
        return False

    product = await session.scalar(select(Product).where(Product.id == order.product_id).with_for_update())
    if not product:
        payment.status = "confirmed"
        payment.confirmations = confirmations
        order.status = "paid"
        order.paid_at = datetime.now(timezone.utc)
        order.delivery_status = "out_of_stock"
        return True

    payment.status = "confirmed"
    payment.confirmations = confirmations
    session.add(
        PaymentVerificationLog(
            order_id=order.id,
            transaction_hash=payment.transaction_hash,
            method=payment.method,
            outcome="confirmed",
            details={
                "amount": str(amount),
                "confirmations": confirmations,
                "provider_order_id": payment.provider_order_id,
            },
        )
    )
    order.status = "paid"
    order.paid_at = datetime.now(timezone.utc)
    order.delivery_status = "manual" if product.delivery_type == "manual" else "pending"

    if order.coupon_id:
        coupon = await session.scalar(select(Coupon).where(Coupon.id == order.coupon_id).with_for_update())
        if coupon:
            coupon.uses += 1

    buyer = await session.scalar(select(Customer).where(Customer.telegram_id == order.customer_id).with_for_update())
    if buyer and buyer.referrer_id and not order.referral_reward_applied:
        referrer = await session.scalar(
            select(Customer).where(Customer.telegram_id == buyer.referrer_id).with_for_update()
        )
        if referrer:
            reward_percent = Decimal("5")
            setting = await session.get(ShopSetting, "referral_reward_percent")
            enabled = await session.get(ShopSetting, "referrals_enabled")
            if setting:
                reward_percent = Decimal(setting.value)
            if enabled and enabled.value.lower() == "false":
                reward_percent = Decimal("0")
            referrer.referral_balance += (order.amount_usdt * reward_percent / Decimal("100")).quantize(
                Decimal("0.00000001")
            )
            order.referral_reward_applied = True
    return True


async def deliver_order(bot: Bot, order_id: int) -> bool:
    if SessionLocal is None:
        return False
    async with SessionLocal() as session:
        order = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order or order.status not in {"paid", "delivered", "complimentary"} or order.delivery_status != "pending":
            return False
        product = await session.get(Product, order.product_id)
        if not product:
            order.delivery_status = "failed"
            await session.commit()
            return False
        order.delivery_status = "sending"
        await session.commit()

    try:
        async with SessionLocal() as session:
            product = await session.get(Product, order.product_id)
            buyer = await session.get(Customer, order.customer_id)
            if not product or not buyer:
                raise RuntimeError("Order product or customer no longer exists")
            if product.delivery_type == "manual":
                return False
            if product.delivery_type == "file":
                await bot.send_document(
                    chat_id=order.customer_id,
                    document=product.delivery_content,
                    caption=f"Your order {order.order_code} is ready.",
                )
            else:
                emoji_rows = (await session.scalars(select(CustomEmoji))).all()
                rendered, entity_data = render_custom_emojis(
                    f"Your order {order.order_code} is ready.\n\n{product.delivery_content}",
                    {row.label: row.emoji_id for row in emoji_rows},
                )
                entities = [MessageEntity(**item) for item in entity_data]
                await bot.send_message(
                    chat_id=order.customer_id,
                    text=rendered,
                    entities=entities or None,
                    link_preview_options={"is_disabled": True},
                )
            current = await session.get(Order, order_id)
            if current:
                current.delivery_status = "sent"
                current.status = "delivered"
                current.delivered_at = datetime.now(timezone.utc)
                await session.commit()
        return True
    except Exception:
        logger.warning("Delivery attempt failed for order_id=%s", order_id)
        async with SessionLocal() as session:
            current = await session.get(Order, order_id)
            if current and current.delivery_status == "sending":
                current.delivery_status = "pending"
                await session.commit()
        return False


async def expire_stale_orders(session) -> int:
    now = datetime.now(timezone.utc)
    stale = (
        await session.scalars(
            select(Order).where(Order.status == "pending", Order.expires_at.is_not(None), Order.expires_at < now)
        )
    ).all()
    if not stale:
        return 0
    ids = [order.id for order in stale]
    for order in stale:
        order.status = "expired"
        product = await session.scalar(select(Product).where(Product.id == order.product_id).with_for_update())
        if product:
            product.stock += 1
        if order.coupon_id:
            redemption = await session.scalar(
                select(CouponRedemption).where(
                    CouponRedemption.order_id == order.id,
                    CouponRedemption.customer_id == order.customer_id,
                )
            )
            if redemption:
                await session.delete(redemption)
    await session.execute(
        update(Payment).where(Payment.order_id.in_(ids), Payment.status == "pending").values(status="expired")
    )
    return len(stale)
