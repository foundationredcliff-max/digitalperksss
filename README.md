# Digital Perks Bot

Digital Perks Bot is a Telegram shop for digital products with an async PostgreSQL database, a FastAPI admin API/dashboard, and a separate polling worker. Render runs the dashboard/API as a Web Service and the Telegram bot as a Background Worker. Both use the same Neon PostgreSQL database through `DATABASE_URL`.

## What works

- Telegram shop, categories, hot deals, product details, order history, customer profile, shop statistics, referral links, and ticket-based support.
- Admin product/category editing, customer/order/payment views, coupon management, saved Telegram custom emoji IDs, campaign templates/broadcasts, and safe shop settings.
- USDT BEP20 payment checks against BNB Smart Chain chain ID 56, the configured USDT contract, destination wallet, exact order amount, receipt success, and configured confirmation depth.
- Binance Pay checkout is available only when merchant credentials and a webhook URL are configured. Notifications are signature checked, then the order is queried with Binance before it can be settled.
- Stock and coupon uses are reserved during checkout and released when an unpaid order expires. Transaction hashes have a database uniqueness constraint.
- USDT wallet addresses are copied onto each order at checkout, so changing the shop wallet only affects new orders.
- Telegram Login Widget sessions are HMAC-verified against the bot token and restricted to `ADMIN_TELEGRAM_IDS`.
- Custom emoji tokens use `{{emoji:label}}` in product copy and campaign messages. The bot converts saved labels to Telegram custom emoji entities.
- Marketing broadcasts go only to customers who used `/subscribe`; `/unsubscribe` opts them out.

No fake products, orders, payment confirmations, or statistics are seeded. Create the first products and categories from the admin dashboard after setup. Product stock is the number of available units; each completed order consumes one unit. For `file` delivery, put a Telegram document `file_id` in the delivery content. For `text` delivery, put the buyer's delivery text there. `manual` delivery is reserved for owner-fulfilled products.

## Requirements

- Python 3.12
- Node.js with Corepack/pnpm for building the dashboard
- A Neon PostgreSQL database (or another PostgreSQL provider)
- A Telegram bot token from BotFather and the numeric Telegram IDs allowed to administer the shop
- For live payments: a BNB Smart Chain USDT wallet; Binance Pay merchant credentials are optional

## Environment

Copy `.env.example` to `.env` for local development or configure the same variables in the Render environment group. Never commit `.env` or paste credentials into chat.

`DATABASE_URL` should be the Neon pooled PostgreSQL connection string. The application accepts both `postgres://` and `postgresql://` URLs and converts them to the async PostgreSQL driver.
For asyncpg compatibility, the app maps PostgreSQL `sslmode` to asyncpg's `ssl` option and removes the unsupported `channel_binding` parameter; TLS remains required when Neon supplies `sslmode=require`.

Required to run the shop:

- `DATABASE_URL`
- `BOT_TOKEN`
- `ADMIN_TELEGRAM_IDS` (comma-separated Telegram numeric IDs)
- `TELEGRAM_BOT_USERNAME` (without `@`, for Telegram Login Widget configuration)
- `SESSION_SECRET` (a long random value)

For USDT BEP20:

- `USDT_BEP20_WALLET`
- `BSC_RPC_URL` (defaults to the public BNB Smart Chain endpoint)
- `BSC_CONFIRMATIONS` (defaults to 12)
- `USDT_BEP20_CONTRACT` (defaults to the BSC USDT contract)

For Binance Pay, configure `BINANCE_PAY_API_SECRET`, `BINANCE_PAY_CERTIFICATE_SN`, and `BINANCE_PAY_WEBHOOK_URL`. `BINANCE_PAY_CERTIFICATE_SN` is the merchant API identity value issued by Binance Pay. The app signs API requests with HMAC-SHA512 and fetches Binance's rotating webhook certificates when new-signature headers are received. `BINANCE_PAY_PUBLIC_KEY` is an optional legacy-only fallback while older webhook signatures are still enabled. The webhook URL must be the deployed Web Service URL followed by `/digital-perks-api/api/payments/binance/webhook`. Leave these blank to keep Binance Pay unavailable. Do not treat an unverified callback as proof of payment.

## Run locally

```bash
python3.12 -m pip install -r requirements.txt
pnpm install
alembic upgrade head
```

Start the API and dashboard:

```bash
uvicorn digital_perks.api:app --host 0.0.0.0 --port 8000
```

Start the Telegram polling worker in a second terminal:

```bash
python -m digital_perks.bot
```

The API serves the built dashboard at `/digital-perks/`, health at `/healthz`, and its protected admin endpoints below `/digital-perks-api/api/`. In Replit, the registered artifact workflows serve the Vite dashboard and FastAPI API separately.

## Deploy on Render

1. Push this repository to a GitHub repository you control.
2. In Render, create a Blueprint from that repository and apply `render.yaml`.
3. Add the pooled Neon `DATABASE_URL`, Telegram bot token, administrator Telegram IDs, bot username, and USDT wallet in the shared `digital-perks-runtime` environment group. Render generates `SESSION_SECRET`.
4. Deploy `digital-perks-admin` first. It runs `alembic upgrade head` as the pre-deploy step and serves `/healthz`.
5. Deploy `digital-perks-bot`. It uses long polling and shares the same `DATABASE_URL`.
6. In BotFather, set the Telegram Login Widget domain to the deployed admin service's Render hostname with `/setdomain`. Open the admin service at `/digital-perks/`, sign in using a Telegram ID listed in `ADMIN_TELEGRAM_IDS`, then create categories and products.
7. For Binance Pay, add the merchant credentials and the exact webhook URL in the same environment group, then redeploy both services.

The admin and worker services are separate so polling does not compete with web requests. Keep `DATABASE_URL`, `BOT_TOKEN`, and `ADMIN_TELEGRAM_IDS` in the shared Render environment group to avoid drift. Render hosting charges are separate from Replit usage.

## Payment and operational safety

- The USDT verifier does not accept a user-supplied screenshot or a successful RPC response alone. It verifies BSC chain ID, successful receipt, token contract, destination address, exact amount, and confirmations.
- A transaction hash can be applied to only one payment because of the database unique constraint. A pending order expires after 30 minutes; after a matching on-chain transfer is found but is still confirming, its reservation is held for up to six hours.
- A shared merchant wallet cannot prove which Telegram account initiated an on-chain transfer. Exact invoice amounts and unique transaction hashes prevent reuse, but same-value payments may need manual reconciliation if customers submit each other's hashes.
- If the configured RPC provider is unavailable, payment verification stays pending and no product is delivered.
- Binance Pay uses a signed merchant API request and validates webhook signatures and timestamps; it independently queries the merchant order and checks its USDT amount before settlement.
- Referral links are assigned only at first registration, cannot refer the same Telegram ID, and rewards are credited only after verified payment. This does not identify coordinated alternate Telegram accounts; review suspicious referrals before offering cash withdrawals.
- Do not use a wallet you cannot monitor. Test payment flows with low-value transactions before publishing the bot to customers.
- A full-discount coupon creates a `complimentary` order and delivers without creating a payment record.

## Migrations and checks

The initial schema baseline is in `migrations/versions/0001_initial.py`. Add a new Alembic revision for later schema changes; do not edit an already-deployed revision.

```bash
alembic upgrade head
python -m compileall -q digital_perks migrations
python3.12 -m unittest discover -s tests -v
pnpm --filter @workspace/digital-perks run typecheck
pnpm --filter @workspace/digital-perks run build
```
