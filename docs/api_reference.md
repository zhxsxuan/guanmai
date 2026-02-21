# 观麦 AI 智能订单助手 — API 参考 & 系统架构

> 更新时间: 2026-02-20

---

## 系统架构

```
┌──────────┐    UIAutomation     ┌───────────────┐
│  PC 微信  │ ◄──── 读取/发送 ──── │  wxauto 机器人  │
│ (群聊消息) │                     │  (Python)      │
└──────────┘                     └──────┬────────┘
                                        │ 所有消息发给 Dify
                                        ↓
                              ┌──────────────────┐
                              │  Dify Chatflow    │
                              │  (AI 意图分类)     │
                              ├──────────────────┤
                              │ 下单 → HTTP请求    │──→ 我们的 /webhook/message
                              │ 咨询 → HTTP请求    │──→ 我们的 /sku/search [待开发]
                              │ 闲聊 → LLM回复     │
                              └──────────────────┘
                                        │
                                        ↓
┌─────────────────────────────────────────────────────────────────┐
│                  我们的后端 (FastAPI)                              │
│  /api/v1/webhook/*   ← Dify 调用（接收订单）                      │
│  /api/v1/tasks/*     ← 前端调用（任务审核）                       │
│  /api/v1/sku/*       ← 前端/Dify 调用（SKU 管理/查询）            │
│  /api/v1/auth/*      ← 前端调用（登录注册）                       │
│  /api/v1/merchant/*  ← 前端调用（商户管理）                       │
│                                  │                              │
│                    confirm_task   │                              │
│                                  ↓                              │
│                         观麦 OpenAPI                             │
│                    POST /order/create/1.0                       │
└─────────────────────────────────────────────────────────────────┘
                                        ↑
┌─────────────────────────────────────────────────────────────────┐
│              前端 (Next.js + Ant Design)                         │
│  /login          登录                                            │
│  /register       注册                                            │
│  /               Dashboard (任务统计)                             │
│  /tasks          任务列表                                         │
│  /tasks/[id]     任务审核 → 确认下单                               │
│  /sku            SKU 管理                                        │
│  /settings       设置 (群绑定)                                    │
└─────────────────────────────────────────────────────────────────┘
```

---

## API 列表总览

| 模块 | 前缀 | 端点数 | 认证 | 调用方 |
|---|---|---|---|---|
| 认证 | `/api/v1/auth` | 3 | 部分 | 前端 |
| 商户管理 | `/api/v1/merchant` | 5 | JWT | 前端 |
| 审核任务 | `/api/v1/tasks` | 6 | JWT | 前端 |
| Webhook | `/api/v1/webhook` | 1 | 无 | Dify / wxauto |
| SKU | `/api/v1/sku` | 4 | 无 | 前端 / Dify |

---

## 认证模块 `/api/v1/auth`

### POST `/auth/register` — 商户注册

```json
// Request
{
    "merchant_name": "张三蔬菜批发",
    "username": "admin",
    "password": "123456",
    "display_name": "管理员"
}

// Response 201
{
    "access_token": "eyJhbGciOi..."
}
```

### POST `/auth/login` — 登录

```json
// Request
{ "username": "admin", "password": "123456" }

// Response 200
{ "access_token": "eyJhbGciOi..." }
```

### GET `/auth/me` — 获取当前用户 🔒

```json
// Response 200
{
    "id": "uuid",
    "merchant_id": "uuid",
    "merchant_name": "张三蔬菜批发",
    "username": "admin",
    "display_name": "管理员",
    "role": "admin"
}
```

---

## 商户管理 `/api/v1/merchant` 🔒

### GET `/merchant/operators` — 操作员列表

### POST `/merchant/operators` — 创建操作员 (仅管理员)

```json
// Request
{ "username": "op1", "password": "123456", "display_name": "操作员小王" }
```

### DELETE `/merchant/operators/{user_id}` — 删除操作员

### GET `/merchant/groups` — 群绑定列表

```json
// Response 200
[
    {
        "id": "uuid",
        "wx_group_id": "订单群1",
        "wx_group_name": "张三的订单群",
        "gm_customer_id": "C001",
        "gm_customer_name": "张三餐厅",
        "created_at": "2026-02-19T10:00:00"
    }
]
```

### POST `/merchant/groups` — 创建群绑定 (仅管理员)

```json
// Request
{
    "wx_group_id": "订单群1",
    "wx_group_name": "张三的订单群",
    "gm_customer_id": "C001",
    "gm_customer_name": "张三餐厅"
}
```

### DELETE `/merchant/groups/{binding_id}` — 删除群绑定

---

## Webhook `/api/v1/webhook` (无需认证)

### POST `/webhook/message` — 接收微信消息

**调用方**: Dify Chatflow 的 HTTP 请求节点 / wxauto 机器人

```json
// Request
{
    "event_id": "550e8400-e29b-41d4-a716-446655440000",
    "group_id": "订单群1",
    "user_id": "张三",
    "message_type": "text",
    "content": "白菜50斤 萝卜30斤",
    "media_url": "",
    "timestamp": "2026-02-20T12:00:00+08:00"
}

// Response 201
{
    "status": "accepted",
    "task_id": "uuid",
    "message": "消息已接收，正在处理"
}
```

**特性**:
- `event_id` 幂等控制，重复消息返回已有任务
- 入库即返回，AI 解析在后台异步执行
- 自动检查群绑定，未绑定的群返回 400

