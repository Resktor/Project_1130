# Agent Runtime 验收与代码审查

## 本次模块化改造

基线为 `c9ddf46`，开发分支为 `refactor/agent-skill-boundaries`。本次把课程判断移出 Runtime 和 Loop，拆分内置技能，统一管理课堂上下文、通用记忆与课程记忆提交。入口和示例见[运行手册](agent-runtime.md)。

| 验证 | 结果 | 核对方式 |
|---|---|---|
| 后端回归 | 基线 253 项，改造后 342 项通过 | Python 3.12，临时 SQLite，包含独立进程、并发、取消和失败恢复 |
| 新增课程 | 通过 | 单独运行词汇课和抽题工具，完成答错、重试、结课及记忆写入。进程未加载内置课程、USB 和无线设备模块。另通过独立服务 HTTP 接口验证教师不能直接执行仅限技能使用的工具 |
| 课堂与个人记忆 | 通过 | 同一学生两节课可并发追加记录，旧题卡刷新后不误判，写作提示和模型历史工具不会读入口语弱项。注入写入故障后，重点、学情证据、快照与 KV 一起回滚 |
| 新技能自有记忆 | 通过 | Runtime 启动后注册带独立数据表的课程，验证只初始化一次、失败重试不重复写入、按学生清除 |
| 双向兼容 | 通过 | 旧代码生成两次同类错误的暂停课，新代码续课答对一道复练，再切回旧代码继续主课。各阶段 SQLite 完整性检查通过，旧表定义和迁移校验值保持一致，教材表与索引按增量添加 |
| OpenAPI | 一致 | 合并服务生成的规范与 [openapi.json](openapi.json) 相同，共 93 个路径，其中 13 个学生课堂接口。独立服务的 36 个路径与合并版 v1 定义完全一致 |
| 前端 | 通过 | TypeScript 类型检查、Vite 构建、两项写作算法脚本。写作停顿提示中的模型配置按钮可用，未启用模型时没有取景请求 |
| 浏览器回归 | 通过 | Chrome 与 Playwright 的 40 组原课堂及 Runtime 场景通过，含同脚本的多种配置。另跑学生书架、临时词汇课和独立练习模式，覆盖 320、390、768、1024 和 1366 像素宽度 |
| 文档与工具 | 通过 | Ruff 检查、4 项个性化数据结构测试、手册中的 Intro 技能开课和结课、5 张 Mermaid 图解析与渲染 |
| 平板课程资源 | 通过 | 在临时目录运行打包脚本，校验归档完整性和共享 Python 模块。未安装 APK |

本次使用合成学生数据、本地模型夹具和模拟设备。未调用线上推理或在线 ASR/TTS，未连接实体机器人、摄像头、麦克风和学校业务系统。真实教学效果、设备安全与线上时延仍需现场验收。

### 书架和跨课记忆

- [教材清单](textbook-inventory.md)的三章共 43 项必做通过本地核验。浏览器在口语课插入 2 项针对性练习，教材 20 项全部按顺序完成。写作定稿可以从学习记录重新查看。听说两项原视频缺失，有明确的音频替代提示。未做正式原书逐页校勘。
- [课堂测试](../backend/tests/test_classroom_catalog.py)覆盖账号隔离、登出撤销、教材版本固定、课时用尽暂停、重复事件、事务回滚、生成校验、模型超时回退、真机操作去重和重启恢复。清理过期的逐题证据后再次打开课堂，未掌握重点仍保留。
- 实际启动三个独立的本地后端进程，按顺序复用同一临时库。问路课两题混用时间和距离单位。进程重启后恢复 9/20 和第 10 项第一次错答。第一节课完成 20 项教材任务，另安排 2 项加练。下次启动预排 1 项加练。跨课换题独立答对后，第三次开课保留 20 项必做且不再安排该加练。全程没有真机认领记录。
- 本地试用与原版课堂的记忆表分开。书架按章节计算复习到期、换题复测与复发，支持排除判定、重算和按范围清理。学生及同一授权范围的教师使用教材记录专用接口，详见[学生记忆说明](student-memory.md)。

### 逐项验收与复查

本轮按[已确认需求](../REQUIREMENTS.md)检查现有三章。整书电子化暂缓。下表记录本地已复现的行为，未使用真实学生成绩。

