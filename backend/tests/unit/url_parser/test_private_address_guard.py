from unittest.mock import MagicMock

import httpx
import pytest

from app.features.url_parser import service
from app.features.url_parser.service import BlockedUrlError, require_public_url

PUBLIC = "http://93.184.216.34/product"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://10.20.30.40:8080/admin",
        "http://192.168.1.1/",
        "http://100.64.1.2/",  # Tailscale / CGNAT
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "file:///etc/passwd",
    ],
)
def test_refuses_non_public_addresses(url: str) -> None:
    with pytest.raises(BlockedUrlError):
        require_public_url(url)


def test_allows_public_address() -> None:
    require_public_url(PUBLIC)


@pytest.mark.asyncio
async def test_httpx_refuses_redirect_into_lan(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "93.184.216.34" and request.url.path == "/product":
            return httpx.Response(302, headers={"location": "http://10.20.30.1/"})
        if request.url.host == "10.20.30.1":
            return httpx.Response(200, text="router admin page")
        return httpx.Response(200, text="home")

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        service.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )
    with pytest.raises(BlockedUrlError):
        await service._fetch_httpx(PUBLIC, timeout=5)


def test_curl_refuses_redirect_into_lan() -> None:
    redirect = MagicMock(status_code=302, headers={"location": "http://192.168.50.1/"})
    session = MagicMock()
    session.get.return_value = redirect
    with pytest.raises(BlockedUrlError):
        service._curl_get(session, PUBLIC, timeout=5)
    assert session.get.call_count == 1
