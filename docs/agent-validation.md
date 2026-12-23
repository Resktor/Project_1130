# Agent Runtime 验收与代码审查

基线为 Resktor/Project_1130 的 1dbf3ac。开发分支 feat/agent-runtime。保留旧课堂及页面入口，在后端引入共享执行引擎和可独立运行的 v1 服务。没有更换课程素材、配对信息、密钥或启用旧 Mac 桌面 Agent。

## 测试记录

| 验证 | 观测结果 | 范围 |
|---|---|---|
| 原后端基线 | 200 通过 | 修改前，Python 3.12 |
| 后端全量 | 243 通过，10.392 秒 | 原 200 项与新增 43 项，含进程终止后恢复 |
| React / TypeScript / Vite | 通过 | npm ci 后运行 npm run build，含 tsc -b |
| 原浏览器脚本 | 12 通过 | Playwright、Chrome，课堂夹具与模拟设备 |
| v1 调试页 | 通过 | 合并服务和独立服务分别验证，认证、开课、输入、SSE、暂停、只读回放 |
| OpenAPI | 一致 | 合并应用 74 个路径，包括 30 个 v1 路径，调试静态页未列入接口 |
| SQLite | 通过 | 空白旧库加表、回滚、比较 sqlite_master、重新安装 |
| Ruff | 通过 | 新增 Python 模块、演示启动器和新增测试 |
| 真实模型 | 未运行 | 未使用个人云端密钥，无真实教学质量、token 费用和时延结论 |
| 真机及在线语音 | 未运行 | 无实体动作、麦克风、外放、摄像头、在线 ASR/TTS 或配对验收 |
| Android APK 和学校业务系统 | 未运行 | 未构建 APK，未连接外部业务服务 |

test_agent_runtime.py 覆盖 29 项，test_agent_process.py 另含 1 项。PR #3 与归属校验新增 13 项。后端日志中的 Submission section 11 failed 是故意提供不完整提交结果的异常用例，基线也有此输出。当前测试依赖提醒 Starlette TestClient 的 httpx 路径后续会弃用。前端构建使用独立 Node 22.16.0，应用内置 Node 受 macOS 动态库加载限制。写作脚本第一次访问本机模型夹具出现 502，设置 NO_PROXY 后单独重跑与整组复跑均通过。

### 场景对应

| 情境 | 证据和限制 |
|---|---|
| 完整口语课 | 情境 A 的教材模式和情境 B 的 20 轮结构化模型夹具，验证地图、回执和完成标记 |
| 等义表达、错答和插问 | 夹具指定 advance、probe、coach、answer，验证控制流和任务保留。真实语义判断质量未评估 |
| 学生沉默、打断 | 注入静默和发言事件，验证只提示一次、发言保护和无额外模型请求 |
| 模型失败 | 连接异常、格式错误、超时、超预算、限轮后原进度保留，成功重试继续 |
| 设备异常 | 模拟断线、语音未确认阻止提交，单独手臂失败保留其他通道 |
| 页面及重启 | 原浏览器恢复和重开，独立 Uvicorn 被强制终止后重新启动，快照、历史一致，没有动作重放 |
| 扩展 | 注册新工具、新技能、替换模拟器、配置 MockBackend、未配置服务继续开课 |
| 跨课记忆 | 上一节口语学习证据进入下一节课，另测档案修改、过期、删除、学生和账号隔离 |
| 写作 | v1 本地审题、作文段落、标签、结尾和修订。旧 workshop 验证原界面四段作文与导出 |

### 复现

先按 [启动文档](agent-runtime.md) 建立环境，安装 Chrome、Node 和 Playwright。仅用测试库和合成输入。不要设置真实硬件测试开关。原脚本使用 5173 同源服务。

```sh
mkdir -p output/playwright
(cd frontend && npm ci && npm run build)
(cd backend && DB_PATH=../output/test.db .venv/bin/python -m unittest discover -v)
npm install --prefix output playwright
export NO_PROXY=127.0.0.1,localhost
(cd backend && DB_PATH=../output/browser.db WUKONG_PAUSE_MOTION=1 .venv/bin/python -m uvicorn classroom:app --port 5173)
```

