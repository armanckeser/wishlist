"""How the reader moves on when a store refuses, drops a page or hides the price."""

import asyncio

import pytest

from app.features.url_parser import service
from app.features.url_parser.models import FetchResult

URL = "https://shop.com/products/ring"
NO_PRICE = "<title>Gold ring with a stone</title>"
PRICED = """<script type="application/ld+json">{"@type": "Product",
"name": "Gold ring with a stone",
"offers": {"@type": "Offer", "price": "120.00", "priceCurrency": "USD"}}</script>"""


class Store:
    """Answers each fetch method with a canned page and records the calls."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, **pages: FetchResult) -> None:
        self.calls: list[tuple[str, float]] = []
        for method in ("httpx", "curl_cffi", "flaresolverr", "google_cache"):
            monkeypatch.setattr(
                service, f"_fetch_{method}", self._fetch(method, pages.get(method))
            )

    def _fetch(self, method: str, page: FetchResult | None) -> service.FetchMethod:
        async def fetch(_url: str, timeout: float) -> FetchResult | None:
            self.calls.append((method, timeout))
            return page

        fetch.__name__ = f"_fetch_{method}"
        return fetch

    @property
    def methods(self) -> list[str]:
        return [method for method, _ in self.calls]


async def test_a_missing_page_is_gone_and_skips_the_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = Store(
        monkeypatch,
        httpx=FetchResult("no", URL, 403),
        curl_cffi=FetchResult(PRICED, URL, 404),
    )
    with pytest.raises(
        service.ParseError, match="httpx:challenge_page, curl_cffi:gone"
    ):
        await service.parse_url(URL, patient=True)
    assert store.methods == ["httpx", "curl_cffi"]


async def test_a_page_without_a_price_does_not_end_the_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    Store(
        monkeypatch,
        httpx=FetchResult(NO_PRICE, URL),
        curl_cffi=FetchResult(PRICED, URL),
    )
    metadata, _ = await service.parse_url(URL)
    assert metadata.price_cents == 12_000


@pytest.mark.parametrize("patient", [True, False])
async def test_only_background_checks_open_the_browser_for_a_missing_price(
    monkeypatch: pytest.MonkeyPatch, patient: bool
) -> None:
    store = Store(monkeypatch, httpx=FetchResult(NO_PRICE, URL))
    metadata, _ = await service.parse_url(URL, patient=patient)
    assert metadata.title == "Gold ring with a stone"
    browser_calls = [call for call in store.calls if call[0] == "flaresolverr"]
    expected = [("flaresolverr", service.PATIENT_BROWSER_TIMEOUT)]
    assert browser_calls == (expected if patient else [])


async def test_background_checks_take_turns_with_the_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    Store(monkeypatch)
    open_pages = most_open = 0

    async def browser(_url: str, _timeout: float) -> FetchResult:
        nonlocal open_pages, most_open
        open_pages += 1
        most_open = max(most_open, open_pages)
        await asyncio.sleep(0.01)
        open_pages -= 1
        return FetchResult(PRICED, URL)

    monkeypatch.setattr(service, "_fetch_flaresolverr", browser)
    await asyncio.gather(*(service.parse_url(URL, patient=True) for _ in range(3)))
    assert most_open == 1
