"""Provider interface. Real integrations must use hosted fields or tokenization."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class Card:
    number: str
    holder: str
    expiry: str
    cvv: str


@dataclass(frozen=True)
class ChargeResult:
    status: str
    provider_ref: str | None
    brand: str
    last4: str
    failure_reason: str | None = None


class PaymentProvider(Protocol):
    def charge(self, amount: Decimal, currency: str, card: Card, reference: str) -> ChargeResult: ...
