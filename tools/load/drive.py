"""HTTP bursts from a separate CPU, including a loopback-only fake Telegram inbox."""

import asyncio
import math
import time
from base64 import b64encode
from collections import Counter
from datetime import date

import httpx
from aiohttp import web

inbox = {}
errors = []


async def deliver(request):
    msg = await request.json()
    inbox[int(msg["id"]) - 900000].set_result(msg["code"])
    return web.Response()


async def burst(name, calls, expected):
    async def timed(call):
        start = time.monotonic()
        try:
            status = (await call).status_code
        except httpx.HTTPError as error:
            status = type(error).__name__
        return status, (time.monotonic() - start) * 1000

    results = await asyncio.gather(*(timed(call) for call in calls))
    counts = Counter(code for code, _ in results)
    times = sorted(t for _, t in results)
    print(
        int(time.time() * 1000),
        name,
        len(times),
        *(round(times[math.ceil(q * len(times)) - 1]) for q in (0.5, 0.95, 1)),
        dict(counts),
        flush=True,
    )
    if counts != expected:
        errors.append(name)
    return times


async def main():
    fake = web.Application()
    fake.router.add_post("/", deliver)
    runner = web.AppRunner(fake)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 8899).start()
    url = "http://127.0.0.1:8148/api/"
    clients = {
        i: httpx.AsyncClient(
            base_url=url, trust_env=False, timeout=70, headers={"X-Clinic-Flow": "1", "X-Forwarded-For": f"192.0.2.{i}"}
        )
        for i in range(1, 86)
    }

    async def login(i):
        client = clients[i]
        inbox[i] = asyncio.get_running_loop().create_future()
        challenge = await client.post("auth/request", json={"phone": f"7000000{i:04}"})
        if challenge.status_code != 200:
            return challenge
        code = await asyncio.wait_for(inbox[i], timeout=10)
        result = await client.post("auth/verify", json={"challenge": challenge.json()["challenge"], "code": code})
        if result.status_code == 200:
            # The loopback test has no TLS proxy. Replay this client's own Secure cookie.
            client.headers["Cookie"] = "__Host-clinic=" + result.cookies["__Host-clinic"]
        return result

    jpeg = b64encode(b"\xff\xd8\xff" + bytes(400 * 1024 - 5) + b"\xff\xd9").decode()
    video = b"\x00\x00\x00\x18ftyp" + bytes(30 * 1024 * 1024 - 8)
    print(int(time.time() * 1000), "START phase users p50_ms p95_ms max_ms status", flush=True)
    for index, (first, size) in enumerate([(1, 10), (11, 25), (36, 50)]):
        ids = range(first, first + size)
        await burst("login", [login(i) for i in ids], {200: size})
        if errors and errors[-1] == "login":
            raise RuntimeError("Login failed")
        for path in ["auth/me", "shifts", "staff/report"]:
            await burst(path, [clients[i].get(path) for i in ids], {200: size})
        data = dict(day=date.today().isoformat(), slot="morning", action="take", target=7000 + index)
        await burst("take", [clients[i].post("shifts", json=data) for i in ids], {200: 1, 409: size - 1})
        inventory = (await clients[first].get("instruments")).json()
        routes = {item["id"]: item for item in inventory["items"]}
        await burst(
            "photos",
            [
                clients[i].post(
                    "instruments",
                    json=dict(
                        instrument=i, source=routes[i]["source"], target=routes[i]["target"], before=jpeg, after=jpeg
                    ),
                )
                for i in ids
            ],
            {200: size},
        )
        await burst("inventory", [clients[i].get("instruments") for i in ids], {200: size})
        await burst(
            "video+reports",
            [
                clients[first].post(
                    "knowledge/articles/1/files?name=test.mp4", content=video, headers={"Content-Type": "video/mp4"}
                ),
                *(clients[i].get("staff/report") for i in ids if i != first),
            ],
            {200: size},
        )
        print("health", (await clients[first].get("health")).json(), flush=True)
    if time.time() % 60 > 57:
        await asyncio.sleep(3)
    await burst(
        "shared-ip",
        [
            clients[1].post("auth/request", json={"phone": "70000009999"}, headers={"X-Forwarded-For": "192.0.2.200"})
            for _ in range(101)
        ],
        {200: 100, 429: 1},
    )
    paths = ("auth/me", "shifts", "staff/report", "instruments", "knowledge")
    start = time.monotonic()
    samples = []
    for cycle in range(20):
        await asyncio.sleep(max(0, start + 3 * cycle - time.monotonic()))
        calls = [clients[i].get(paths[(i + cycle) % len(paths)]) for i in range(36, 86)]
        samples.extend(await burst("mixed", calls, {200: 50}))
    await asyncio.sleep(max(0, start + 60 - time.monotonic()))
    samples.sort()
    print("mixed total", len(samples), "p95_ms", round(samples[949]), "max_ms", round(max(samples)))
    health = (await clients[1].get("health")).json()
    if health["status"] != "ok":
        errors.append("health")
    for client in clients.values():
        await client.aclose()
    await runner.cleanup()
    if errors:
        raise SystemExit(f"Unexpected results: {errors}")


asyncio.run(main())
