"""Check latest tasks and backend error for AI parsing debug."""
import json
import urllib.request

BASE = "http://localhost:8000/api/v1"

# Login
token = json.loads(urllib.request.urlopen(urllib.request.Request(
    f"{BASE}/auth/login",
    data=json.dumps({"username": "admin1", "password": "test123"}).encode(),
    headers={"Content-Type": "application/json"}
)).read().decode())["access_token"]

# List tasks
resp = urllib.request.urlopen(urllib.request.Request(
    f"{BASE}/tasks",
    headers={"Authorization": f"Bearer {token}"}
)).read().decode()
tasks = json.loads(resp)

for t in tasks["items"]:
    ai = t.get("ai_result_json")
    has_ai = "YES" if ai and ai.get("items") else "no"
    err = t.get("error_message") or ""
    text = (t.get("raw_text") or "")[:40]
    print(f"id={t['id'][:8]}  status={t['status']}  ai={has_ai}  err={err}  text={text}")
