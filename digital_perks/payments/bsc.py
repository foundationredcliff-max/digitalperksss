from dataclasses import dataclass
from decimal import Decimal

import httpx

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


@dataclass(frozen=True)
class BscVerification:
    status: str
    confirmations: int
    observed_amount: Decimal | None = None
    reason: str = ""


class BscVerifier:
    def __init__(self, rpc_url: str, token_contract: str, wallet: str, required_confirmations: int):
        self.rpc_url = rpc_url
        self.token_contract = token_contract.lower()
        self.wallet = wallet.lower()
        self.required_confirmations = required_confirmations

    async def _rpc(self, method: str, params: list) -> dict | str | None:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.post(
                self.rpc_url,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )
            response.raise_for_status()
            payload = response.json()
        if payload.get("error"):
            raise RuntimeError("BSC node returned an RPC error")
        return payload.get("result")

    async def verify(self, transaction_hash: str, expected_amount: Decimal) -> BscVerification:
        tx_hash = transaction_hash.strip().lower()
        if len(tx_hash) != 66 or not tx_hash.startswith("0x"):
            return BscVerification("rejected", 0, reason="Transaction hash format is invalid")
        if not self.wallet or not self.token_contract:
            return BscVerification("unavailable", 0, reason="USDT BEP20 wallet is not configured")

        chain_id = await self._rpc("eth_chainId", [])
        if chain_id != "0x38":
            return BscVerification("unavailable", 0, reason="Configured RPC is not BNB Smart Chain")
        receipt = await self._rpc("eth_getTransactionReceipt", [tx_hash])
        if receipt is None:
            return BscVerification("pending", 0, reason="Transaction is not yet indexed")
        if not isinstance(receipt, dict) or receipt.get("status") != "0x1":
            return BscVerification("rejected", 0, reason="Transaction failed on-chain")

        logs = receipt.get("logs") or []
        recipient_topic = "0x" + self.wallet[2:].rjust(64, "0")
        observed = Decimal(0)
        for log in logs:
            topics = log.get("topics") or []
            if (
                log.get("address", "").lower() == self.token_contract
                and len(topics) >= 3
                and topics[0].lower() == TRANSFER_TOPIC
                and topics[2].lower() == recipient_topic
            ):
                observed += Decimal(int(log.get("data", "0x0"), 16)) / Decimal(10**18)

        if observed != expected_amount:
            return BscVerification("rejected", 0, observed, "Matching USDT transfer amount does not equal the order total")

        block_number = int(receipt.get("blockNumber", "0x0"), 16)
        current_block_hex = await self._rpc("eth_blockNumber", [])
        current_block = int(current_block_hex or "0x0", 16)
        confirmations = max(0, current_block - block_number + 1)
        if confirmations < self.required_confirmations:
            return BscVerification("confirming", confirmations, observed, "Transfer found; waiting for confirmations")
        return BscVerification("confirmed", confirmations, observed, "Transfer independently verified")
