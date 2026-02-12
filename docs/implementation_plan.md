# 观麦 AI 智能订单助手 — 实施计划

> 详细实施计划请参见 AI 生成的规划文档。此文件为项目源码中保留的文档副本。

## 开发策略

Phase 1: 项目初始化 + 审核后台
Phase 2: Webhook + AI 解析 (OCR/LLM 可切换 Provider)
Phase 3: SKU 映射服务
Phase 4: 观麦 OpenAPI 集成 + 全链路联调

## 技术栈

- 后端: Python · FastAPI · Pydantic V2 · SQLAlchemy 2.0
- 前端: TypeScript (strict) · Next.js · Ant Design
- 数据库: PostgreSQL · Redis
- OCR/LLM: 可配置 Provider 模式
