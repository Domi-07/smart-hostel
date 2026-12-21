"""Local provider adapter. It never contacts a payment network or moves money."""

from datetime import date
from decimal import Decimal
import secrets

from .base import Card, ChargeResult


DECLINED_CARD_NUMBERS = {"4000000000000002"}


def luhn_valid(number: str) -> bool:
    if not number.isdigit() or not 12 <= len(number) <= 19:
        return False
    digits = [int(char) for char in number]
    checksum = 0
    for offset, digit in enumerate(reversed(digits)):
        if offset % 2:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def card_brand(number: str) -> str:
    if number.startswith("4"):
        return "Visa"
    if number.startswith(tuple(str(value) for value in range(2221, 2721))) or number.startswith(
        tuple(str(value) for value in range(51, 56))
    ):
        return "Mastercard"
    if number.startswith(tuple(str(value) for value in range(2200, 2205))):
        return "Mir"
    return "Card"


def validate_card(card: Card) -> str | None:
    if not luhn_valid(card.number):
        return "Карта нөмірін тексеріңіз"
    if not card.holder.strip() or len(card.holder.strip()) > 120:
        return "Карта иесінің атын енгізіңіз"
    if len(card.holder.strip()) < 2 or not all(char.isalpha() or char in " -'’" for char in card.holder.strip()):
        return "Карта иесінің атын тексеріңіз"
    if len(card.expiry) != 5 or card.expiry[2] != "/" or not card.expiry[:2].isdigit() or not card.expiry[3:].isdigit():
        return "Жарамдылық мерзімін АА/ЖЖ түрінде енгізіңіз"
    month = int(card.expiry[:2])
    year = 2000 + int(card.expiry[3:])
    today = date.today()
    if not 1 <= month <= 12 or (year, month) < (today.year, today.month):
        return "Картаның жарамдылық мерзімі өткен"
    if not card.cvv.isdigit() or len(card.cvv) not in (3, 4):
        return "Қауіпсіздік кодын тексеріңіз"
    return None


class SandboxProvider:
    """Use 4000000000000002 for a predictable declined charge."""

    def charge(self, amount: Decimal, currency: str, card: Card, reference: str) -> ChargeResult:
        error = validate_card(card)
        brand = card_brand(card.number)
        last4 = card.number[-4:]
        if error:
            return ChargeResult("failed", None, brand, last4, error)
        if card.number in DECLINED_CARD_NUMBERS:
            return ChargeResult("failed", None, brand, last4, "Банк төлемді қабылдамады")
        return ChargeResult("paid", f"SBX-{secrets.token_hex(8)}", brand, last4)
