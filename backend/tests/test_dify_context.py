"""Test: fetch Dify conversation history for user wxbot:echo::echo."""
import httpx

BASE = "http://network.jancsitech.net:1210/v1"
KEY = "app-TnqYPEYUPomIRqOfmy7sMBuB"
USER = "wxbot:echo::echo"
HEADERS = {"Authorization": f"Bearer {KEY}"}

# 1. List conversations
r = httpx.get(f"{BASE}/conversations", headers=HEADERS,
              params={"user": USER, "limit": 3, "sort_by": "-updated_at"}, timeout=10)
print(f"Conversations status: {r.status_code}")
data = r.json()
convs = data.get("data", [])
print(f"Found {len(convs)} conversations")

if not convs:
    print("No conversations found!")
else:
    conv_id = convs[0]["id"]
    print(f"Latest conv: {conv_id}")

    # 2. Get messages
    r2 = httpx.get(f"{BASE}/messages", headers=HEADERS,
                   params={"conversation_id": conv_id, "user": USER, "limit": 10}, timeout=10)
    print(f"Messages status: {r2.status_code}")
    msgs = r2.json().get("data", [])
    print(f"Found {len(msgs)} messages")
    for m in reversed(msgs):
        q = (m.get("query") or "").strip()
        a = (m.get("answer") or "").strip()
        if q:
            print(f"  USER: {q}")
        if a:
            print(f"  BOT:  {a[:80]}")
