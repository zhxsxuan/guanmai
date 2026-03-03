"""Test: quota endpoint returns local data."""
import asyncio
import httpx

async def test():
    base = "http://localhost:8000/api/v1"
    async with httpx.AsyncClient(base_url=base, timeout=15) as c:
        r = await c.post("/auth/login", json={"username": "caiyun", "password": "caiyun123"})
        tk = r.json()["access_token"]
        h = {"Authorization": f"Bearer {tk}"}

        r = await c.get("/merchant/quota", headers=h)
        print(f"Quota response: {r.json()}")

asyncio.run(test())
