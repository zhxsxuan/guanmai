"""End-to-end test for AI parsing via webhook."""
import json
import time
import urllib.request
import uuid

BASE = "http://localhost:8000/api/v1"

# 1. Send webhook message
event_id = str(uuid.uuid4())
msg = json.dumps({
    "event_id": event_id,
    "group_id": "test_group_001",
    "user_id": "wx_user_test",
    "message_type": "text",
    "content": "土豆50斤 番茄30斤 青菜20把 鸡蛋5箱",
    "media_url": "",
    "timestamp": "2026-02-13T08:25:00+08:00",
}).encode()
req = urllib.request.Request(
    f"{BASE}/webhook/message", data=msg,
    headers={"Content-Type": "application/json"}
)
resp = json.loads(urllib.request.urlopen(req).read().decode())
task_id = resp["task_id"]
print(f"Task created: {task_id}")

# 2. Wait for async AI parsing
print("Waiting 15s for AI parsing...")
time.sleep(15)

# 3. Login and fetch the task
token_data = json.loads(urllib.request.urlopen(urllib.request.Request(
    f"{BASE}/auth/login",
    data=json.dumps({"username": "admin1", "password": "test123"}).encode(),
    headers={"Content-Type": "application/json"}
)).read().decode())
token = token_data["access_token"]

task_resp = urllib.request.urlopen(urllib.request.Request(
    f"{BASE}/tasks/{task_id}",
    headers={"Authorization": f"Bearer {token}"}
)).read().decode()
task = json.loads(task_resp)

print(f"Status: {task['status']}")
print("AI Result:")
ai = task.get("ai_result_json")
if ai:
    print(json.dumps(ai, indent=2, ensure_ascii=False))
else:
    print("  (empty - check backend logs)")
