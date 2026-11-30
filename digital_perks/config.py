from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = ""
    bot_token: str = ""
    admin_telegram_ids: str = ""
    telegram_bot_username: str = ""
    session_secret: str = ""
    usdt_bep20_wallet: str = ""
    bsc_rpc_url: str = "https://bsc-dataseed.binance.org"
    bsc_confirmations: int = 12
    usdt_bep20_contract: str = "0x55d398326f99059fF775485246999027B3197955"
    binance_pay_api_secret: str = ""
    binance_pay_certificate_sn: str = ""
    binance_pay_public_key: str = ""
    binance_pay_webhook_url: str = ""
    shop_name: str = "Digital Perks"
    support_username: str = ""
    frontend_origin: str = ""
    log_level: str = "INFO"

    @property
    def admin_ids(self) -> set[int]:
        values: set[int] = set()
        for raw in self.admin_telegram_ids.split(","):
            raw = raw.strip()
            if raw:
                try:
                    values.add(int(raw))
                except ValueError as exc:
                    raise ValueError("ADMIN_TELEGRAM_IDS must be comma-separated integers") from exc
        return values

    @property
    def async_database_url(self) -> str:
        if not self.database_url:
            return ""
        url = make_url(self.database_url)
        driver = "postgresql+asyncpg" if url.drivername in {"postgres", "postgresql"} else url.drivername
        query = dict(url.query)
        ssl_mode = query.pop("sslmode", None)
        query.pop("channel_binding", None)
        if ssl_mode:
            query.setdefault("ssl", ssl_mode)
        return url.set(drivername=driver, query=query).render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
