import asyncio
import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "backend"))

from app.services.guanmai_client import get_guanmai_client

async def main():
    client = get_guanmai_client()
    try:
        endpoints_to_probe = [
            "/salemenu/list/1.0",
            "/salemenu/list/2.0",
            "/product/salemenu/list/1.0",
            "/customer/salemenu/list/1.0",
            "/station/salemenu/list/1.0"
        ]
        
        for ep in endpoints_to_probe:
            print(f"\n--- Probing POST {ep} ---")
            try:
                # Many Guanmai APIs use POST even for list fetching
                res = await client._post(ep, data={"offset": 0, "limit": 10})
                print("SUCCESS:", res)
            except Exception as e:
                print("FAILED:", e)
                
    except Exception as e:
        print(f"Top level error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
