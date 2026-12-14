# 灶见 · xmetai food

一个前后端分离的 AI 菜谱网站 MVP。首页提供“全部菜谱”和“AI 助手”两个入口；菜谱可按名称、食材和标签筛选，点击菜品会打开完整教程；AI 助手通过 DeepSeek 对话理解食材、人数、时间和饮食偏好。

## 当前能力

- 20 道结构化中式家常菜谱
- 首页、全部菜谱、AI 助手三个独立页面视图
- 菜名、食材和标签搜索
- 菜品完整教程：份量、主食材、调味料、步骤和火候提示
- DeepSeek 对话与本地菜谱引擎兜底
- SQLite 聊天记录持久化和历史恢复
- 桌面端和移动端响应式布局

## 技术结构

- `frontend/`：原生 HTML、CSS、JavaScript 单页应用，无前端构建步骤
- `backend/`：Python 标准库 HTTP API，无第三方 Python 依赖
- `backend/data/recipes.json`：人工整理、可版本审查的结构化菜谱
- `backend/data/xmetai_food.db`：运行时自动创建的 SQLite 数据库
- `backend/tests/`：后端单元测试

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

## 数据库选择

当前单服务器 MVP 使用 SQLite，原因是：

- 不需要单独安装和维护数据库服务
- Python 标准库直接支持
- 对聊天历史、会话和单机并发已经足够
- 数据文件便于备份和迁移

菜谱正文暂时保留在 `recipes.json`，方便 Git 审查、人工校对和批量导入。出现以下需求时再升级到 PostgreSQL：

- 用户账号和权限
- 多人并行编辑菜谱
- 多实例部署
- 收藏、评分、搜索分析和运营后台

## API

- `GET /api/health`：服务、DeepSeek 和数据库状态
- `GET /api/stats`：菜谱统计
- `GET /api/recipes?q=番茄&tag=快手`：搜索菜谱
- `GET /api/recipes/{id}`：菜谱详情
- `POST /api/chat`：发送聊天消息
- `GET /api/chat/history?session_id=...`：读取会话消息

聊天请求示例：

```json
{
  "session_id": "demo",
  "message": "冰箱里有鸡胸肉、西兰花和蘑菇，两个人吃，减脂，30分钟"
}
```

DeepSeek 负责把本地检索得到的结构化菜谱整理成自然回复；模型不可用时会自动回退到本地引擎，不影响基本使用。

## 测试

```powershell
python -m unittest discover -s backend\tests -v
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
```

公开上线前应补充登录、限流、HTTPS、请求审计和密钥轮换。DeepSeek Key 只能存在于后端环境变量中，不能写入前端或提交到 Git。
