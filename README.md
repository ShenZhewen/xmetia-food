# 灶见 · xmetai food

一个前后端分离的 AI 菜谱网站。首页提供“全部菜谱、风味地图、AI 助手、做菜小游戏”四个入口；菜谱可按名称、食材和标签筛选，也可以按已审核的地域坐标选菜。AI 助手通过 DeepSeek 对话理解食材、人数、时间和饮食偏好。

## 当前能力

- 20 道结构化中式家常菜品、21 个已发布做法与 7 个风味坐标
- 首页、全部菜谱、风味地图、AI 助手、做菜小游戏五个页面视图
- 同一菜品可切换少量经过审核的做法，例如番茄炒蛋“家常咸鲜 / 江南甜口”
- 风味地图使用 Natural Earth 真实国家边界，支持“中国 / 世界”切换；按城市、省域、全国流传标注地域精度，不把全国流传菜硬归为某地独有
- “做菜小游戏”提供 4 个已审核关卡，覆盖备菜、火候、调味、出餐四阶段，并支持错题解释、即时扣分、星级评分、本机最佳成绩和挑战模式
- 菜名、食材和标签搜索
- 菜品完整教程：份量、主食材、调味料、步骤和火候提示
- DeepSeek 对话与本地菜谱引擎兜底
- PostgreSQL 聊天记录持久化和历史恢复，本地开发可用 SQLite 回退
- 桌面端和移动端响应式布局
- 做菜小游戏使用 Web Audio 合成音效，无外部素材依赖；支持键盘、鼠标、触屏和拖拽操作

## 技术结构

- `frontend/`：原生 HTML、CSS、JavaScript 单页应用，无前端构建步骤
- `backend/`：Python HTTP API、PostgreSQL 仓储层和菜谱采集/清洗任务
- `backend/data/recipes.json`：人工整理、可版本审查的结构化菜谱
- `db/schema.sql`：PostgreSQL 主库表结构
- Redis：采集队列、跨进程限速、去重和短期菜谱快照缓存
- `backend/tests/`：后端单元测试
- `backend/data/game_levels.json`：四道已发布关卡的审核版本与操作规则
- `backend/game_repository.py`：关卡 PostgreSQL 仓储与本地 JSON 回退
- `frontend/game-engine.js` / `frontend/game-ui.js`：游戏状态机和无框架交互层

## 本地启动

先设置 DeepSeek Key：

```powershell
$env:DEEPSEEK_API_KEY="你的 API Key"
python backend/server.py
```

再开一个 PowerShell 启动静态前端：

```powershell
python -m http.server 5173 --directory frontend
```

浏览器访问 <http://127.0.0.1:5173/#home>。后端默认运行在 <http://127.0.0.1:8000>。

不设置 `DEEPSEEK_API_KEY` 也可以运行，聊天会自动使用本地菜谱引擎。可选环境变量见 `.env.example`。

## 数据架构

生产环境使用 PostgreSQL 作为唯一事实源，Redis 只承担可重建的协调与缓存职责：

- `recipe_sources`：来源站点、robots、抓取间隔和许可策略
- `crawl_jobs` / `crawl_documents`：待抓 URL、重试状态、原始页面哈希和审计快照
- `dishes`：菜品主表；地域、城市、经纬度、地域精度与考据说明保存在这一层
- `recipes`：菜品的具体做法版本；保留做法键、审核分和 1～4 的发布排名
- `recipe_review_runs`：AI、编辑与人工审核记录，保存结论、分项分数和理由
- `recipe_ingredients` / `recipe_steps`：可搜索、可分析的成分和步骤明细
- `ingredients`：食材标准名、分类和别名
- `recipe_source_links` / `recipe_revisions`：来源归属与每次转换版本
- `chat_sessions` / `chat_messages`：聊天持久化

Redis 使用带 `xmetai:food` 前缀的独立键，不会影响同一台服务器上的其他业务。Redis 丢数据不会丢失菜谱，采集任务可以重新建立。

