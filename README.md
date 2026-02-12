# 观麦 AI 智能订单助手 (Guanmai AI Order Assistant)

基于 AI 的智能订单结构化处理与人工审核系统（MVP 版本）。

## 核心能力

- **订单识别与结构化**：接收文本/图片消息，通过 OCR + LLM 生成预订单
- **SKU 智能匹配**：基于报价单的商品名称模糊匹配
- **人工审核后台**：Web 端任务列表、编辑、确认下单
- **观麦 OpenAPI 对接**：创建订单、查询商品/报价单

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12 · FastAPI · Pydantic V2 · SQLAlchemy 2.0 · Alembic |
| 前端 | TypeScript (strict) · Next.js · React · Ant Design |
| 数据库 | PostgreSQL 16 |
| 缓存/队列 | Redis 7 |
| 容器化 | Docker Compose |

## 快速开始

### 1. 启动基础设施

```bash
docker compose up -d
```

### 2. 启动后端

```bash
cd backend
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 3. 启动前端

```bash
cd frontend
npm install
npm run dev
```

## 项目结构

```
guanmai/
├── docs/          # 项目文档
├── backend/       # Python FastAPI 后端
├── frontend/      # Next.js 前端
└── docker-compose.yml
```

## 文档

- [实施计划](docs/implementation_plan.md)
- [API 设计](docs/api_design.md)
