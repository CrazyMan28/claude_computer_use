"""Connections and uploads that go nowhere must not keep anyone else out."""

import asyncio
import contextlib
import time

import pytest
import uvicorn
from starlette.responses import PlainTextResponse
from starlette.requests import Request

from claude_computer_use.hub import public_main
from claude_computer_use.security import api, sockets


async def app(scope, receive, send):
    if scope["type"] == "http":
        got = await Request(scope, receive).body()
        await PlainTextResponse(f"ok {len(got)}")(scope, receive, send)


@contextlib.asynccontextmanager
async def serve(what=app, **kw):
    server = uvicorn.Server(uvicorn.Config(what, host="127.0.0.1", port=0, lifespan="off", log_level="error",
                                           **{**sockets.OPTIONS, **kw}))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    try:
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        await task


async def ask(port, path="/", body=b""):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(b"POST %s HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (path.encode(), len(body)) + body)
    got = await asyncio.wait_for(r.read(), 5)
    w.close()
    return int(got.split()[1])


async def ended(reader):
    try:
        return await asyncio.wait_for(reader.read(1), 0.05) == b""
    except asyncio.TimeoutError:
        return False
    except ConnectionError:
        return True


def test_silent_connections_push_out_only_each_other():
    async def go():
        async with serve() as port:
            held = [await asyncio.open_connection("127.0.0.1", port) for _ in range(sockets.ROOM + 40)]
            codes = [await ask(port, body=b"hi") for _ in range(5)]
            gone = sum([await ended(r) for r, _ in held])
            for _, w in held:
                w.close()
            return codes, gone

    codes, gone = asyncio.run(go())
    assert codes == [200] * 5 and gone >= 40


@pytest.mark.parametrize("first", [b"", b"GET / HT", b"GET / HTTP/1.1\r\nHost: x\r\n\r\n"])
def test_a_connection_that_stays_silent_is_closed(monkeypatch, first):
    monkeypatch.setattr(sockets, "PATIENCE", 0.3)

    async def go():
        async with serve() as port:
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(first)
            if first.endswith(b"\r\n\r\n"):
                await r.readuntil(b"ok 0")
                w.write(b"GET / HT")  # half a second request
            began = time.monotonic()
            assert await asyncio.wait_for(r.read(), 3) == b""
            w.close()
            return time.monotonic() - began

    assert 0.1 < asyncio.run(go()) < 2


def test_a_slow_answer_is_not_cut_off(monkeypatch):
    monkeypatch.setattr(sockets, "PATIENCE", 0.1)

    async def slow(scope, receive, send):
        await asyncio.sleep(0.5)
        await PlainTextResponse("ok")(scope, receive, send)

    async def go():
        async with serve(slow) as port:
            return await ask(port)

    assert asyncio.run(go()) == 200


def test_slow_uploads_to_the_phone_door_push_out_only_their_own():
    limited = api.BodyLimit(app, seconds=0.5)

    async def one(peer, receive):
        sent = []

        async def send(m):
            sent.append(m)
        await limited({"type": "http", "method": "POST", "path": "/", "headers": [], "client": (peer, 1)}, receive, send)
        return sent[0]["status"]

    async def never():
        await asyncio.sleep(30)

    async def quick():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def go():
        slow = [asyncio.create_task(one("100.64.0.9", never)) for _ in range(50)]
        for _ in range(200):  # a slow computer needs longer than any fixed time
            await asyncio.sleep(0.01)
            refused = sum(t.done() and t.result() == 429 for t in slow)
            if refused >= 40:
                break
        phone = await one("100.64.0.2", quick)
        return refused, phone, await asyncio.gather(*slow)

    refused, phone, codes = asyncio.run(asyncio.wait_for(go(), 5))
    assert refused >= 40 and phone == 200 and set(codes) == {429, 408}


def test_both_doors_use_it():
    import inspect

    from claude_computer_use.security import listeners

    for fn in (public_main.main, listeners.serve_device):
        assert "**sockets.OPTIONS" in inspect.getsource(fn)
    assert "limit_concurrency" not in inspect.getsource(public_main) + inspect.getsource(listeners)