一道菜可以有少量经过认可的做法，但不能无限复制：数据库约束要求 `published_rank` 只能取 `1..4`，并对同一菜品的已发布排名做唯一约束，因此每道菜最多发布 4 个正式做法。自动采集结果默认进入 `reviewed` 候选池，不占用正式排名；AI 审核与人工复核通过后才进入前四名。地域发布必须同时具备国家、省份、城市、经纬度和 `city / province / national` 精度；旧数据默认归入中国。未完成考据的记录保持 `pending`，不会出现在地图上。

采集流程是：读取站点 sitemap 或受控种子 URL → 检查 `robots.txt` → 限速抓取 → 解析 Schema.org `Recipe` JSON-LD 与页面步骤 → 标准化食材名/数量/单位 → 拆分主料和调味料 → 估算时间与难度 → 质量评分、重复检测 → 写入 PostgreSQL 候选池。原始页面和来源 URL 会保留用于审计，页面图片默认不转存。

## 初始化 PostgreSQL 与 Redis

Ubuntu/Debian 服务器可安装：

```bash
sudo apt-get install postgresql redis-server python3-psycopg2 python3-redis
```

将数据库密码和连接串放到 `/etc/xmetai-food.env`，不要写入 Git。初始化表并导入现有 20 道精选菜谱：

```bash
set -a
. /etc/xmetai-food.env
set +a
/usr/bin/python3 backend/init_database.py
```

健康检查会返回 PostgreSQL 与 Redis 的实际连接状态：

```bash
curl http://127.0.0.1:8010/api/health
```

## 采集与清洗

先查看 sitemap 能发现多少菜谱 URL：

```bash
/usr/bin/python3 backend/collect_recipes.py --limit 30 --dry-run
```

小批量写入 30 道菜谱：

```bash
/usr/bin/python3 backend/collect_recipes.py \
  --source douguo \
  --limit 30 \
  --max-attempts 180 \
  --min-quality 70
```

采集器会使用 Redis 队列和限速键；任务也会记录在 PostgreSQL。来源站点明确禁止抓取、返回验证码或 `robots.txt` 不允许的页面时会跳过，不做验证码绕过。自动导入只用于事实整理，页面中的原创表述、图片和完整教程仍归原作者，发布前应复核许可与署名。

## API

- `GET /api/health`：服务、DeepSeek 和数据库状态
- `GET /api/stats`：菜谱统计
- `GET /api/recipes?q=番茄&tag=快手`：搜索菜谱
- `GET /api/recipes/{id}`：菜谱详情
- `GET /api/game-levels`：已发布的游戏关卡、审核信息和四阶段任务
- `POST /api/chat`：发送聊天消息
- `GET /api/chat/history?session_id=...`：读取会话消息

聊天请求示例：

```json
{
  "session_id": "demo",
  "message": "冰箱里有鸡胸肉、西兰花和蘑菇，两个人吃，减脂，30分钟"
}
```

DeepSeek 负责把 PostgreSQL 中检索得到的结构化菜谱整理成自然回复；模型不可用时会自动回退到本地引擎，不影响基本使用。

## 测试

```powershell
python -m unittest discover -s backend\tests -v
node --test frontend\tests\*.test.js
node --check frontend\app.js
```

## 生产部署

部署模板位于 `deploy/`：

- `nginx.xmetai-food.conf`：托管前端并将 `/api` 反向代理到 Python 后端
- `xmetai-food.service`：systemd 后端服务

建议目录和配置：

```text
/opt/xmetai-food
/etc/xmetai-food.env
/etc/nginx/conf.d/xmetai-food.conf
/etc/systemd/system/xmetai-food.service
```

`/etc/xmetai-food.env` 只保存服务端密钥，并设置为 `600`：

```text
DEEPSEEK_API_KEY=你的 API Key
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_BASE_URL=https://api.deepseek.com
DATABASE_URL=postgresql://xmetai_food:数据库密码@127.0.0.1:5432/xmetai_food
REDIS_URL=redis://127.0.0.1:6379/0
```

公开上线前应补充登录、限流、HTTPS、请求审计和密钥轮换。DeepSeek Key 只能存在于后端环境变量中，不能写入前端或提交到 Git。
