from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from web3 import Web3

from app.core.config import get_settings


@dataclass(slots=True)
class AnchorReceipt:
    payload_hash: str
    tx_hash: str | None
    provider_connected: bool
    anchored_on_chain: bool
    chain: str | None
    explorer_url: str | None


class BlockchainAnchor:
    def __init__(self) -> None:
        settings = get_settings()
        self.provider_url = settings.web3_provider_url
        self.chain_id = settings.blockchain_chain_id
        self.chain_name = settings.blockchain_chain_name
        self.explorer_base_url = settings.blockchain_explorer_base_url
        self.contract_address = settings.blockchain_contract_address
        self.private_key = settings.blockchain_private_key
        self.anchor_recipient = settings.blockchain_anchor_recipient
        self.w3 = Web3(Web3.HTTPProvider(self.provider_url)) if self.provider_url else None

    def anchor_payload(self, payload: dict[str, Any]) -> AnchorReceipt:
        import json
        payload_str = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = sha256(payload_str.encode("utf-8")).hexdigest()
        connected = bool(self.w3 and self.w3.is_connected())
        if not connected or not self.private_key:
            return AnchorReceipt(
                payload_hash=digest,
                tx_hash=None,
                provider_connected=connected,
                anchored_on_chain=False,
                chain=self.chain_name if connected else None,
                explorer_url=None,
            )

        account = self.w3.eth.account.from_key(self.private_key)
        recipient = self.anchor_recipient or account.address
        tx = {
            "from": account.address,
            "to": Web3.to_checksum_address(recipient),
            "value": 0,
            "nonce": self.w3.eth.get_transaction_count(account.address),
            "chainId": self.chain_id,
            "data": Web3.to_hex(bytes.fromhex(digest)),
        }

        try:
            tx["gas"] = self.w3.eth.estimate_gas(tx)
        except Exception:
            tx["gas"] = 120000

        gas_price = getattr(self.w3.eth, "gas_price", None)
        if gas_price:
            tx["gasPrice"] = gas_price

        signed = self.w3.eth.account.sign_transaction(tx, private_key=self.private_key)
        raw_tx = getattr(signed, "raw_transaction", None) or getattr(signed, "rawTransaction")
        tx_hash = self.w3.eth.send_raw_transaction(raw_tx).hex()
        explorer_url = f"{self.explorer_base_url}{tx_hash}" if self.explorer_base_url else None

        return AnchorReceipt(
            payload_hash=digest,
            tx_hash=tx_hash,
            provider_connected=True,
            anchored_on_chain=True,
            chain=self.chain_name,
            explorer_url=explorer_url,
        )
