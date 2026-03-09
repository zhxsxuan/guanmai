
-- 创建数据库（用 postgres 超级用户执行）
-- 先用 psql 连接默认库
CREATE USER guanmai WITH PASSWORD 'guanmai_prod_2026';
CREATE DATABASE guanmai_order OWNER guanmai ENCODING 'UTF8';
GRANT ALL PRIVILEGES ON DATABASE guanmai_order TO guanmai;

-- 然后切换到新库 guanmai_order

-- 创建所有表（连接 guanmai_order 库后执行）

-- 确保 uuid 扩展
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. merchants (商户表) 
CREATE TABLE merchants (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(255)  NOT NULL,                    -- 商户名称
    gm_station_id   VARCHAR(100),                              -- 观麦站点 ID
    gm_group_id     VARCHAR(100)  UNIQUE,                      -- 观麦 group_id (SSO 关联键)
    gm_appid        VARCHAR(200),                              -- 观麦 OpenAPI AppID
    gm_secret       VARCHAR(200),                              -- 观麦 OpenAPI Secret
    gm_api_token    VARCHAR(500),                              -- 观麦 API Token
    yjy_access_key  VARCHAR(200),                              -- 有机云账号 (accessKey)
    yjy_access_secret VARCHAR(200),                            -- 有机云密码 (accessSecret)
    yjy_robot_key   VARCHAR(200),                              -- 有机云机器人 robotKey
    quota_used      INTEGER       NOT NULL DEFAULT 0,          -- AI 订单已使用条目数
    total_quota     INTEGER       NOT NULL DEFAULT 1000,       -- AI 订单总额度
    is_active       BOOLEAN       NOT NULL DEFAULT TRUE,       -- 是否启用
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);

--  2. users (用户表) 
-- 角色: admin / operator / super_admin
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id     UUID          NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    username        VARCHAR(100)  NOT NULL,                     -- 登录用户名
    password_hash   VARCHAR(255)  NOT NULL,                    -- 密码哈希 (bcrypt)
    display_name    VARCHAR(100)  NOT NULL,                    -- 显示名称
    role            VARCHAR(20)   NOT NULL DEFAULT 'OPERATOR', -- ADMIN / OPERATOR / SUPER_ADMIN
    is_active       BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_users_merchant ON users (merchant_id);
CREATE UNIQUE INDEX uq_users_merchant_username ON users (merchant_id, username);

