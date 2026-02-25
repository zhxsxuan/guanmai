"""Check SKU database and group binding state."""
import httpx
import json
import sys

BASE = "http://localhost:8000"

r = httpx.post(f"{BASE}/api/v1/auth/login", json={"username": "testadmin", "password": "test123456"})
token = r.json()["access_token"]
h = {"Authorization": f"Bearer {token}"}

# Groups
print("=== Group Bindings ===")
g = httpx.get(f"{BASE}/api/v1/merchant/groups", headers=h)
for grp in g.json():
    print(json.dumps(grp, ensure_ascii=False, indent=2))

# SKUs
print("\n=== SKUs ===")
s = httpx.get(f"{BASE}/api/v1/sku/?page_size=5", headers=h)
data = s.json()
if isinstance(data, dict):
    print(f"Total: {data.get('total', '?')}")
    for item in data.get("items", [])[:5]:
        print(f"  {item.get('sku_id','?')} - {item.get('sku_name','?')}")
elif isinstance(data, list):
    print(f"Count: {len(data)}")
    for item in data[:5]:
        print(f"  {item.get('sku_id','?')} - {item.get('sku_name','?')}")
else:
    print(f"Response: {str(data)[:500]}")

# Check the task AI result for suggest_sku fields
print("\n=== Task AI Result (date_groups[0]) ===")
t = httpx.get(f"{BASE}/api/v1/tasks/7ff8285f-42b9-46ba-984c-ac44e52b7bf9", headers=h)
task = t.json()
ai = task.get("ai_result_json", {})
dg = ai.get("date_groups", [])
if dg:
    g0 = dg[0]
    print(f"Group: {g0.get('receive_date')} / {g0.get('store_name')}")
    for item in g0.get("items", []):
        print(f"  raw={item.get('raw_name')}  suggest_sku_id={item.get('suggest_sku_id')}  suggest_sku_name={item.get('suggest_sku_name')}  confidence={item.get('confidence')}")
else:
    items = ai.get("items", [])
    for item in items[:5]:
        print(f"  raw={item.get('raw_name')}  suggest_sku_id={item.get('suggest_sku_id')}  confidence={item.get('confidence')}")
