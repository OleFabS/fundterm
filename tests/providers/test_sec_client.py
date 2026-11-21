import asyncio

import httpx
import pytest

from fundterm.config import Identity
from fundterm.providers.sec.client import RateGate, SecClient, SecError
from fundterm.providers.sec.filings import parse_index
from fundterm.providers.sec.tickers import parse_tickers, search


def test_search_and_exhibit_index():
    rows = parse_tickers(
        {
            "fields": ["cik", "name", "ticker", "exchange"],
            "data": [[1065280, "Netflix, Inc.", "NFLX", "Nasdaq"]],
        }
    )
    assert search(rows, "netflix") == search(rows, "NFLX")
    assert rows[0]["cik"] == "0001065280"
    result = parse_index(
        "<table><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th></tr>"
        '<tr><td>1</td><td>Earnings</td><td><a href="/Archives/edgar/data/1065280/a/earn.htm">'
        "earn.htm</a></td><td>EX-99.1</td></tr></table>"
    )
    assert result[0]["type"] == "EX-99.1"
    assert result[0]["url"].startswith("https://www.sec.gov/Archives/")


def test_shared_rate_and_identity():
    async def scenario():
        timestamps = []
        loop = asyncio.get_running_loop()

        async def respond(request):
            timestamps.append(loop.time())
            assert request.headers["user-agent"] == "fundterm Alice alice@example.org"
            assert request.headers["accept-encoding"] == "gzip"
            return httpx.Response(200, json={})

        gate = RateGate()
        clients = [
            SecClient(
                lambda: Identity(name="Alice", email="alice@example.org"),
                transport=httpx.MockTransport(respond),
                gate=gate,
            )
            for _ in range(2)
        ]
        await asyncio.gather(*(clients[i % 2].companyfacts("1065280") for i in range(50)))
        assert len(timestamps) == 50
        assert all(b - a >= 0.999 for a, b in zip(timestamps, timestamps[8:], strict=False))
        for client in clients:
            await client.close()

    asyncio.run(scenario())


def test_default_clients_share_limit_and_cooldown(monkeypatch):
    from fundterm.providers.sec import client as module

    monkeypatch.setattr(module, "SHARED_GATE", RateGate())

    async def scenario():
        times = []
        loop = asyncio.get_running_loop()

        def respond(request):
            times.append(loop.time())
            return httpx.Response(403 if len(times) == 17 else 200, json={})

        clients = [
            SecClient(
                lambda: Identity(name="Alice", email="alice@example.org"),
                transport=httpx.MockTransport(respond),
            )
            for _ in range(2)
        ]
        try:
            await asyncio.gather(
                *(clients[index % 2].companyfacts("1065280") for index in range(16))
            )
            assert all(end - start >= 0.999 for start, end in zip(times, times[8:], strict=False))
            with pytest.raises(SecError):
                await clients[0].companyfacts("1065280")
            with pytest.raises(SecError):
                await clients[1].companyfacts("1065280")
            assert len(times) == 17
        finally:
            for client in clients:
                await client.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("blocked_status", [403, 429])
def test_cooldown_blocks_other_clients(blocked_status):
    async def scenario():
        calls = 0
        now = [100.0]
        gate = RateGate(clock=lambda: now[0])

        def respond(request):
            nonlocal calls
            calls += 1
            return httpx.Response(blocked_status)

        client = SecClient(
            lambda: Identity(name="Alice", email="alice@example.org"),
            transport=httpx.MockTransport(respond),
            gate=gate,
        )
        with pytest.raises(SecError) as error:
            await client.companyfacts("1065280")
        assert error.value.status == 503
        assert error.value.retry_after == 600
        with pytest.raises(SecError):
            await client.companyfacts("1065280")
        assert calls == 1
        now[0] += 601
        with pytest.raises(SecError):
            await client.companyfacts("1065280")
        assert calls == 2
        await client.close()

    asyncio.run(scenario())


def test_non_ascii_sec_contact_name():
    async def scenario():
        def respond(request):
            assert "Jörg Müller" in request.headers["user-agent"]
            return httpx.Response(200, json={})

        client = SecClient(
            lambda: Identity(name="Jörg Müller", email="joerg@example.org"),
            transport=httpx.MockTransport(respond),
            gate=RateGate(),
        )
        try:
            assert await client.companyfacts("1065280") == {}
        finally:
            await client.close()

    asyncio.run(scenario())


def _client(respond=None, identity=lambda: Identity(name="Alice", email="alice@example.org")):
    transport = httpx.MockTransport(respond) if respond else None
    return SecClient(identity, transport=transport, gate=RateGate())


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/data",
        "http://www.sec.gov/Archives/x",
        "https://user@www.sec.gov/x",
        "https://www.sec.gov:8443/x",
    ],
)
def test_urls_outside_sec_https_are_refused_without_request(url):
    async def scenario():
        calls = 0

        def respond(request):
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={})

        client = _client(respond)
        try:
            with pytest.raises(SecError) as error:
                await client.json(url)
            assert error.value.status == 400
            assert calls == 0
        finally:
            await client.close()

    asyncio.run(scenario())


def _server_error(request):
    return httpx.Response(500)


def _not_json(request):
    return httpx.Response(200, content=b"<html>not json</html>")


def _unreachable(request):
    raise httpx.ConnectError("connection refused", request=request)


def _not_found(request):
    return httpx.Response(404)


@pytest.mark.parametrize(
    ("respond", "status", "text"),
    [
        (_server_error, 502, "HTTP 500"),
        (_not_json, 502, "Ungültige JSON-Antwort"),
        (_unreachable, 502, "nicht erreichbar"),
        (_not_found, 404, "HTTP 404"),
    ],
    ids=["server-error", "invalid-json", "unreachable", "not-found"],
)
def test_upstream_failures_become_sec_errors(respond, status, text):
    async def scenario():
        client = _client(respond)
        try:
            with pytest.raises(SecError) as error:
                await client.json("https://data.sec.gov/api/xbrl/companyfacts/CIK0001065280.json")
            assert error.value.status == status
            assert text in str(error.value)
        finally:
            await client.close()

    asyncio.run(scenario())


def test_missing_identity_is_refused_before_any_request():
    async def scenario():
        calls = 0

        def respond(request):
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={})

        client = _client(respond, identity=lambda: None)
        try:
            with pytest.raises(SecError) as error:
                await client.companyfacts("1065280")
            assert error.value.status == 428
            assert calls == 0
        finally:
            await client.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("accession", ["a-b", "0000000001-25", "0000000001-25-0x1"])
def test_malformed_accession_is_refused_before_any_request(accession):
    async def scenario():
        calls = 0

        def respond(request):
            nonlocal calls
            calls += 1
            return httpx.Response(200, text="")

        client = _client(respond)
        try:
            with pytest.raises(SecError) as error:
                await client.filing_documents("1065280", accession)
            assert error.value.status == 400
            assert calls == 0
        finally:
            await client.close()

    asyncio.run(scenario())


def test_dotted_ticker_finds_sec_dash_form():
    rows = parse_tickers(
        {
            "fields": ["cik", "name", "ticker", "exchange"],
            "data": [[1067983, "Berkshire Hathaway Inc.", "BRK-B", "NYSE"]],
        }
    )
    assert search(rows, "BRK.B")[0]["ticker"] == "BRK-B"
    assert search(rows, "brk-b")[0]["ticker"] == "BRK-B"
