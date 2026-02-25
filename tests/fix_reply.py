"""Fix ai_service.py non-order reply: Chinese text, @sender, TaskStatus enum."""
import sys

path = r"d:\pageflux\guanmai\backend\app\services\ai_service.py"

with open(path, "r", encoding="utf-8") as f:
    lines = f.readlines()

# Fix line 383 (index 382): corrupted Chinese -> proper Chinese
lines[382] = '                    task.error_message = f"非订单图片: {classify_reason}"\n'

# Fix line 382 (index 381): FAILED string -> TaskStatus.FAILED
lines[381] = '                    task.status = TaskStatus.FAILED\n'

# Fix lines 387-390: English reply -> Chinese reply with @sender
lines[387] = '                    await notify_wechat_group(\n'
lines[388] = '                        session=task.group_id,\n'
lines[389] = '                        content="这张图片看起来不是订购清单哦~ 如需下单，请发送包含商品名称和数量的图片或文字。",\n'
lines[390] = '                        at=[task.user_id] if task.user_id else None,\n'

with open(path, "w", encoding="utf-8") as f:
    f.writelines(lines)

print("Done - fixed non-order reply block")
# Verify
with open(path, "r", encoding="utf-8") as f:
    new_lines = f.readlines()
for i in range(377, 395):
    print(f"{i+1}: {new_lines[i].rstrip()}")
