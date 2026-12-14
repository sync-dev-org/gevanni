"""Exercise the Bearer header through the installed HTTP stack."""

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import gevanni_cli
import httpx
import pytest
from gevanni_cli import Client, cli


@pytest.fixture
def provider_server(monkeypatch):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append((self.path, self.headers.get("Authorization")))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"providers":["sample"]}')

        def log_message(self, *args):
            pass

    monkeypatch.setenv("no_proxy", "*")
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", received
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.parametrize("key", ["", "a+/=~._-", '"', " a b", "\ta\tb", "a\x01\x1c\x7f"])
def test_client_sends_supported_keys_unchanged(provider_server, key):
    """The client sends the original key, including internal whitespace, or omits an empty key."""
    url, received = provider_server

    async def providers():
        async with Client(url, api_key=key) as client:
            return await client.list_providers()

    assert asyncio.run(providers()) == {"providers": ["sample"]}
    assert received == [("/api/providers", f"Bearer {key}" if key else None)]


@pytest.mark.req("SP-GEVANNI-196")
def test_gev_does_not_send_a_backend_key_from_the_environment(provider_server, monkeypatch, capsys):
    """The CLI discovers providers without sending a key even when the old setting is present."""
    url, received = provider_server
    monkeypatch.setenv("GEVANNI_API_KEY", "unused-backend-key")
    assert cli.main(["providers", "--server", url]) == 0
    assert capsys.readouterr() == ("sample\n", "")
    assert received == [("/api/providers", None)]


@pytest.mark.req("SP-GEVANNI-198")
@pytest.mark.parametrize(
    "key",
    [
        "probe ",
        "probe\t",
        "probe\nline",
        "probe\rline",
        "probe\vline",
        "probe\fline",
        "probe\x00byte",
        "probeあ",
        "probeああ",
    ],
)
def test_unusable_key_is_rejected_before_sending(provider_server, key):
    """The client rejects an unusable key at construction without disclosing the value."""
    url, received = provider_server
    # Detect changes to the wire format accepted by the underlying HTTP client.
    with pytest.raises((httpx.LocalProtocolError, UnicodeEncodeError)):
        httpx.get(url, headers={"Authorization": f"Bearer {key}"})

    with pytest.raises(ValueError, match="Authorization") as caught:
        Client(url, api_key=key)
    assert isinstance(caught.value, gevanni_cli.InvalidAPIKeyError)
    assert caught.value.__context__ is None
    message = str(caught.value)
    assert "probe" not in message and "あ" not in message and "3042" not in message
    assert received == []
