import unittest

from sqlalchemy.engine import make_url

from digital_perks.config import Settings


class SettingsTests(unittest.TestCase):
    def test_neon_libpq_url_is_normalized_for_asyncpg_with_tls(self):
        settings = Settings(
            database_url=(
                "postgresql://demo:placeholder@db.example/neon"
                "?sslmode=require&channel_binding=require"
            )
        )

        url = make_url(settings.async_database_url)

        self.assertEqual(url.drivername, "postgresql+asyncpg")
        self.assertEqual(url.query.get("ssl"), "require")
        self.assertNotIn("sslmode", url.query)
        self.assertNotIn("channel_binding", url.query)


if __name__ == "__main__":
    unittest.main()