**内部流程**:
```
收到消息 → 幂等检查 → 群绑定检查 → 入库 → 异步 AI 解析
                                              ↓
                                    OCR(图片) + LLM 解析
                                              ↓
                                    SKU 匹配 (按客户隔离)
                                              ↓
                                    更新任务 ai_result_json
```

---

## 审核任务 `/api/v1/tasks` 🔒

### GET `/tasks/stats` — 任务统计

```json
// Response 200
{
    "pending": 5,
    "reviewing": 2,
    "submitted": 3,
    "done": 10,
    "failed": 1
}
```

### GET `/tasks` — 任务列表

```
参数: status (可选), page (默认1), page_size (默认20)
```

```json
// Response 200
{
    "items": [
        {
            "id": "uuid",
            "source_event_id": "uuid",
            "group_id": "订单群1",
            "user_id": "张三",
            "message_type": "text",
            "raw_text": "白菜50斤 萝卜30斤",
            "ai_result_json": {
                "items": [
                    {
                        "raw_name": "白菜",
                        "quantity": 50,
                        "unit": "斤",
                        "suggest_sku_id": "SKU001",
                        "suggest_sku_name": "大白菜",
                        "confidence": 0.92,
                        "note": null
                    }
                ],
                "raw_text": "白菜50斤 萝卜30斤",
                "receive_time": "明天",
                "receive_date": "2026-02-21"
            },
            "human_result_json": null,
            "status": "pending",
            "openapi_order_id": null,
            "error_message": null,
            "created_at": "2026-02-20T12:00:00",
            "updated_at": "2026-02-20T12:00:05"
        }
    ],
    "total": 1,
    "page": 1,
    "page_size": 20
}
```

### GET `/tasks/{task_id}` — 任务详情

### POST `/tasks` — 创建任务 (测试用)

### PUT `/tasks/{task_id}` — 更新任务 (人工审核)

```json
// Request
{
    "human_result": {
        "items": [
            { "sku_id": "SKU001", "sku_name": "大白菜", "quantity": 50, "unit": "斤", "note": null }
        ]
    },
    "status": "reviewing"
}
```

### POST `/tasks/{task_id}/confirm` — 确认下单 🔴 关键

```json
// Request
{
    "human_result": {
        "items": [
            { "sku_id": "SKU001", "sku_name": "大白菜", "quantity": 50, "unit": "斤" },
            { "sku_id": "SKU002", "sku_name": "白萝卜", "quantity": 30, "unit": "斤" }
        ]
    },
    "receive_begin_time": "2026-02-21 06:00:00",
    "receive_end_time": "2026-02-21 22:00:00"
}

// Response 200: 成功
{ "status": "submitted", "openapi_order_id": "GM20260221001", ... }

// Response 200: 失败
{ "status": "failed", "error_message": "该群未绑定观麦客户 ID", ... }
```

**内部流程**:
```
保存人工结果 → 查 GroupBinding → 组装 products
  → 计算收货时间 (前端传入 > AI提取 > 默认下一天)
    → 调观麦 order/create API
      → 成功: status=submitted, 记录 order_id
      → 失败: status=failed, 记录 error_message
```

---

## SKU 管理 `/api/v1/sku`

### GET `/sku` — SKU 列表

```
参数: q (搜索关键词), active_only (默认true), page, page_size
```

### POST `/sku/match` — SKU 名称匹配

```json
// Request
{ "names": ["白菜", "萝卜", "西红柿"] }

// Response 200
{
    "results": [
        { "raw_name": "白菜", "gm_sku_id": "SKU001", "sku_name": "大白菜", "confidence": 0.92 },
        { "raw_name": "萝卜", "gm_sku_id": "SKU002", "sku_name": "白萝卜", "confidence": 0.88 },
        { "raw_name": "西红柿", "gm_sku_id": null, "sku_name": null, "confidence": 0.0 }
    ]
}
```

### POST `/sku/sync` — 从观麦同步 SKU

```
参数: customer_id (可选, 按客户同步)
```

### POST `/sku/import-csv` — CSV 导入 SKU

---

## 任务状态流转

```
PENDING → REVIEWING → SUBMITTED → DONE
              ↓            ↓
           FAILED       FAILED
```

| 状态 | 含义 | 触发 |
|---|---|---|
| `pending` | AI 解析完成，等待人工审核 | webhook 创建 |
| `reviewing` | 操作员正在编辑 | 前端保存 |
| `submitted` | 已推送到观麦 | confirm_task 成功 |
| `done` | 订单完成 | [预留] |
| `failed` | 下单失败 | API 报错/未绑定客户 |

---

## 环境变量

```env
# 数据库
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/guanmai

# JWT
JWT_SECRET_KEY=xxx
JWT_ALGORITHM=HS256
JWT_EXPIRE_HOURS=168

# LLM (订单解析)
LLM_API_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=sk-xxx
LLM_MODEL=deepseek-chat

# OCR
OCR_PROVIDER=ali_ocr
ALI_OCR_ACCESS_KEY_ID=xxx
ALI_OCR_ACCESS_KEY_SECRET=xxx

# 观麦 OpenAPI
GM_APPID=xxx
GM_SECRET=xxx
GM_API_BASE_URL=https://openapi.guanmai.cn

# Dify (上下文)
USE_DIFY=true
DIFY_API_BASE_URL=http://network.jancsitech.net:1210/v1
DIFY_API_KEY=app-xxx
```
