# 观麦 AI 订单助手 — API 参考文档

> **Base URL**: `http://localhost:8000`
> **认证方式**: JWT Bearer Token（除 Webhook 和认证 API 外）
> **Swagger 文档**: [http://localhost:8000/docs](http://localhost:8000/docs)

---

## 目录

1. [认证 API](#1-认证-api)
2. [商户管理 API](#2-商户管理-api)
3. [任务/订单 API](#3-任务订单-api)
4. [SKU 管理 API](#4-sku-管理-api)
5. [Webhook API](#5-webhook-api)
6. [其他](#6-其他)

---

## 通用说明

### 认证

需认证的接口请在请求头中携带 JWT Token：

```http
Authorization: Bearer <access_token>
```

Token 通过 `/api/v1/auth/login` 或 `/api/v1/auth/register` 获取。

### 错误响应

所有接口的错误响应格式统一：

```json
{
  "detail": "错误描述信息"
}
```

常见 HTTP 状态码：

| 状态码 | 说明 |
|--------|------|
| 400 | 请求参数错误 |
| 401 | 未认证 / Token 无效 |
| 404 | 资源不存在 |
| 409 | 资源冲突（如用户名已存在） |
| 422 | 请求体验证失败（字段格式错误） |

---

## 1. 认证 API

前缀：`/api/v1/auth`

### 1.1 注册商户

**`POST /api/v1/auth/register`**

注册一个新商户和管理员账号。无需认证。

**请求体**

```json
{
  "merchant_name": "测试商户",
  "username": "admin",
  "password": "123456",
  "display_name": "管理员"
}
```

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| merchant_name | string | ✅ | 2-255字符 | 商户名称 |
| username | string | ✅ | 2-100字符 | 管理员用户名 |
| password | string | ✅ | 6-128字符 | 密码 |
| display_name | string | ✅ | 1-100字符 | 显示名称 |

**响应** `201 Created`

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer"
}
```

---

### 1.2 登录

**`POST /api/v1/auth/login`**

使用用户名和密码登录，返回 JWT Token。无需认证。

**请求体**

```json
{
  "username": "admin",
  "password": "123456"
}
```

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| username | string | ✅ | 2-100字符 | 用户名 |
| password | string | ✅ | 6-128字符 | 密码 |

**响应** `200 OK`

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer"
}
```

**错误** `401 Unauthorized`：用户名或密码错误

---

### 1.3 获取当前用户信息

**`GET /api/v1/auth/me`** 🔒

返回当前登录用户的信息。

**响应** `200 OK`

```json
{
  "id": "f9196b03-a8b4-461e-ad7f-a0447754436e",
  "merchant_id": "6e0aed27-8812-4b80-a91a-1a8e6f9009fc",
  "merchant_name": "测试商户",
  "username": "admin",
  "display_name": "管理员",
  "role": "admin"
}
```

---

## 2. 商户管理 API

前缀：`/api/v1/merchant`，所有接口需**管理员**认证 🔒

### 2.1 列出操作员

**`GET /api/v1/merchant/operators`** 🔒

返回当前商户下所有操作员列表。

**响应** `200 OK`

```json
[
  {
    "id": "uuid",
    "username": "operator1",
    "display_name": "操作员小张",
    "role": "operator",
    "is_active": true,
    "created_at": "2026-02-20T10:00:00"
  }
]
```

---

### 2.2 创建操作员

**`POST /api/v1/merchant/operators`** 🔒

在当前商户下创建新操作员。

**请求体**

```json
{
  "username": "operator1",
  "password": "123456",
  "display_name": "操作员小张"
}
```

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| username | string | ✅ | 2-100字符 | 操作员用户名 |
| password | string | ✅ | 6-128字符 | 密码 |
| display_name | string | ✅ | 1-100字符 | 显示名称 |

**响应** `201 Created`（同 2.1 的单个对象格式）

---

### 2.3 删除操作员

**`DELETE /api/v1/merchant/operators/{user_id}`** 🔒

| 参数 | 位置 | 类型 | 说明 |
|------|------|------|------|
| user_id | path | UUID | 操作员 ID |

**响应** `204 No Content`

---

### 2.4 列出微信群绑定

**`GET /api/v1/merchant/groups`** 🔒

返回当前商户下所有微信群绑定。

**响应** `200 OK`

```json
[
  {
    "id": "uuid",
    "wx_group_id": "echo",
    "wx_group_name": "echo",
    "gm_customer_id": "S3111703",
    "gm_customer_name": "博正托管托育中心",
    "created_at": "2026-02-20T10:00:00"
  }
]
```

---

### 2.5 创建微信群绑定

**`POST /api/v1/merchant/groups`** 🔒

将一个微信群绑定到观麦客户。

**请求体**

```json
{
  "wx_group_id": "echo",
  "wx_group_name": "echo测试群",
  "gm_customer_id": "S3111703",
  "gm_customer_name": "博正托管托育中心"
}
```

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| wx_group_id | string | ✅ | 1-255字符 | 微信群 ID（通常为群名） |
| wx_group_name | string | ❌ | ≤255字符 | 微信群显示名称 |
| gm_customer_id | string | ❌ | ≤100字符 | 观麦客户 ID (sid) |
| gm_customer_name | string | ❌ | ≤255字符 | 客户名称 |

**响应** `201 Created`（同 2.4 的单个对象格式）

**错误** `409 Conflict`：该群已被当前商户绑定

---

### 2.6 删除微信群绑定

**`DELETE /api/v1/merchant/groups/{binding_id}`** 🔒

| 参数 | 位置 | 类型 | 说明 |
|------|------|------|------|
| binding_id | path | UUID | 绑定 ID |

**响应** `204 No Content`

---

## 3. 任务/订单 API

前缀：`/api/v1/tasks`，所有接口需认证 🔒

数据自动按当前用户所属商户隔离。

### 3.1 获取任务统计

**`GET /api/v1/tasks/stats`** 🔒

返回当前商户的任务计数。

**响应** `200 OK`

```json
{
  "total": 15,
  "pending": 3,
  "reviewing": 2,
  "submitted": 0,
  "done": 8,
  "failed": 2
}
```

---

### 3.2 列出任务

**`GET /api/v1/tasks`** 🔒

分页查询任务列表，支持按状态筛选。

**Query 参数**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| status | string | 无 | 按状态筛选：`pending` / `reviewing` / `submitted` / `done` / `failed` |
| page | int | 1 | 页码（≥1） |
| page_size | int | 20 | 每页数量（1-100） |

**响应** `200 OK`

```json
{
  "items": [
    {
      "id": "uuid",
      "source_event_id": "uuid",
      "group_id": "echo",
      "user_id": "echo",
      "message_type": "text",
      "raw_text": "白菜50斤 番茄30斤",
      "raw_media_url": null,
      "ai_result_json": {
        "items": [
          {
            "raw_name": "白菜",
            "quantity": 50.0,
            "unit": "斤",
            "suggest_sku_id": "D1234567",
            "suggest_sku_name": "大白菜",
            "confidence": 0.95,
            "unit_price": 2.5,
            "note": null
          }
        ],
        "raw_text": "白菜50斤 番茄30斤",
        "receive_time": null,
        "receive_date": null
      },
      "human_result_json": null,
      "status": "pending",
      "openapi_order_id": null,
      "error_message": null,
      "created_at": "2026-02-21T17:10:52",
      "updated_at": "2026-02-21T17:10:55"
    }
  ],
  "total": 15,
  "page": 1,
  "page_size": 20
}
```

---

### 3.3 获取单个任务

**`GET /api/v1/tasks/{task_id}`** 🔒

| 参数 | 位置 | 类型 | 说明 |
|------|------|------|------|
| task_id | path | UUID | 任务 ID |

**响应** `200 OK`（同 3.2 的单个 item 格式）

---

### 3.4 手动创建任务

**`POST /api/v1/tasks`** 🔒

通过 API 手动创建任务（用于测试或非微信来源）。

**请求体**

```json
{
  "source_event_id": "550e8400-e29b-41d4-a716-446655440000",
  "group_id": "echo",
  "user_id": "test_user",
  "message_type": "text",
  "raw_text": "白菜50斤",
  "raw_media_url": null,
  "ai_result": null
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| source_event_id | UUID | ✅ | 来源事件 ID（幂等用） |
| group_id | string | ✅ | 群组 ID |
| user_id | string | ✅ | 用户 ID |
| message_type | string | ✅ | `text` 或 `image` |
| raw_text | string | ❌ | 原始文本 |
| raw_media_url | string | ❌ | 图片 URL |
| ai_result | object | ❌ | AI 预解析结果 |

**响应** `201 Created`

---

### 3.5 编辑任务（人工审核）

**`PUT /api/v1/tasks/{task_id}`** 🔒

人工审核修正 AI 的解析结果。

**请求体**

```json
{
  "human_result": {
    "items": [
      {
        "sku_id": "D1234567",
        "sku_name": "大白菜",
        "quantity": 50,
        "unit": "斤",
        "unit_price": 2.5,
        "note": null
      }
    ]
  },
  "status": "reviewing"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| human_result | object | ❌ | 人工修正结果 |
| human_result.items[].sku_id | string | ✅ | 确认的 SKU ID |
| human_result.items[].sku_name | string | ✅ | 确认的 SKU 名称 |
| human_result.items[].quantity | float | ✅ | 确认的数量（>0） |
| human_result.items[].unit | string | ✅ | 确认的单位 |
| human_result.items[].unit_price | float | ❌ | 单价（元） |
| human_result.items[].note | string | ❌ | 备注 |
| status | string | ❌ | 状态变更 |

**响应** `200 OK`

---

### 3.6 确认下单

**`POST /api/v1/tasks/{task_id}/confirm`** 🔒

确认订单并推送到观麦系统。

**请求体**

```json
{
  "human_result": {
    "items": [
      {
        "sku_id": "D1234567",
        "sku_name": "大白菜",
        "quantity": 50,
        "unit": "斤",
        "unit_price": 2.5,
        "note": null
      }
    ]
  },
  "receive_begin_time": "2026-02-22 08:00:00",
  "receive_end_time": "2026-02-22 18:00:00"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| human_result | object | ✅ | 最终确认的订单商品 |
| receive_begin_time | string | ❌ | 收货开始时间 `YYYY-MM-DD HH:MM:SS` |
| receive_end_time | string | ❌ | 收货截止时间 `YYYY-MM-DD HH:MM:SS` |

**响应** `200 OK`

---

## 4. SKU 管理 API

前缀：`/api/v1/sku`

### 4.1 获取观麦客户列表

**`GET /api/v1/sku/gm-customers`**

从观麦 API 获取客户列表，并显示本地同步/绑定状态。

**响应** `200 OK`

```json
{
  "customers": [
    {
      "customer_id": "S3111703",
      "customer_name": "博正托管托育中心",
      "address": "深圳市南山区...",
      "phone": "13800138000",
      "bound_group": "echo",
      "sku_synced_count": 156
    }
  ],
  "total": 42
}
```

---

### 4.2 查看已同步客户 SKU 统计

**`GET /api/v1/sku/customers`**

列出本地 SKU 缓存中有数据的客户 ID 及数量。

**响应** `200 OK`

```json
{
  "customers": [
    { "customer_id": "S3111703", "sku_count": 156 },
    { "customer_id": "S3111704", "sku_count": 89 }
  ],
  "unassigned_count": 0
}
```

---

### 4.3 分页查询 SKU

**`GET /api/v1/sku/list`**

**Query 参数**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| q | string | "" | 搜索关键词（模糊匹配名称） |
| customer_id | string | "" | 按客户 ID 过滤 |
| active_only | bool | true | 只显示启用的 SKU |
| page | int | 1 | 页码 |
| page_size | int | 50 | 每页数量（1-200） |

**响应** `200 OK`

```json
{
  "items": [
    {
      "gm_sku_id": "D1234567",
      "name": "大白菜",
      "aliases": ["白菜", "包菜"],
      "spu_id": "SP001",
      "category_1": "蔬菜",
      "category_2": "叶菜",
      "std_unit": "斤",
      "sale_unit": "斤",
      "sale_ratio": 1.0,
      "sale_price": 2.50,
      "state": 1,
      "is_active": true
    }
  ],
  "total": 156
}
```

---

### 4.4 手动测试 SKU 匹配

**`POST /api/v1/sku/match`**

测试名称匹配算法（3 层：精确 → 包含 → 编辑距离）。

**请求体**

```json
{
  "names": ["白菜", "西红柿", "鸡蛋"]
}
```

**响应** `200 OK`

```json
{
  "results": [
    {
      "raw_name": "白菜",
      "gm_sku_id": "D1234567",
      "sku_name": "大白菜",
      "confidence": 0.8
    },
    {
      "raw_name": "西红柿",
      "gm_sku_id": "D2345678",
      "sku_name": "番茄",
      "confidence": 0.6
    },
    {
      "raw_name": "鸡蛋",
      "gm_sku_id": null,
      "sku_name": null,
      "confidence": 0.0
    }
  ]
}
```

---

### 4.5 从观麦同步 SKU

**`POST /api/v1/sku/sync`**

从观麦 OpenAPI 拉取 SKU 数据写入本地缓存。

**Query 参数**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| customer_id | string | "" | 观麦客户 ID (sid)。留空=全局同步；填写=只同步该客户报价单 |

**响应** `200 OK`

```json
{
  "synced": 156,
  "message": "Synced 156 SKUs for customer S3111703"
}
```

---

### 4.6 从 CSV 导入 SKU

**`POST /api/v1/sku/import-csv`**

通过上传 CSV 文件导入 SKU 数据。

**请求格式**: `multipart/form-data`

| 参数 | 类型 | 说明 |
|------|------|------|
| file | File | CSV 文件（UTF-8 编码） |

**CSV 格式示例**

```csv
gm_sku_id,name,category_1,std_unit,sale_unit,sale_price
D001,大白菜,蔬菜,斤,斤,2.50
D002,番茄,蔬菜,斤,斤,3.00
```

**响应** `200 OK`

```json
{
  "synced": 100,
  "message": "Imported 100 SKUs from CSV"
}
```

---

## 5. Webhook API

前缀：`/api/v1/webhook`，**无需认证**（由外部服务调用）

### 5.1 通用消息接收

**`POST /api/v1/webhook/message`**

直接接收微信消息，支持 `text` 和 `image` 类型。

**请求体**

```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "group_id": "echo",
  "user_id": "张三",
  "message_type": "text",
  "content": "白菜50斤 番茄30斤",
  "media_url": "",
  "timestamp": "2026-02-21T17:10:00+08:00"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| event_id | UUID | ✅ | 事件唯一 ID（用于幂等控制） |
| group_id | string | ✅ | 微信群 ID |
| user_id | string | ✅ | 发送者微信 ID |
| message_type | string | ✅ | `text` 或 `image` |
| content | string | ❌ | 文本消息内容 |
| media_url | string | ❌ | 图片/媒体 URL |
| timestamp | datetime | ✅ | 消息时间戳 ISO8601 |

**响应** `201 Created`

```json
{
  "status": "accepted",
  "task_id": "d290f1ee-6c54-4b01-90e6-d701748f0851",
  "message": "消息已接收，正在处理"
}
```

**重复消息**: `status: "duplicate"`，返回已有 `task_id`

**未绑定群**: `400 Bad Request`

---

### 5.2 Dify 消息接收

**`POST /api/v1/webhook/dify`**

接收 Dify Chatflow HTTP 节点转发的下单消息。

**请求体**（由 Dify HTTP 节点发送）

```json
{
  "message_id": "wfr_xxx",
  "user": "wxbot:echo::张三",
  "query": "白菜50斤 番茄30斤",
  "conversation_id": "conv_xxx"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| message_id | string | ✅ | Dify `sys.workflow_run_id`（用于幂等） |
| user | string | ✅ | 格式 `wxbot:{群名}::{发送人}`，后端解析为 group_id 和 user_id |
| query | string | ✅ | 用户消息内容 |
| conversation_id | string | ❌ | Dify 会话 ID |

**Dify HTTP 节点配置**

```json
{
  "message_id": "{{#sys.workflow_run_id#}}",
  "user": "{{#sys.user_id#}}",
  "query": "{{#sys.query#}}",
  "conversation_id": "{{#sys.conversation_id#}}"
}
```

**响应** `201 Created`

```json
{
  "status": "accepted",
  "task_id": "uuid",
  "message": "订单消息已接收，正在处理"
}
```

**未绑定群**: `status: "skipped"`（不报错，只跳过）

---

### 5.3 Operator 全量消息推送

**`POST /api/v1/webhook/subscription`**

接收 wxbot operator 的全量消息推送（文本 + 图片）。图片以 base64 传输。

**请求体**

```json
{
  "event": "new_message",
  "timestamp": 1708531200,
  "session": "echo",
  "sender": "张三",
  "sender_remark": "张三-采购",
  "source_type": "group",
  "content": "白菜50斤",
  "message_type": "text",
  "image_name": "",
  "image_path": "",
  "image_base64": null
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| event | string | ❌ | 事件类型，默认 `new_message` |
| timestamp | int | ❌ | Unix 时间戳 |
| session | string | ✅ | 会话名（群名） |
| sender | string | ✅ | 发送人昵称 |
| sender_remark | string | ❌ | 发送人备注名 |
| source_type | string | ❌ | 消息来源类型（`friend` / `group`） |
| content | string | ❌ | 文本内容（text 消息）或图片路径（image 消息） |
| message_type | string | ❌ | `text`（默认）或 `image` |
| image_name | string | ❌ | 图片文件名 |
| image_path | string | ❌ | 图片本地路径 |
| image_base64 | string | ❌ | 图片 base64 编码（image 消息必填） |

**图片消息示例**

```json
{
  "event": "new_message",
  "timestamp": 1708531200,
  "session": "echo",
  "sender": "张三",
  "source_type": "group",
  "content": "/path/to/image.jpg",
  "message_type": "image",
  "image_name": "order.jpg",
  "image_base64": "/9j/4AAQSkZJRg..."
}
```

**响应** `201 Created`（同 5.1 格式）

---

## 6. 其他

### 6.1 健康检查

**`GET /health`**

```json
{
  "status": "ok",
  "version": "0.1.0"
}
```

### 6.2 静态文件

**`GET /static/images/{filename}`**

提供上传/保存的图片文件（如微信图片、OCR 原图）。

### 6.3 API 文档

| 地址 | 说明 |
|------|------|
| `GET /docs` | Swagger UI 交互式文档 |
| `GET /redoc` | ReDoc 文档 |

---

## 附录：数据模型

### 任务状态流转

```
pending → reviewing → submitted → done
   ↘                               ↗
    → → → → failed → → → → → → →
```

| 状态 | 说明 |
|------|------|
| `pending` | 新创建，等待 AI 解析 |
| `reviewing` | AI 解析完成，待人工审核 |
| `submitted` | 人工确认，已提交到观麦 |
| `done` | 观麦接单完成 |
| `failed` | 处理失败 |

### SKU 匹配置信度

| 置信度 | 匹配层 | 说明 |
|--------|--------|------|
| 0.95 | 精确匹配 | 名称或别名完全一致 |
| 0.75-0.80 | 包含匹配 | 名称互相包含 |
| 0.50-0.75 | 编辑距离 | Levenshtein 相似度 ≥ 0.4 |
| 0.0 | 未匹配 | 未找到匹配 SKU |
