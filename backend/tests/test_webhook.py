"""Quick webhook test script."""
import json
import urllib.request
import urllib.error
import uuid

BASE = "http://localhost:8000/api/v1"

# Test 1: Unbound group -> 400
print("=== Test 1: Unbound group ===")
try:
    data = json.dumps({
        "event_id": str(uuid.uuid4()),
        "group_id": "unknown_group",
        "user_id": "user1",
        "message_type": "text",
        "content": "potato 50kg",
        "media_url": "",
        "timestamp": "2026-02-13T07:50:00+08:00",
    }).encode()
    req = urllib.request.Request(
        f"{BASE}/webhook/message", data=data,
        headers={"Content-Type": "application/json"}
    )
    urllib.request.urlopen(req)
except urllib.error.HTTPError as e:
    print(f"  Status: {e.code}")
    body = json.loads(e.read().decode())
    print(f"  Detail: {body.get('detail', '')}")

# Setup: Login and bind a group
print("\n=== Setup: Login + Bind group ===")
login_data = json.dumps({"username": "admin1", "password": "test123"}).encode()
req = urllib.request.Request(
    f"{BASE}/auth/login", data=login_data,
    headers={"Content-Type": "application/json"}
)
token = json.loads(urllib.request.urlopen(req).read().decode())["access_token"]

bind_data = json.dumps({"wx_group_id": "test_group_001", "wx_group_name": "Test Group"}).encode()
req = urllib.request.Request(
    f"{BASE}/merchant/groups", data=bind_data,
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
)
try:
    bind_resp = json.loads(urllib.request.urlopen(req).read().decode())
    print(f"  Bound: {bind_resp['wx_group_id']}")
except urllib.error.HTTPError as e:
    body = json.loads(e.read().decode())
    print(f"  Already bound: {body.get('detail', '')}")

# Test 2: Valid message -> 201
print("\n=== Test 2: Valid message ===")
event_id = str(uuid.uuid4())
msg_data = json.dumps({
    "event_id": event_id,
    "group_id": "test_group_001",
    "user_id": "wx_user_abc",
    "message_type": "text",
    "content": "土豆50斤 番茄30斤",
    "media_url": "",
    "timestamp": "2026-02-13T07:50:00+08:00",
}).encode()
req = urllib.request.Request(
    f"{BASE}/webhook/message", data=msg_data,
    headers={"Content-Type": "application/json"}
)
resp = json.loads(urllib.request.urlopen(req).read().decode())
print(f"  Status: {resp['status']}")
print(f"  Task ID: {resp['task_id']}")

# Test 3: Same event_id -> idempotent
print("\n=== Test 3: Idempotent (same event_id) ===")
req = urllib.request.Request(
    f"{BASE}/webhook/message", data=msg_data,
    headers={"Content-Type": "application/json"}
)
resp2 = json.loads(urllib.request.urlopen(req).read().decode())
print(f"  Status: {resp2['status']}")
print(f"  Same task: {resp2['task_id'] == resp['task_id']}")
print(f"  Message: {resp2['message']}")
