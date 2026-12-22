import httpcore
import httpx
import pytest

from newsrouter.ingest import guard
from newsrouter.ingest.fetch import FetchError, fetch, make_client


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "10.0.0.8", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1",
        "0.0.0.0", "224.0.0.1", "255.255.255.255", "::1", "::", "fe80::1%eth0", "fc00::1",
        "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "::127.0.0.1",
    ],
)  # fmt: skip
def test_private_addresses(address):
    assert not guard.is_public(address)


@pytest.mark.parametrize("address", ["1.1.1.1", "2606:4700:4700::1111", "::ffff:1.1.1.1"])
def test_public_addresses(address):
    assert guard.is_public(address)


class Dialer:
    """Stands in for the network and remembers what was dialled."""

    def __init__(self, replies):
        self.replies, self.dialled = replies, []

    async def connect_tcp(self, host, port, *_):
        self.dialled.append((host, port))
        return httpcore.AsyncMockStream([self.replies.pop(0)])


@pytest.fixture
def network(monkeypatch):
    names = {}

    async def resolve(host, port):
        answer = names[host]
        return answer.pop(0) if isinstance(answer[0], list) else answer

    monkeypatch.setattr(guard, "resolve", resolve)
    dialer = Dialer([])
    monkeypatch.setattr(guard.httpcore, "AnyIOBackend", lambda: dialer)
    return names, dialer


async def test_real_client_refuses_loopback_and_odd_ports():
    async with make_client() as client:
        for url in (
            "http://127.0.0.1/",
            "http://localhost/",
            "http://[::1]/",
            "http://2130706433/",
        ):
            with pytest.raises(FetchError, match="not a public address"):
                await fetch(client, url)
        with pytest.raises(FetchError, match="Port 5432"):
            await fetch(client, "http://1.1.1.1:5432/")


async def test_connects_to_the_address_that_was_checked(network):
    names, dialer = network
    names["news.test"] = ["93.184.216.34"]
    dialer.replies = [b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi"]
    async with make_client() as client:
        assert (await fetch(client, "http://news.test/")).body == b"hi"
    assert dialer.dialled == [("93.184.216.34", 80)]


async def test_redirect_to_a_private_address_is_refused(network):
    names, dialer = network
    names |= {"news.test": ["93.184.216.34"], "inside.test": ["10.0.0.5"]}
    dialer.replies = [
        b"HTTP/1.1 302 Found\r\nLocation: http://inside.test/admin\r\nContent-Length: 0\r\n\r\n"
    ]
    async with make_client() as client:
        with pytest.raises(FetchError, match="not a public address"):
            await fetch(client, "http://news.test/")
    assert dialer.dialled == [("93.184.216.34", 80)]


async def test_name_that_changes_its_answer_is_checked_again(network):
    names, dialer = network
    names["news.test"] = [["93.184.216.34"], ["127.0.0.1"], ["93.184.216.34", "127.0.0.1"]]
    dialer.replies = [b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"]
    async with make_client() as client:
        await fetch(client, "http://news.test/")
        for _ in range(2):
            with pytest.raises(FetchError, match="not a public address"):
                await fetch(client, "http://news.test/")


async def test_operators_own_server_may_be_private():
    async with make_client(public_only=False) as client:
        with pytest.raises(httpx.ConnectError):  # refused by the machine, not by the guard
            await client.get("http://127.0.0.1:9/")
