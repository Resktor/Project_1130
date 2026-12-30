# 端到端与场景测试说明（`tests/`）

本目录共 49 个 Node / Playwright 文件，含 1 个共享夹具和随跨课复测执行的听辨用例，按运行依赖分为五类。提交 PR 前请先运行根目录一键检查 `python check.py`（仅跑后端单测 + 前端构建，不触碰真机）。

运行浏览器类测试需提前安装 `playwright` 与 Google Chrome，并按各脚本要求启动本地前后端服务（通常为 `.\start-dev.ps1` 或 `LESSON_URL=http://127.0.0.1:8000`）。**不要将真实学生数据放入测试夹具，不要在无人看护时开启真机开关。**

---

## 一、纯 Node 算法测试（无需浏览器与后端，2 个）

这两项脚本直接导入前端 TypeScript 源文件，无网络和硬件依赖。Node 22.16 可这样运行。

```sh
node --experimental-strip-types tests/writingReaction.mjs
node --experimental-strip-types tests/writingVision.mjs
```

- `writingReaction.mjs`：写作反馈动作映射规则
- `writingVision.mjs`：写作姿态/视线观察判定逻辑

---

## 二、纯软件浏览器回归（无需真机、麦克风或线上密钥，38 个入口）

全部在本地模拟设备与语音回执，可放心在无机器人环境下运行：

### 跨课与 Agent Runtime（12 个入口）

以下两个入口自行创建临时 SQLite 库和一次性服务。请使用 Python 后端虚拟环境、Node 22、在 tests 下能解析的 Playwright 和本机 Chrome。无须另起 5173，测试结束自动关闭服务。

```sh
(cd frontend && npm run build)
backend/.venv/bin/python tests/run_classroom.py
backend/.venv/bin/python tests/run_classroom.py --extension
backend/.venv/bin/python tests/run_classroom.py --races
backend/.venv/bin/python tests/run_classroom.py --voice
backend/.venv/bin/python tests/run_classroom.py --listen
backend/.venv/bin/python tests/run_classroom.py --keyboard
backend/.venv/bin/python tests/run_classroom.py --output
backend/.venv/bin/python tests/run_classroom.py --transfer
backend/.venv/bin/python tests/run_practice.py
```

- `classroomCatalog.cjs` 由 `run_classroom.py` 提供测试账号环境和样例。覆盖首次登录、选书选章、停顿提醒、点图、原音首次加载失败和中断后的重试、词形音频未播时的独立作答、断网重试、暂停、重新登录、跨课重点、作文刷新与导出、排除误判、复测统计与保留作品的记忆清除。核对三章共 43 个必做任务及 2 项额外练习，使用平板横竖屏视口，包含 1024 × 768、768 × 1024、1280 × 800 和 800 × 1280。可设置 `CLASSROOM_SCREENSHOTS` 指向本地截图目录。
- `--extension` 在临时目录中复制书目并注册[测试词汇课](../backend/tests/test_classroom_extensions.py)。`classroomExtension.cjs` 验证新课型、变式、跨课掌握、问路同义回答和词义插问。麦克风、媒体流及转写都由测试替身提供，检查失焦、断流、低置信度与手动确认。两项书架脚本都拦截真实设备请求。
- `--races` 运行 [classroomRaces.cjs](classroomRaces.cjs)，验证两个标签页先后删除同一章、旧窗口保护新作文、删除后读取失败、排除回执丢失、退出请求丢失与回执丢失、跨窗口草稿清理及不支持 BroadcastChannel 时的退路、暂停恢复的草稿冲突、未完成的错答可排除，以及提示响应延迟时首次作答、断网和版本冲突。
- `--voice` 运行 [classroomVoice.cjs](classroomVoice.cjs)。用[静音 WAV 夹具](../backend/tests/test_classroom_narration.py)替换 Ava，缓存写入临时目录。检查授权、选课、滚动准备、停止在途合成、安静模式和断网重试。测试会拦截设备请求。
- `--keyboard` 运行 [classroomKeyboard.cjs](classroomKeyboard.cjs)，检查第 17 题评分、软键盘视口恢复、重试焦点和一次点按进入第 18 题。
- `--output` 运行 [classroomOutput.cjs](classroomOutput.cjs)，通过模拟设备验证回执丢失后的恢复、手动再读和加练题中英文朗读按钮。
- `--listen` 运行 [classroomListening.cjs](classroomListening.cjs)。临时服务使用[静音 PCM](../backend/tests/test_classroom_auto_voice.py)替代机身音频，Chrome 接收远端音轨，识别结果由测试提供。检查授权、最终识别置信度、选点与换路线、听不清时确认、改文字、求助、自动重试作答、断流和切窗。测试禁止调用平板麦克风、在线合成、真实识别和设备。
- `--transfer` 运行 [classroomTransfer.cjs](classroomTransfer.cjs)，通过模拟平板触控检查单词错因、主动邀请、跨课复测、新路线计算与回到教材。另从 `/tablet.html` 续课，使用预览页的转屏按钮核对题目、进度与未提交答案。[听辨和独立性测试](classroomEvidence.cjs)在同一浏览器连续上课，使用本地教材音频。核对中途暂停、跳到结尾、只填文字、评分后复听、换题后重新播放、无关插问和跨课达标。路线复练从本题表格读取台阶条件并作答。
- `runtimePractice.cjs` 由 `run_practice.py` 启动隔离服务，检查 v1 模拟台的主动提示、复习与同意设置。旧课堂测试通过明确的 `?unit=unit-3` 等参数选择课型，学生默认入口由上一项覆盖。
- `node tests/backendReconnect.cjs` 在 Chrome 中模拟三课型断网、超时、异常课程列表和延迟回包，检查重连后的草稿、口语会话和听说答案。需启动使用临时数据库、未配置模型密钥的本地服务，可通过 `LESSON_URL` 指定地址。
- `courseSwitch.cjs`：三单元切换与写作草稿保留
- `responsiveLayout.cjs` 覆盖四种尺寸和三课型，检查镜像开闭、写作切步提示、口语演示停止按钮及听说课双抽屉。使用本地模拟服务和合成样例，可设置 `LAYOUT_SCREENSHOTS` 保存 24 张验收截图。
- `runtimeDebug.cjs`：Runtime 调试台（需先起隔离服务并提供 `DEMO_TOKEN`、`LESSON_URL`）

