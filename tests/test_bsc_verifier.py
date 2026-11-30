import unittest
from decimal import Decimal
from unittest.mock import AsyncMock

from digital_perks.payments.bsc import BscVerifier, TRANSFER_TOPIC


WALLET = "0x1111111111111111111111111111111111111111"
TOKEN = "0x2222222222222222222222222222222222222222"
TX_HASH = "0x" + "a" * 64


def usdt_transfer(amount: Decimal, recipient: str = WALLET) -> dict:
    raw_amount = int(amount * Decimal(10**18))
    recipient_topic = "0x" + recipient[2:].rjust(64, "0")
    return {
        "address": TOKEN,
        "topics": [TRANSFER_TOPIC, "0x" + "0" * 64, recipient_topic],
        "data": hex(raw_amount),
    }


class BscVerifierTests(unittest.IsolatedAsyncioTestCase):
    def verifier(self, confirmations: int = 12) -> BscVerifier:
        return BscVerifier(
            "https://bsc.example/rpc",
            TOKEN,
            WALLET,
            confirmations,
        )

    async def test_accepts_exact_transfer_only_after_required_confirmations(self):
        verifier = self.verifier()
        verifier._rpc = AsyncMock(
            side_effect=[
                "0x38",
                {"status": "0x1", "blockNumber": "0x64", "logs": [usdt_transfer(Decimal("2.5"))]},
                "0x70",
            ]
        )

        result = await verifier.verify(TX_HASH, Decimal("2.5"))

        self.assertEqual(result.status, "confirmed")
        self.assertEqual(result.observed_amount, Decimal("2.5"))
        self.assertEqual(result.confirmations, 13)

    async def test_rejects_overpayment_instead_of_treating_it_as_exact(self):
        verifier = self.verifier()
        verifier._rpc = AsyncMock(
            side_effect=[
                "0x38",
                {"status": "0x1", "blockNumber": "0x64", "logs": [usdt_transfer(Decimal("3"))]},
            ]
        )

        result = await verifier.verify(TX_HASH, Decimal("2.5"))

        self.assertEqual(result.status, "rejected")

    async def test_waits_when_confirmations_are_below_threshold(self):
        verifier = self.verifier(confirmations=12)
        verifier._rpc = AsyncMock(
            side_effect=[
                "0x38",
                {"status": "0x1", "blockNumber": "0x64", "logs": [usdt_transfer(Decimal("1"))]},
                "0x69",
            ]
        )

        result = await verifier.verify(TX_HASH, Decimal("1"))

        self.assertEqual(result.status, "confirming")
        self.assertEqual(result.confirmations, 6)

    async def test_refuses_wrong_chain(self):
        verifier = self.verifier()
        verifier._rpc = AsyncMock(return_value="0x1")

        result = await verifier.verify(TX_HASH, Decimal("1"))

        self.assertEqual(result.status, "unavailable")
        verifier._rpc.assert_awaited_once()

    async def test_rejects_malformed_transaction_hash_without_rpc(self):
        verifier = self.verifier()
        verifier._rpc = AsyncMock()

        result = await verifier.verify("not-a-transaction", Decimal("1"))

        self.assertEqual(result.status, "rejected")
        verifier._rpc.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
