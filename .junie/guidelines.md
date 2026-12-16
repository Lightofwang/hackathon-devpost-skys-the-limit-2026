# DraftLens 项目开发指南

## 项目结构

- `app/routers/` 定义 FastAPI 路由；路由保持轻量，将业务逻辑放在 `app/services/`。
- `app/db.py` 管理 SQLite 连接、表结构和行数据转换；数据库路径可通过 `DATABASE_PATH` 配置。
- `static/` 存放原生 HTML、CSS 和 JavaScript。前端无需构建步骤，API 请求集中在 `static/js/api.js`，页面与交互逻辑位于 `static/js/app.js`。
- `tests/` 使用 Python `unittest` 和 FastAPI `TestClient`；`SPEC.md` 记录 API 与产品行为，`README.md` 记录启动和使用方法。

## 实现约定

- 延续现有 Python、JavaScript、HTML 和 CSS 的风格与命名方式；优先做范围明确的最小改动。
- 数据库查询使用参数化 SQL；连接应在 `finally` 中关闭，写操作应明确提交事务。
- Draft 状态变更由后端服务负责校验。维护 Ban/Pick 顺序、系列赛比分和跨局 Fearless 锁定时，应保留现有业务规则并覆盖相关边界情况。
- 前端通过 `window.api` 调用后端；遵循现有 SPA 路由和状态管理方式，避免整页刷新。
- API 行为或响应结构变化时，同步更新 `SPEC.md`，并为关键行为添加或调整 API 测试。
- 示例数据应继续明确为本地虚构数据；GRID 是可选接入，不应描述为已连接。不要引入付费或非必要的外部 API。

## 验证

- 运行后端测试：`python -m unittest discover`。
- 修改前端 JavaScript 时，可运行 `node --check static/js/app.js` 和 `node --check static/js/api.js`。
- 文档或注释专属改动无需运行构建或测试；功能改动应至少运行与改动范围相符的验证。
- 如需启动应用，按 `README.md` 使用 Uvicorn；除非任务需要，不要覆盖或删除用户已有的本地 SQLite 数据。