### Unit 2 · 情境口语（10 个）
- `speakingWelcome.cjs`：迎新服务台快速练习全流程与顶栏统一模型配置
- `speakingWorkshop.cjs` 覆盖完整课五段规则，拦截全部设备请求。另运行 `TEST_FOCUS=1 node tests/speakingWorkshop.cjs` 检查跨课重点复练。
- `speakingAgent.cjs`：口语 Agent 协议边界与回执契约
- `speakingMotion.cjs`：平板动作 UI 契约与失败恢复（拦截全部设备 POST）
- `speakingObservation.cjs`：主动观察计时与举手模拟（可选 `SIMULATE_HANDS=1`）
- `speakingPerception.cjs`：`/api/events` 与 SSE 感知事件联调
- `speakingRecovery.cjs`：刷新/切窗断点续课恢复
- `speakingReflection.cjs`：结课复盘、专项再练与效果核验
- `speakingRestart.cjs`：课中重开状态清理
- `speakingVoice.cjs`：浏览器伪音频流收音与话轮控制（使用 Chrome 模拟流，不占物理麦克风）

### Unit 3 · 写作课（14 个）
- `directImages.cjs`：看图触发与取消分支
- `editPause.cjs`：删改停顿触发询问
- `essayReview.cjs`：全文审阅（本地 mock 模型）
- `feedbackMotion.cjs`：新反馈动作编排（避免退化为纯重播）
- `guideExit.cjs`：引导退出流程
- `naturalVision.cjs`：多姿态场景视觉判断
- `readerKey.cjs`：机身胸键触发当前段求助
- `standOpening.cjs`：开课站姿确认流程
- `storyPause.cjs`：经历阶段停顿观察开关
- `submission.cjs`：提交路由与本地模型夹具
- `uncertainHelp.cjs`：不确定回答求助分支
- `visionContext.cjs`：视觉上下文拦截测试
- `visualReminders.cjs`：走神/离座/歪头视觉提醒
- `voiceHelp.cjs`：语音求助 `yes/no/unknown` 三分支

---

## 三、支持真机 Opt-in 的浏览器测试（默认纯软件模拟，7 个）

**不设环境变量时全部走本地软件模拟**；仅在显式传入真机开关且已连接实体悟空时才会向真机发请求：

| 脚本 | 触发真机环境变量 | 用途 |
|---|---|---|
| `allEmptyFields.cjs` | `WUKONG_WIFI_TEST=1` | 空字段停顿观察（无线真机可选） |
| `feedbackRecovery.cjs` | `WUKONG_WIFI_TEST=1` | 反馈异常恢复（无线真机可选） |
| `idleOffer.cjs` | `WUKONG_USB_TEST=1` | 停顿主动提供帮助（USB 真机可选） |
| `observationResult.cjs` | `WUKONG_USB_TEST=1` | 观察结果流转（USB 真机可选） |
| `supportLoop.cjs` | `WUKONG_USB_TEST=1` | 伴写支持闭环（USB 真机可选） |
| `visionTrigger.cjs` | `WUKONG_USB_TEST=1` / `WUKONG_WIFI_TEST=1` | 写作停顿触发取景（USB/无线可选） |
| `workshop.cjs` | `WUKONG_USB_TEST=1` / `WUKONG_WORKSHOP_WIFI=1` | 写作课 13 步全流程（USB/无线可选） |

---

## 四、纯真机专用测试（需实体悟空 + 显式开关，2 个）

无实体悟空时不要运行（不设开关时自动跳过或报错退出）：

- `posePopup.cjs`：需设 `WUKONG_USB_TEST=1`，测试真实 USB 机身摄像头姿态弹窗
- `speakingSpeaker.cjs`：需设 `WUKONG_SPEAKER_TEST=1`，测试配对悟空英文外放与表情（不触发关节动作与拍照）

---

## 五、共享测试夹具（非独立运行脚本，1 个）

- `poseFixture.cjs`：合成单人姿态与 MediaPipe 拦截夹具，供视觉相关 `.cjs` 测试导入复用
