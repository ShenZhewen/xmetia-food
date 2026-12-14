# 灶见 · xmetai-food v2

面向长期演进的现代化全栈 AI 菜谱工作台：**Next.js (App Router + TypeScript + Tailwind CSS)** + **FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL 16 (`pg_trgm` / `pgvector`) + Redis 7 + ARQ Worker + S3/MinIO + DeepSeek SSE Tool Calling**。

> 原 v0 版本已完整保留在 Git Tag `v0-legacy` 与既有目录中；本地原始菜谱资料目录已通过 `.gitignore` 隔离保护，绝不丢失。

## 核心架构特性

- **PostgreSQL 唯一事实源（SSOT）**：彻底消除 `canonical` JSONB 与关系表双写漂移；统一 `UUIDv7` 主键 + 语义 `slug` + `updated_at` 自动触发器 + 乐观锁 `version`；硬约束每道菜最多发布 `1..4` 个正式做法与完整地域考据。
- **混合检索与 SSE AI 助手**：支持关键词/食材交集/标签/菜系/难度/耗时/地域分页检索与 `pgvector` 语义检索扩展；DeepSeek 支持 **SSE 流式输出 + 多轮上下文 + Function/Tool Calling**，离线或异常时自动降级本地规则引擎。
- **完整账号与安全底座**：游客可直接体验核心能力；邮箱注册登录 + `user_identities` 多身份解耦（随时扩展微信/短信）+ Argon2id + HttpOnly Cookie + Refresh Token 轮换防重放 + RBAC（`user / editor / admin`）+ Redis 滑动窗口限流 + 严格 CORS 白名单 + `X-Request-ID` 结构化日志。
- **全站体验与后台工作台**：Next.js SSR 独立菜谱页（含 JSON-LD SEO、人数用量换算、收藏与一键购物清单）、风味地图、TypeScript 纯状态机做菜小游戏（Web Audio 合成音效 + 云端排行榜）、以及 `/admin` 内容审核与导入工作台。

## 一键 Docker Compose 启动（开发 / 生产通用）

```bash
cp .env.example .env
# 编辑 .env 填入 POSTGRES_PASSWORD / JWT_SECRET_KEY / DEEPSEEK_API_KEY
docker compose -f infra/docker/docker-compose.yml -f infra/docker/docker-compose.dev.yml up --build
```

首次启动后执行数据库迁移与种子初始化：

```bash
docker compose -f infra/docker/docker-compose.yml exec api alembic upgrade head
docker compose -f infra/docker/docker-compose.yml exec api python scripts/seed_v2.py
```

如需从旧版 v0 PostgreSQL 无损迁移历史数据：

```bash
LEGACY_DATABASE_URL="postgresql://..." python apps/api/scripts/migrate_v0_to_v2.py
```

## 本地开发与测试

### 后端 (`apps/api`)
```powershell
cd apps\api
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\ruff.exe check app scripts tests
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 前端 (`apps/web`)
```powershell
cd apps\web
npm install
npm run typecheck
npm run test
npm run dev
```

访问 <http://localhost:3000>；后端 OpenAPI 3.1 文档位于 <http://127.0.0.1:8000/docs>。