另开终端进入仓库根目录。

```sh
export LESSON_URL=http://127.0.0.1:5173 NODE_PATH="$PWD/output/node_modules"
for suite in speakingReflection speakingPerception speakingAgent speakingWorkshop speakingRestart speakingRecovery speakingMotion speakingObservation speakingVoice speakingWelcome courseSwitch workshop
do
  node "tests/$suite.cjs" || exit 1
done
```

调试页脚本另起已设置临时教师凭证的 v1 服务，使用相同的 TOKEN 运行 `DEMO_TOKEN="$TOKEN" LESSON_URL=http://127.0.0.1:8134 node tests/runtimeDebug.cjs`。请保持 NODE_PATH 指向 Playwright 所在目录。

## PR #3 集成验证

源提交 ec03065，开发分支合并前 92c8d24。仅保留 app/agent/runtime.py 的 AgentRuntime，两个入口共用 speaking_api.build_session、reduce、receipt 和 speaking_review。已验证教师归属校验、跨账号专项拒绝、默认不引入跨课数据、模型仅接收允许的教材编号、再练四次后核验。原 speakingObservation 脚本在静默模式异步写入时提前推进虚拟时钟，已改为等待后端回执和界面选项更新，默认和 SIMULATE_HANDS=1 两种运行均通过。没有调用在线模型或真机。

## 交付状态

* **已实现**　版本化接口、按会话串行的异步调度、取消、重启暂停、限时与费用估算、结构化决策和按回执再规划、技能注册、工具权限与校验、内存工作上下文、SQLite 快照和长期记忆、SSE、调试台、模拟设备、原课堂受限桥接、可选业务服务注入。未增加后端运行依赖。
* **默认注册 52 项**　22 项 local、8 项 simulated、1 项 supervised、17 项 unsupported、4 项 not_configured。31 项有处理器，包含仅旧课堂可调用的内部绑定。具体签名和调用权限以 GET /api/v1/tools 为准。语音和动作的 simulated 回执不代表设备真实完成。
* **尚未独立开放**　电池、姿态、收音、停止收音、灯光、观察、在场、注意力、音量、暂停课、恢复课、重开课、纠错、调难度、加练、结束、平板等待输入。部分由旧课堂、生命周期 API 或技能内部处理，不经通用工具入口。get_student、save_progress、submit_assessment、generate_report 在未绑定业务后端时不可用。
* **渐进迁移范围**　原页面仍使用原交互协议和自己的会话，不会自动转成 v1 session。原写作稿件和原口语历史不自动导入 v1。v1 写作技能复用审题与规则检查，采用简化的文字输入，未复制原页面逐栏编辑、视觉辅助和导出。旧课堂的模型调用不受新规划器预算限制。原端点没有统一增加 v1 Bearer 校验。
* **上线前**　先在授权环境用匿名教材验收真实 DeepSeek 的结构化输出、费用与延迟。正式设备需厂商 SDK、现场授权和独立硬件安全验收。双臂庆祝和迈步保持模拟。结合部署补充日志和快照留存、数据删除、服务端身份源、Android 依赖兼容性及大规模并发测试。当前不支持多个 worker 共享调度，未实现 PostgreSQL、向量检索、分布式队列或自动发音建档。

## 审查顺序

1. 从 app/main.py、app/agent/server.py 和 app/agent/legacy.py 核对两个服务入口与旧路径。
2. 在 runtime.py、loop.py 和 store.py 复查任务所有权、版本条件写入、暂停取消、进度提交和错误恢复。
3. 在 models.py、tools.py、adapters.py 复查模型数据、工具权限和物理边界。
4. 在 skills.py 和 speaking_api.py 复查口语事实、地图与回执，再对照 test_agent_runtime.py 和原课堂回归。
5. 用 [运行手册](agent-runtime.md) 核对部署、开发示例、SSE 与回滚。