-- 3. group_bindings (微信群绑定表) 
CREATE TABLE group_bindings (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id         UUID          NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    wx_group_id         VARCHAR(255)  NOT NULL,                -- 微信群 wxid (如 123@chatroom)
    wx_group_name       VARCHAR(255)  NOT NULL DEFAULT '',     -- 微信群名称 (仅作展示)
    gm_customer_id      VARCHAR(100),                          -- 观麦客户 ID
    gm_customer_name    VARCHAR(255),                          -- 观麦客户名称
    salemenu_ids        JSONB,                                 -- 绑定的报价单 ID 列表
    store_mappings      JSONB,                                 -- 门店别名到观麦客户ID映射
    reviewer_user_ids   JSONB,                                 -- 绑定的审核员 User ID 列表
    created_at          TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_group_bindings_merchant ON group_bindings (merchant_id);
CREATE UNIQUE INDEX uq_group_bindings_merchant_wx_group ON group_bindings (merchant_id, wx_group_id);

-- 4. order_tasks (订单任务表) 
CREATE TABLE order_tasks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_event_id     UUID          NOT NULL UNIQUE,         -- 来源事件ID（幂等键）
    merchant_id         UUID          NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    group_id            VARCHAR(255)  NOT NULL,                -- 群组ID
    user_id             VARCHAR(255)  NOT NULL,                -- 用户ID
    message_type        VARCHAR(10)   NOT NULL,                -- 消息类型: text / image
    raw_text            TEXT,                                  -- 原始文本
    raw_media_url       TEXT,                                  -- 原始图片URL
    ai_result_json      JSONB,                                 -- AI 解析结果
    human_result_json   JSONB,                                 -- 人工修正结果
    status              VARCHAR(20)   NOT NULL DEFAULT 'pending',  -- pending / done / failed
    openapi_order_id    JSONB,                                 -- 观麦订单号
    error_message       TEXT,                                  -- 错误信息
    created_at          TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_tasks_status ON order_tasks (status);
CREATE INDEX idx_tasks_created ON order_tasks (created_at);
CREATE INDEX idx_tasks_merchant ON order_tasks (merchant_id);

-- 5. sku_cache (商品 SKU 缓存表) 
CREATE TABLE sku_cache (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id         UUID,                                  -- 所属商户 ID
    gm_sku_id           VARCHAR(100)  NOT NULL,                -- 观麦 SKU ID
    gm_customer_id      VARCHAR(100)  NOT NULL DEFAULT '',     -- 所属客户 ID
    name                VARCHAR(255)  NOT NULL,                -- 标准商品名
    aliases             JSONB         DEFAULT '[]'::jsonb,     -- 别名列表
    spu_id              VARCHAR(100),                          -- SPU ID
    category_1          VARCHAR(100),                          -- 一级分类 ID
    category_2          VARCHAR(100),                          -- 二级分类 ID
    pinlei_id           VARCHAR(100),                          -- 品类 ID
    std_unit            VARCHAR(50),                           -- 标准单位
    sale_unit           VARCHAR(50),                           -- 销售单位
    sale_ratio          FLOAT,                                 -- 销售比例（销售单位/标准单位）
    sale_price          FLOAT,                                 -- 销售单价
    std_sale_price      FLOAT,                                 -- 标准销售单价
    salemenu_id         VARCHAR(100),                          -- 报价单 ID
    spec_id             VARCHAR(100),                          -- 规格 ID
    state               INTEGER,                               -- 观麦状态 (1=启用)
    weighing            INTEGER,                               -- 是否称重 (1=是)
    is_price_timing     INTEGER,                               -- 是否时价
    sale_num_least      FLOAT,                                 -- 最低起订量
    origin_place        VARCHAR(255),                          -- 产地
    image_url           TEXT,                                  -- 商品图片 URL
    description         TEXT,                                  -- 商品备注
    is_active           BOOLEAN       NOT NULL DEFAULT TRUE,
    synced_at           TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_sku_cache_name ON sku_cache (name);
CREATE INDEX idx_sku_cache_active ON sku_cache (is_active);
CREATE INDEX idx_sku_cache_merchant ON sku_cache (merchant_id);
CREATE UNIQUE INDEX uq_sku_cache_sku_customer_merchant ON sku_cache (gm_sku_id, gm_customer_id, merchant_id);

-- 6. chat_messages (对话记录表) 
CREATE TABLE chat_messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id     UUID,                                      -- 所属商户 ID
    group_id        VARCHAR(255)  NOT NULL,                    -- 群组ID
    user_id         VARCHAR(255)  NOT NULL,                    -- 用户ID
    role            VARCHAR(20)   NOT NULL,                    -- 角色: user / assistant
    content         TEXT          NOT NULL,                    -- 消息内容
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_chat_merchant_group_user ON chat_messages (merchant_id, group_id, user_id);
CREATE INDEX idx_chat_created ON chat_messages (created_at);

-- 7. historical_orders (历史订单表) 
CREATE TABLE historical_orders (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id         UUID          NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    gm_order_id         VARCHAR(100)  NOT NULL,                -- 观麦订单号
    customer_id         VARCHAR(100),                          -- 观麦客户 ID
    customer_name       VARCHAR(255),                          -- 客户名称
    order_data          JSONB,                                 -- 订单原始数据
    order_details       JSONB,                                 -- 订单明细 SKU 列表
    total_price         FLOAT,                                 -- 订单总价
    status              INTEGER,                               -- 观麦订单状态码
    receive_date        VARCHAR(20),                           -- 收货日期
    order_created_at    TIMESTAMPTZ,                           -- 观麦端下单时间
    synced_at           TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX ix_historical_orders_merchant_gm ON historical_orders (merchant_id, gm_order_id);
CREATE INDEX ix_historical_orders_receive_date ON historical_orders (merchant_id, receive_date);

-- 8. prompt_templates (Prompt 模板表) 
CREATE TABLE prompt_templates (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id         UUID          NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    group_binding_id    UUID          REFERENCES group_bindings(id) ON DELETE SET NULL,
    name                VARCHAR(255)  NOT NULL,                -- 模板名称
    prompt_type         VARCHAR(20)   NOT NULL,                -- parsing / agent
    content             TEXT          NOT NULL DEFAULT '',      -- 自定义 Prompt 内容
    is_active           BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_prompt_templates_merchant ON prompt_templates (merchant_id);
CREATE INDEX idx_prompt_templates_group ON prompt_templates (group_binding_id);

-- Alembic 版本追踪表 
CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
-- 插入当前最新的 migration 版本号
INSERT INTO alembic_version (version_num) VALUES ('a1b2c3d4e5f6');


-- 第三步：创建超级管理员
-- 密码哈希对应明文: admin123

DO $$
DECLARE
    v_merchant_id UUID;
BEGIN
    INSERT INTO merchants (id, name, is_active, created_at)
    VALUES (gen_random_uuid(), '观麦科技', TRUE, NOW())
    RETURNING id INTO v_merchant_id;

    INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, created_at)
    VALUES (
        gen_random_uuid(),
        v_merchant_id,
        'superadmin',
        '$2b$12$LJ3m4yPnKmJfXjGHY9jCOOUlDfU4pNi5e0Jl.RkGqC5u8jWKq5Iqe',
        '超级管理员',
        'SUPER_ADMIN',
        TRUE,
        NOW()
    );
END $$;