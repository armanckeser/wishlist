"""Reading and writing the currency a shop states next to a price.

Prices are stored in hundredths of the currency's main unit whatever the
currency, so ¥1,299 is 129900. An unknown currency is None and shows as "$".
"""

import re
from typing import Annotated

from pydantic import StringConstraints

# "$" is left out: a dozen currencies use it, so on its own it says nothing.
SYMBOL_CURRENCIES = {
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
    "₹": "INR",
    "₩": "KRW",
    "₺": "TRY",
}
CURRENCY_SYMBOLS = {code: symbol for symbol, code in SYMBOL_CURRENCIES.items()}
CODE_PATTERN = r"^[A-Z]{3}$"
CurrencyCode = Annotated[str, StringConstraints(pattern=CODE_PATTERN)]


def normalize_currency(raw: object) -> str | None:
    """Turn what a page calls its currency into a three-letter code, if it is one."""
    text = str(raw or "").strip().upper()
    if re.fullmatch(CODE_PATTERN, text):
        return text
    return currency_from_symbol(text)


def currency_from_symbol(text: str) -> str | None:
    return next((code for s, code in SYMBOL_CURRENCIES.items() if s in text), None)


def format_cents(cents: int, currency: str | None = None) -> str:
    """Format cents compactly: $120, $119.99, €68, SEK 1,299."""
    amount = f"{cents // 100:,}" if cents % 100 == 0 else f"{cents / 100:,.2f}"
    if currency in (None, "USD"):
        return f"${amount}"
    return f"{CURRENCY_SYMBOLS.get(currency, f'{currency} ')}{amount}"
