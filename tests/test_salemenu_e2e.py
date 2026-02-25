"""End-to-end test script for Multiple Salemenus feature.

Simulates:
1. Creating a Merchant, User, and GroupBinding with multiple salemenus.
2. Sending a Dify validate webhook payload and verifying the response.
"""

import asyncio
import os
import sys
import uuid
from pprint import pprint

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", "backend"))

from app.config import settings
from app.database import async_session_factory
from app.models.merchant import Merchant, User, UserRole, GroupBinding
from sqlalchemy import select
import httpx

async def setup_test_data() -> tuple[str, str, str, str]:
    """Setup test merchant and binding, returns IDs."""
    async with async_session_factory() as db:
        # Create Merchant
        m_id = uuid.uuid4()
        merchant = Merchant(id=m_id, name="Test Salemenu Merchant", is_active=True)
        db.add(merchant)
        
        # Create Admin
        u_id = uuid.uuid4()
        admin = User(
            id=u_id,
            merchant_id=m_id,
            username=f"admin_{u_id.hex[:6]}",
            password_hash="fake",
            display_name="Admin",
            role=UserRole.ADMIN
        )
        db.add(admin)

        # We need realistic salemenus from your database that actually have items
        # S20433 has "茼蒿300g" and S182281 has "蔓越莓干"
        salemenus = ["S20433", "S182281"]
        group_id = f"test_group_{m_id.hex[:6]}"
        
        # Create Binding
        binding = GroupBinding(
            merchant_id=m_id,
            wx_group_id=group_id,
            wx_group_name="Test Multiple Salemenus Group",
            gm_customer_id="S003386", # Fallback to S003386
            salemenu_ids=salemenus
        )
        db.add(binding)
        await db.commit()
        
        return str(m_id), group_id, salemenus[0], salemenus[1]

from sqlalchemy import delete

async def cleanup_test_data(merchant_id: str):
    async with async_session_factory() as db:
        m_uuid = uuid.UUID(merchant_id)
        # Delete children first to strictly avoid FK constraints
        await db.execute(delete(User).where(User.merchant_id == m_uuid))
        await db.execute(delete(GroupBinding).where(GroupBinding.merchant_id == m_uuid))
        # Delete merchant
        await db.execute(delete(Merchant).where(Merchant.id == m_uuid))
        await db.commit()

async def run_test():
    print("1. Creating isolated test merchant and group binding with multiple salemenu_ids...")
    m_id, group_id, sale1, sale2 = await setup_test_data()
    print(f"   Created group '{group_id}' bound to salemenus: {sale1}, {sale2}")
    
    try:
        # Give API a moment if needed
        await asyncio.sleep(1)
        
        # Test 1: Item from Salemenu 1 ("茼蒿300g")
        print(f"\n2. Testing Dify Validation for item in {sale1} ('茼蒿')...")
        payload1 = {
            "query": "大白菜50斤，茼蒿2包",
            "inputs": {},
            "response_mode": "blocking",
            "user": f"wxbot:{group_id}::TestUser",
            "conversation_id": "",
            "message_id": "test_msg_1"
        }
        
        from httpx import ASGITransport
        from app.main import app
        
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/api/v1/webhook/dify/validate", json=payload1)
            print(f"   Response Code: {resp.status_code}")
            print(f"   Response Body: {resp.text}")
            result1 = resp.json()
            for item in result1.get("parsed_items", []):
                print(f"      - {item['raw_name']}: SKU={item['suggest_sku_id']}, Conf={item['confidence']}")
            print(f"   Is Valid: {result1.get('is_valid')}")
            
        # Test 2: Item from Salemenu 2 ("蔓越莓干")
        print(f"\n3. Testing Dify Validation for item in {sale2} ('蔓越莓干')...")
        payload2 = {
            "query": "来十包蔓越莓干",
            "inputs": {},
            "response_mode": "blocking",
            "user": f"wxbot:{group_id}::TestUser",
            "conversation_id": "",
            "message_id": "test_msg_2"
        }
        
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/api/v1/webhook/dify/validate", json=payload2)
            print(f"   Response Code: {resp.status_code}")
            print(f"   Response Body: {resp.text}")
            result2 = resp.json()
            for item in result2.get("parsed_items", []):
                 print(f"      - {item['raw_name']}: SKU={item['suggest_sku_id']}, Conf={item['confidence']}")
            print(f"   Is Valid: {result2.get('is_valid')}")

        # Test 3: Unlisted item (Should fail/low confidence)
        print(f"\n4. Testing Dify Validation for unlisted item ('澳洲龙虾')...")
        payload3 = {
            "query": "来十只澳洲大龙虾",
            "inputs": {},
            "response_mode": "blocking",
            "user": f"wxbot:{group_id}::TestUser",
            "conversation_id": "",
            "message_id": "test_msg_3"
        }
        
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/api/v1/webhook/dify/validate", json=payload3)
            print(f"   Response Code: {resp.status_code}")
            print(f"   Response Body: {resp.text}")
            result3 = resp.json()
            for item in result3.get("parsed_items", []):
                 print(f"      - {item['raw_name']}: SKU={item['suggest_sku_id']}, Conf={item['confidence']}")
            print(f"   Is Valid: {result3.get('is_valid')}")
            print(f"   Retry Prompt: {result3.get('reply_suggest')}")

    finally:
        print("\n5. Cleaning up test merchant database entries...")
        await cleanup_test_data(m_id)
        print("Done.")

if __name__ == "__main__":
    asyncio.run(run_test())
