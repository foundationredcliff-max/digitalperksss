"""Initial Digital Perks shop schema.

Revision ID: 0001_initial
Revises:
"""
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep this baseline immutable after the first deployment. Future schema
    # changes belong in new, explicit Alembic revisions.
    op.execute("""
        CREATE TABLE customers (
            telegram_id BIGINT PRIMARY KEY,
            username VARCHAR(64),
            first_name VARCHAR(128) NOT NULL,
            referral_code VARCHAR(20) NOT NULL,
            referrer_id BIGINT REFERENCES customers(telegram_id),
            referral_balance NUMERIC(18, 8) NOT NULL,
            marketing_opt_in BOOLEAN NOT NULL,
            is_blocked BOOLEAN NOT NULL,
            joined_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE categories (
            id SERIAL PRIMARY KEY,
            name VARCHAR(120) NOT NULL UNIQUE,
            sort_order INTEGER NOT NULL,
            is_active BOOLEAN NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE products (
            id SERIAL PRIMARY KEY,
            category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
            name VARCHAR(180) NOT NULL,
            description TEXT NOT NULL,
            price_usdt NUMERIC(18, 8) NOT NULL,
            stock INTEGER NOT NULL,
            delivery_type VARCHAR(16) NOT NULL,
            delivery_content TEXT NOT NULL,
            image_url TEXT,
            custom_emoji_id VARCHAR(128),
            is_active BOOLEAN NOT NULL,
            is_hot BOOLEAN NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE coupons (
            id SERIAL PRIMARY KEY,
            code VARCHAR(40) NOT NULL,
            discount_type VARCHAR(12) NOT NULL,
            discount_value NUMERIC(18, 8) NOT NULL,
            max_uses INTEGER,
            uses INTEGER NOT NULL,
            expires_at TIMESTAMPTZ,
            is_active BOOLEAN NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE orders (
            id SERIAL PRIMARY KEY,
            order_code VARCHAR(32) NOT NULL,
            customer_id BIGINT NOT NULL REFERENCES customers(telegram_id),
            product_id INTEGER NOT NULL REFERENCES products(id),
            coupon_id INTEGER REFERENCES coupons(id) ON DELETE SET NULL,
            amount_usdt NUMERIC(18, 8) NOT NULL,
            payment_wallet VARCHAR(42),
            payment_method VARCHAR(20) NOT NULL,
            status VARCHAR(20) NOT NULL,
            delivery_status VARCHAR(20) NOT NULL,
            referral_reward_applied BOOLEAN NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            expires_at TIMESTAMPTZ,
            paid_at TIMESTAMPTZ,
            delivered_at TIMESTAMPTZ
        )
    """)
    op.execute("""
        CREATE TABLE payments (
            id SERIAL PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
            method VARCHAR(20) NOT NULL,
            amount NUMERIC(18, 8) NOT NULL,
            status VARCHAR(20) NOT NULL,
            transaction_hash VARCHAR(100),
            provider_order_id VARCHAR(100),
            confirmations INTEGER NOT NULL,
            verification_log JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_payments_transaction_hash UNIQUE (transaction_hash),
            CONSTRAINT uq_payments_provider_order_id UNIQUE (provider_order_id)
        )
    """)
    op.execute("""
        CREATE TABLE payment_verification_logs (
            id SERIAL PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
            transaction_hash VARCHAR(100),
            method VARCHAR(20) NOT NULL,
            outcome VARCHAR(24) NOT NULL,
            details JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE coupon_redemptions (
            id SERIAL PRIMARY KEY,
            coupon_id INTEGER NOT NULL REFERENCES coupons(id),
            customer_id BIGINT NOT NULL REFERENCES customers(telegram_id),
            order_id INTEGER NOT NULL REFERENCES orders(id),
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_coupon_customer UNIQUE (coupon_id, customer_id)
        )
    """)
    op.execute("""
        CREATE TABLE support_tickets (
            id SERIAL PRIMARY KEY,
            customer_id BIGINT NOT NULL REFERENCES customers(telegram_id),
            status VARCHAR(20) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE ticket_messages (
            id SERIAL PRIMARY KEY,
            ticket_id INTEGER NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
            sender_id BIGINT NOT NULL,
            is_admin BOOLEAN NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE custom_emojis (
            id SERIAL PRIMARY KEY,
            label VARCHAR(80) NOT NULL UNIQUE,
            emoji_id VARCHAR(128) NOT NULL UNIQUE,
            created_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE campaigns (
            id SERIAL PRIMARY KEY,
            title VARCHAR(180) NOT NULL,
            message TEXT NOT NULL,
            image_url TEXT,
            button_text VARCHAR(64),
            button_url TEXT,
            status VARCHAR(20) NOT NULL,
            sent_count INTEGER NOT NULL,
            failed_count INTEGER NOT NULL,
            created_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE campaign_deliveries (
            id SERIAL PRIMARY KEY,
            campaign_id INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
            customer_id BIGINT NOT NULL REFERENCES customers(telegram_id) ON DELETE CASCADE,
            status VARCHAR(16) NOT NULL,
            error TEXT,
            sent_at TIMESTAMPTZ,
            CONSTRAINT uq_campaign_customer UNIQUE (campaign_id, customer_id)
        )
    """)
    op.execute("""
        CREATE TABLE shop_settings (
            key VARCHAR(80) PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("CREATE UNIQUE INDEX ix_customers_referral_code ON customers (referral_code)")
    op.execute("CREATE UNIQUE INDEX ix_coupons_code ON coupons (code)")
    op.execute("CREATE UNIQUE INDEX ix_orders_order_code ON orders (order_code)")
    op.execute("CREATE INDEX ix_payments_status_created ON payments (status, created_at)")


def downgrade() -> None:
    for table in (
        "campaign_deliveries",
        "campaigns",
        "custom_emojis",
        "ticket_messages",
        "support_tickets",
        "coupon_redemptions",
        "payment_verification_logs",
        "payments",
        "orders",
        "products",
        "coupons",
        "categories",
        "shop_settings",
        "customers",
    ):
        op.drop_table(table)
