import asyncio
import time
from unittest.mock import MagicMock

import httpx
import pytest

from app.core.config import settings
from app.features.url_parser import service

PUBLIC = "http://93.184.216.34/product"
SLOW_STORE = 0.5


@pytest.fixture(autouse=True)
def slow_store(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow_get(*_args: object, **_kwargs: object) -> MagicMock:
        time.sleep(SLOW_STORE)
        return MagicMock(status_code=200, text="<html></html>", url=PUBLIC)

    def slow_post(*_args: object, **_kwargs: object) -> httpx.Response:
        time.sleep(SLOW_STORE)
        return httpx.Response(
            200,
            json={"status": "ok", "solution": {"response": "<html></html>"}},
            request=httpx.Request("POST", "http://flaresolverr"),
        )

    monkeypatch.setattr(settings, "FLARESOLVERR_URL", "http://flaresolverr:8191/v1")
    monkeypatch.setattr(service, "_curl_get", slow_get)
    monkeypatch.setattr(service.httpx, "post", slow_post)


@pytest.mark.parametrize(
    "fetch", [service._fetch_curl_cffi, service._fetch_flaresolverr]
)
async def test_other_requests_run_while_a_store_is_slow(
    fetch: service.FetchMethod,
) -> None:
    """The web server is one process: a slow store must not freeze it for everyone."""
    longest_gap = 0.0

    async def watch_for_freezes() -> None:
        nonlocal longest_gap
        while True:
            started = time.monotonic()
            await asyncio.sleep(0.01)
            longest_gap = max(longest_gap, time.monotonic() - started)

    watcher = asyncio.create_task(watch_for_freezes())
    await asyncio.sleep(0)
    assert await fetch(PUBLIC, 5) is not None
    await asyncio.sleep(0.02)
    watcher.cancel()
    assert longest_gap < SLOW_STORE / 2