| 范围 | 本地观察 | 可复查的测试 |
|---|---|---|
| R01、R09 登录选课 | 选书、选章、断网重试、退出后旧凭证失效，同账号重新登录后可续课。其他账号看不到本人的记录 | [浏览器](../tests/classroomCatalog.cjs)、[账号与课程](../backend/tests/test_classroom_catalog.py) |
| R02、R10 动态备课与必做题 | 听说 11、口语 20、写作 12 项全部保留。先修关系、时长、错因和偏好影响加练或提示，教材顺序不变。模型不能用生成文本暗示错误选项，预算不足时回到本地材料 | [生成](../backend/tests/test_classroom_generation.py)、[教学](../backend/tests/test_classroom_teaching.py) |
| R03、R04、R05 课堂调整 | 问路接受多种有效问法。询问自己、无关问句与无法判定的表达不能冒充正确答案。插问词义不推进主课。低置信度转写可核对，未确认不提交 | [口语、插问和收音](../tests/classroomExtension.cjs)、[收音授权](../backend/tests/test_classroom_voice.py) |
| R06、R07 跨课记忆 | 同类错误聚合，受助不直接掌握。跨课换题独立通过后撤掉未展示的常规加练。误判可排除并重算，旧记录不足时拒绝猜测。刷新可恢复作文，未达标修订仍能回看 | [重算与清理](../backend/tests/test_classroom_memory.py)、[书架](../tests/classroomCatalog.cjs) |
| R08 悟空互动 | 模拟单次收音、失焦和断流，未重新同意不再收音。过期回执、缺失通道、设备状态不明和重试均受保护，学生仍可用平板继续 | [设备](../backend/tests/test_classroom_devices.py)、[语音](../backend/tests/test_classroom_voice.py) |
| 模块化 | 临时注册第四种课型后可完整授课并记录掌握。单章异常不影响其他课。缺少书目时仍能使用其他技能。替换 SQLite 连接后登录、课堂和记忆只写入指定库 | [课型注册](../backend/tests/test_classroom_extensions.py)、[存储](../backend/tests/test_classroom_store.py)、[通用契约](../backend/tests/test_agent_contract.py) |

复跑本地审查时能稳定复现的九个问题，均已通过。覆盖问路同义表达、说话人和意图、误导性选项、调用预算、词义插问、掌握后的冗余加练、未达标修订回看、设备调用异常和缺失书目。另核对旧模拟器缺少 `connected` 字段时会返回 503，提供布尔值后正常工作。

口语规则仅覆盖已验证的情境和表达。提示时机、两次错误进入重点、复测间隔和 90 天明细保留期是试行参数。真实课堂须分别验证不同表达的误判率、提示打扰率、复习后的独立表现，以及真机和在线服务的授权、故障与时延。

### 复现本次检查

从仓库根目录执行。单元测试使用临时数据库，浏览器回归另按[场景清单](../tests/README.md)运行。Node 22.16 直接导入 TypeScript 时使用类型擦除开关。

```sh
backend/.venv/bin/python check.py
backend/.venv/bin/python backend/check_textbooks.py --json
backend/.venv/bin/python tests/run_classroom.py
backend/.venv/bin/python tests/run_classroom.py --extension
backend/.venv/bin/python tests/run_practice.py
(cd backend && .venv/bin/python -m unittest tests.test_agent_modularity tests.test_agent_runtime -v)
backend/.venv/bin/python docs/design/check_personalization.py -v
node --experimental-strip-types tests/writingReaction.mjs
node --experimental-strip-types tests/writingVision.mjs
```

浏览器回归使用 `classroom:app` 监听 `127.0.0.1:5173`。在常规脚本之外，以 `TEST_FOCUS=1` 运行 `speakingWorkshop.cjs`，以 `SIMULATE_HANDS=1` 运行 `speakingObservation.cjs`。调试台用一次性教师账号在合并服务和 `app.agent.server:app` 各运行一次。本次关闭所有真机测试开关，跳过仅支持真机的 `posePopup.cjs` 和 `speakingSpeaker.cjs`。

回归中发现写作课停顿提示会在松手时误判为编辑，导致“打开模型配置”按钮在点击前消失。修复后 `storyPause.cjs` 验证按钮能打开设置、开关仍未勾选且没有请求画面。其余脚本调整覆盖忙碌时禁用重开、模型请求失败时保留原文、连续删改直接求助、耳机断线恢复及全文审阅。

审查时先看[技能契约](../backend/app/agent/skill.py)与[独立扩展测试](../backend/tests/test_agent_modularity.py)，再沿 [Runtime](../backend/app/agent/runtime.py)、[上下文](../backend/app/agent/context.py)、[Loop](../backend/app/agent/loop.py)、[记忆提交](../backend/app/agent/memory.py) 检查一次回合。口语重点和证据写入集中在[口语记忆适配器](../backend/app/agent/skills/speaking/memory.py)。原课堂设备派发仍沿用原保护措施。

## 初版 Runtime 测试记录

下表为 `feat/agent-runtime` 初次交付的历史结果，基线为 `1dbf3ac`。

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
(cd backend && DB_PATH=../output/test.db .venv/bin/python -m unittest discover -s tests -v)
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
4. 在 skills/speaking/skill.py 和 speaking_api.py 复查口语事实、地图与回执，再对照 test_agent_runtime.py 和原课堂回归。
5. 用 [运行手册](agent-runtime.md) 核对部署、开发示例、SSE 与回滚。
