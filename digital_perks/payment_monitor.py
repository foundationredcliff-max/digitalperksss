import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal

from aiogram import Bot
from sqlalchemy import select

from digital_perks.commerce import deliver_order, expire_stale_orders, settle_verified_payment
from digital_perks.config import get_settings
from digital_perks.database import SessionLocal
from digital_perks.models import Order, Payment, PaymentVerificationLog, ShopSetting
from digital_perks.payments.binance_pay import BinancePay
from digital_perks.payments.bsc import BscVerifier

logger = logging.getLogger("digital_perks.payments")
settings = get_settings()


async def _current_value(session, key: str, default: str) -> str:
    row = await session.get(ShopSetting, key)
    return row.value if row else default


async def process_pending_payments(bot: Bot) -> None:
    if SessionLocal is None:
        return
    async with SessionLocal() as session:
        await expire_stale_orders(session)
        await session.commit()
        payments = (
            await session.scalars(
                select(Payment)
                .where(Payment.status.in_(["confirming", "pending"]))
                .order_by(Payment.created_at)
                .limit(50)
            )
        ).all()
        payment_ids = [payment.id for payment in payments]

    for payment_id in payment_ids:
        async with SessionLocal() as session:
            payment = await session.get(Payment, payment_id)
            if not payment:
                continue
            order = await session.get(Order, payment.order_id)
            if not order or order.status != "pending":
                continue
            if payment.method == "usdt_bep20" and payment.transaction_hash:
                wallet = order.payment_wallet or await _current_value(
                    session, "usdt_wallet", settings.usdt_bep20_wallet
                )
                confirmations_required = int(
                    await _current_value(session, "bsc_confirmations", str(settings.bsc_confirmations))
                )
                verifier = BscVerifier(
                    settings.bsc_rpc_url,
                    settings.usdt_bep20_contract,
                    wallet,
                    confirmations_required,
                )
                try:
                    result = await verifier.verify(payment.transaction_hash, order.amount_usdt)
                except Exception:
                    logger.warning("BSC verification temporarily unavailable for payment_id=%s", payment_id)
                    continue
                payment.confirmations = result.confirmations
                if result.status == "confirmed" and result.observed_amount == order.amount_usdt:
                    await settle_verified_payment(
                        session, order.id, payment.id, result.observed_amount, result.confirmations
                    )
                elif result.status == "rejected":
                    payment.status = "rejected"
                    session.add(
                        PaymentVerificationLog(
                            order_id=order.id,
                            transaction_hash=payment.transaction_hash,
                            method=payment.method,
                            outcome=result.status,
                            details={"reason": result.reason, "confirmations": result.confirmations},
                        )
                    )
                await session.commit()
            elif payment.method == "binance_pay" and payment.provider_order_id:
                adapter = BinancePay(settings)
                try:
                    details = await adapter.query_order(payment.provider_order_id)
                except Exception:
                    logger.warning("Binance Pay query unavailable for payment_id=%s", payment_id)
                    continue
                if details.get("status") == "PAID" and details.get("currency") == "USDT":
                    try:
                        amount = Decimal(str(details.get("orderAmount")))
                    except Exception:
                        continue
                    if amount == order.amount_usdt:
                        await settle_verified_payment(session, order.id, payment.id, amount)
                    else:
                        payment.status = "rejected"
                        session.add(
                            PaymentVerificationLog(
                                order_id=order.id,
                                method=payment.method,
                                outcome="rejected",
                                details={"reason": "Binance Pay amount mismatch"},
                            )
                        )
                    await session.commit()

    async with SessionLocal() as session:
        ready = (
            await session.scalars(
                select(Order.id).where(Order.status.in_(["paid", "complimentary"]), Order.delivery_status == "pending").limit(20)
            )
        ).all()
    for order_id in ready:
        await deliver_order(bot, order_id)


async def payment_monitor(bot: Bot) -> None:
    while True:
        try:
            await process_pending_payments(bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Payment monitor iteration failed")
        await asyncio.sleep(20)
