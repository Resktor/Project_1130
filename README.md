# 悟空伴学 · 具身英语学习智能体

> [项目需求与开发原则](REQUIREMENTS.md) · [教材电子化清单](docs/textbook-inventory.md) · [学生记忆架构](docs/student-memory.md) · [开发前必读](AGENTS.md) · [Agent Runtime v1 使用与架构](docs/agent-runtime.md) · [测试和迁移边界](docs/agent-validation.md) · [OpenAPI](docs/openapi.json)。本机模拟调试可从 backend 运行 `.venv/bin/python agent_demo.py`。

基于「**教材作知识库 + Agent 动态教学编排 + 悟空具身协同**」的大学英语学习全栈系统（React + TypeScript + Vite 前端 + FastAPI + SQLite 后端 + 优必选悟空真机 / 本地数字镜像双模式）。

系统采用 **课型注册表（`MODULE_REGISTRY`）+ 共享底座** 架构，同一套工程同时支撑写作、情境口语、听说三类英语课堂，共享全局顶栏、统一模型配置、可折叠悟空数字镜像、公共感知事件流与按单元隔离的双层学习记忆。

---

## 一、学生入口与三大课型

学生端按专属平板的横竖屏和触控操作设计。桌面服务的 `/` 直接进入学生端，`/tablet.html` 提供可转屏的平板预览。Android 独立包仍运行原版课堂。首次选择「创建学习账号」，登录后依次打开「我的书架」→「校园英语」→「查看章节」。选择章节即可开始或继续学习。可设置本次可用时间和喜欢的情境。时间用尽时保留断点。

使用实体悟空时，可在口语课开课前勾选「同意让 Ava 在线提前合成本课必做对话」。确认开课后，系统按所选路线提前准备最多 4 句教材英文，边学边补，已经备好的直接复用。可以照常答题或点「停止提前合成」。实际播放仍需在「连接实体悟空」中确认。详见[选课后准备悟空语音](docs/agent-runtime.md#选课后准备悟空语音)。

在「我的学习记录」选择本章的「查看与管理记忆」，可核对近期逐题判定、换题复测和提醒次数。排除误判会重算复习状态并保留教材进度。清除学习记忆需要再次输入密码，默认保留小结和作文。原版课堂入口继续使用原有的本机记录。

本地书目暂将三个单元编为一册。每次保留听说 11 题、口语 20 个任务或写作 12 个步骤，无需选择题量。答得顺利就按教材完成，遇到困难才在原题之外加练。整本正式教材尚未逐页核对，听说开场两道视频题暂用教材对话。范围、素材和核验命令见[教材电子化清单](docs/textbook-inventory.md)。

例如，学生两次把 `prepared` 写成 `prepare`，可以问悟空为什么要用过去式。接着会在新句子里复练这个动词，答对同组的其他词不会取消复习。问路课的变式会标明新设的路线数据，答题后按原进度回到教材地图。详见[课堂记忆示例](docs/student-memory.md#同一个词怎样跨课复练)。

学生端默认使用本地规则、屏幕互动和模拟回执。模型生成需在章节设置勾选，课中「问悟空」可用本地解释，发送问题给模型需逐次同意。实体悟空表情、口语朗读与单次收音均需学生主动点选。语音转写须核对后手动提交。定制课堂不自动执行肢体动作。详见[学生端使用说明](docs/agent-runtime.md#学生端教材课堂)。

| 单元 | 课型 | 主题与核心能力 | 访问入口 | 当前状态 |
|---|---|---|---|---|
| **Unit 3 · 写作课** | `writing` | **Social Media 悟空伴写**：13 步审题→经历→PEEL 段落→修订定稿；支持本地浏览器/蓝牙/悟空外放、站姿安全动作编排、机身摄像头按需感知 | `/?unit=unit-3` 或 `/tablet.html?unit=unit-3` | 主线演示（已接真机闭环） |
| **Unit 2 · 情境口语** | `speaking_dialogue` | **Giving Directions on Campus（迎新服务台）**：建筑平面导览图、A/B 情境分支、举手让轮与指代澄清、按需最小词块支架、听者回述核验、主动请求重听/降速/词义解释 | `/?unit=unit-speaking-welcome` | 支持本地试课与机身外放、表情，可选站姿互动 |
| **Unit 1 · 听说教材** | `listening_speaking` | **Campus Morning & English Reading Club**：7 板块教材目录、500ms 三遍影子跟读、服务端判分防泄题、双层记忆与延迟遥测 | `/?unit=unit-1` 或 `/prototype` | 一期功能冻结保留 |

---

## 二、快速启动

### Windows（PowerShell）

建议使用 Python 3.12 和 Node.js 22。

```powershell
# 1. 创建后端虚拟环境并安装依赖
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements.txt

# 2. 安装前端依赖
Set-Location frontend; npm install; Set-Location ..

# 3. 一键启动前后端（前端 5173，后端 8000）
.\start-dev.ps1
```

### macOS（支持实体悟空与蓝牙耳机）

双击 [启动悟空伴学.command](启动悟空伴学.command) 打开[本机书架](http://127.0.0.1:5173/)。首次构建需要 Node.js 22、npm 以及 uv 或 Python 3.11+。使用同一数据库时只运行一个服务。原版专用入口需要 uv 和 Swift 工具链。

如需手工启动学生端，在安装依赖后从根目录运行以下命令，再访问本机书架。

```sh
(cd frontend && npm run build)
(cd backend && .venv/bin/python -m uvicorn classroom:app --host 127.0.0.1 --port 5173 --no-access-log)
```

原版专用启动器保留原来的音频配置。
- 双击根目录 **`启动悟空写作课.command`** 或 **`启动悟空口语课.command`**，自动拉起服务并打开[平板模拟](http://127.0.0.1:5173/tablet.html)。
- 手工启动时请先编译音频工具：`swiftc backend/mac/*.swift -o backend/.venv/bin/wukong-audio`。

### 模型配置（三单元全局统一）

学生端和本地演示无需 API Key。完整口语课的在线 Agent 需要单独配置。原版三课型共用全局模型设置，学生端使用模型还需开课时明确选择。

1. **网页全局配置**：点击页面最顶部右上角「**模型配置**」，填写任意兼容 OpenAI Chat Completions 与 JSON 输出的 Base URL、模型名与 API Key（支持本地免鉴权模型服务器，API Key 可留空），点击「测试连接」并启用；
2. **后端环境变量（推荐共用设备 / 服务器部署）**：复制 `backend/.env.example` 为 `backend/.env`，配置 `DEEPSEEK_API_KEY`（及可选 `DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`）。

> 浏览器填写的密钥以明文保存在 `localStorage`，共用设备或服务器部署请留空并改用 `backend/.env`。官方 DeepSeek 默认映射到 `deepseek-flash`。

---

## 三、架构与目录结构

```text
Project_1130/
├── frontend/
│   ├── public/speaking/        # Unit 2 情境口语预提取英文音频
│   ├── public/social/          # Unit 3 写作课离线中文语音资源
│   └── src/
│       ├── App.tsx             # 全局顶栏（单元自动切换 + 唯一模型配置入口）
│       ├── modules/
│       │   ├── registry.ts     # 课型注册表（MODULE_REGISTRY）
│       │   ├── writing/        # Unit 3 写作课模块（WritingModule.tsx / Writing.tsx / writing.css）
│       │   ├── speaking/       # Unit 2 情境口语模块（平面图、本地播音、状态机、调试工具）
│       │   └── listening/      # Unit 1 听说教材模块
│       └── components/
│           ├── ApiSettingsModal.tsx   # 全站唯一模型配置弹窗（写作课自动附加专属开关）
│           └── WukongMirrorDrawer.tsx # 右侧可折叠共享悟空数字镜像抽屉
├── backend/
│   ├── kb/                     # 本地教材知识库（自动扫描 unitId / code / moduleType）
│   │   ├── social.json         # Unit 3 写作知识库
│   │   ├── speaking_welcome.json # Unit 2 迎新情境口语知识库
│   │   └── unit1_kb.json       # Unit 1 听说知识库
│   ├── app/
│   │   ├── agent/              # Agent Runtime v1、技能编排与个性化长期记忆
│   │   ├── main.py             # FastAPI 入口、/api/events 感知流与 SSE 推送、单元记忆分派
│   │   ├── speaking_*.py       # Unit 2 情境口语状态机、语义理解、收音与会话 API
│   │   ├── social.py           # Unit 3 写作课接口、真机动作编排与安全站姿校验
│   │   ├── usb_robot.py / wifi_robot.py / wukong_transport.py # 悟空 USB / Wi-Fi 桥接驱动
│   │   ├── writing_vision.py / writing_dialogue.py            # 写作按需视觉感知与分支引导
│   │   └── agent_engine.py / llm_service.py / db.py           # 编排引擎、LLM 代理与 SQLite 持久化
│   └── tests/                  # 后端全量单元测试（17 个模块 / 253 项）
├── check.py                    # 跨平台一键回归脚本（后端单测 + 前端类型检查与构建，不碰真机）
├── tablet/                     # 安卓平板独立版 APK 工程（详见 tablet/README.md）
├── tests/                      # Playwright / Node 端到端与场景回归测试（分类详见 tests/README.md）
├── docs/                       # Runtime 架构、验收与演示文档
├── CONTRIBUTING.md             # 协作、任务认领与 PR 规范
├── 写作课堂介入规则.md          # 写作课停笔/删改触发取景与 7 级判断规则
├── start-dev.ps1               # Windows 一键启动脚本
├── 启动悟空写作课.command       # macOS 写作课一键启动脚本
└── 启动悟空口语课.command       # macOS 口语课一键启动脚本
```

### 扩展方式
- **新增课型**：在 `frontend/src/modules/<type>/` 实现课型模块并在 `frontend/src/modules/registry.ts` 注册 1 行；在 `backend/kb/` 放入声明了 `unitId`、`code`、`moduleType` 的 JSON，顶栏会自动渲染切换入口，并自动继承全局模型配置与右侧镜像抽屉。
- **公共感知事件流**：统一使用 `POST /api/events`（兼容音视频事件流 `asr_final / asr_partial / speech_start / speech_end / gaze_change / behavior_start / behavior_end`）与 `GET /api/events/stream`（SSE 推送）。

---

## 四、Unit 2 · 情境口语（迎新服务台）说明

学生扮演校园正门（Main Gate）迎新志愿者，与扮演新生的悟空围绕共享校园平面导览图完成“听懂需求 → 介绍比较三条路线 → 澄清指代与时间差 → 听者决策与回述确认”的完整交际任务。

### 一对一完整课（平板真机入口默认）

[启动、收音、在线语音缓存、机身补丁与验收说明](docs/speaking-agent.md)

勾选「演示提词」可跟随任务显示参考句，按辅助练习记录。点「重新开始」可以保留当前情境并重新选择语音和动作。开场问候后即可回答。

完整课在每次提交后返回对应的表情、英文回应和中文说明，教师可在每条指令的 `feedback.kind` 和 `feedback.note` 查看判定。首答、改对和参考过例句的回答分开记录。平板点图直接显示位置提示，只有提交答案会触发机身反馈。学生已说对快慢或远近时，可以只补充数量和单位。只有数字、没有先说对比较方向时不会过关。主动重听、慢放、请求提示、设备失败后重试均不重复关节动作。

完整课围绕同一名学生设计。接待问需、地图指引、比较与纠错、角色互换、封路改道共五段，每段四次回应，设计时长约十分钟。学生可语音回答，也可在地图下输入英语。指图任务同时检查地图选择和文字。错误先给提示，再提供例句，结课可回看。选择「快速练习」可运行原版自由对话。平板完整课创建会话时传入 `lesson="workshop", agent="deepseek"`。开课先验证 DeepSeek 账号，认证或推理失败会保留进度，不会切换到规则判分。可输入仅当前页面有效的临时密钥。后端也支持环境变量 `DEEPSEEK_API_KEY`。Mac 启动器通过 `WUKONG_SPEAKING_KEYCHAIN=1` 启用平板课堂专用钥匙串条目。运行 `backend/.venv/bin/configure-deepseek` 可验证并保存密钥，旧桌面应用凭据不再读取。服务端只向 DeepSeek 官方接口提交最近六条对话、当前回答、地图与教学目标、学习记录，不发送设备信息或音视频。快速练习保留原实现，旧版完整课的规则回归测试显式传 `agent=null`。

模型根据回答选择推进、追问、示范、答疑或加练。每次最多选择一个表情和一个白名单动作。每节课最多两次加练，可随时回到主课。教师讲解可查看模型、耗时与学习笔记。模型不能确认设备动作、修改地图或跳过学生应完成的指图。镜像面板的演示是快速练习。

双臂庆祝在一次机身回位中发生跌倒，已在课堂程序中停用，结课使用爱心表情和点头。机身保护锁定后不可自动重试。站姿互动支持摇头、左臂示意，手臂动作检查峰值与回位。有动作的话轮会先检查设备空闲、电量、供电、站姿、动作能力和两次稳定性采样。通过后并行发出动作、表情和语音，等待回位和播放回执后交还话轮。动作检查未通过时保留表情和语音。测试 `node tests/speakingWorkshop.cjs` 默认使用 8000 端口并拦截设备请求。

悟空外放时，完整课和快速练习使用微软在线语音合成（en-US-AvaNeural）。开场、临时答疑、重听和总结使用同一音色。语音服务仅接收悟空的英文台词，台词可能包含课堂上下文。自由生成的答疑会检查学生原句和常见敏感信息。临时音频转码后删除。合成请求失败时自动再试一次，仍失败则保留当前话轮，可点「重新播报」。已下发的播放不会自动重试。教师讲解展示合成耗时、指令发出时间与回位情况。

### 学生语音回答

用 Chrome 打开平板的「真机模式 · 悟空播音」，选择完整课，点「语音开课」。如需手势联动，选「语音＋动作」并确认站姿和现场条件。选择「站姿互动」时默认只开动作和播音，也可以在课中点「开启语音」。默认选择「悟空麦克风」，只在明确开启语音后才收音。新版机身桥接使用配对 Wi-Fi 和单独的课堂媒体授权，也支持已授权的 USB 调试转发。无线模式需要安装含 /lesson-mic 的桥接，旧版只支持短答。单次连续收音最多 35 秒，切换话轮会停止。无法连接时不自动使用电脑麦克风。如需改用平板或 Mac，先关闭语音，再选「本机麦克风」并授权。悟空播完、界面提示可以回答时说英语。需要指图时先点路线。浏览器 Web Speech API 使用 en-US，可能将音频交给在线识别服务。课堂不存录音，DeepSeek 只收到文字。识别过程中的草稿留在页面，收到最终结果再等 1.4 秒自动提交。低置信度结果需核对后手动提交。语音权限或网络出错可继续打字。

说 “Slow down, please” 可放慢重听，说 “Repeat” 可重听。悟空询问是否需要帮助时，说 “Yes, please” 获取提示，或说 “No, thanks” 继续思考。这两种回应不参与评分。学生正在说话时暂停主动观察。悟空播音、打开教师讲解或正在编辑文字时暂停收音，切到后台、刷新、退出后需要重新开启。用 `node tests/speakingVoice.cjs` 在本地 8000 端口运行模拟收音和设备回执的浏览器测试。

路线比较可在相邻话轮分开使用左、右手。双手示意和迈步在平板上标注「平板模拟」，不会下发真机。

### 主动观察与断点恢复

完整课默认开启「操作提醒」，只在学生的话轮计时。停顿 12 秒、反复删改或点错地图后停顿 8 秒、同一任务连续尝试后停顿 10 秒，悟空会先询问是否需要帮助。倒计时内继续操作、切到后台或打开教师讲解都会取消当前观察。同一题只问一次，连续两次至少间隔 60 秒。可以选「让我再想想」或「本课静默」。只有接受后才请求 DeepSeek 根据当前目标和已提交的对话给提示。询问和提示使用在线英文与表情，均不触发关节，不计作回答，不推进任务，未发送的输入不上传。

在课堂右侧「主动观察」选择「停顿时观察举手」并确认后，停顿才会触发最长 8 秒的悟空摄像头取景。浏览器在本机使用 MediaPipe 判断单人双手举过肩膀，连续至少 3 秒且至少 5 帧才识别为举手。画面不持久化、不发给模型。未看清单人或设备不可用时不发声。默认不取景，刷新后需要重新开启摄像头。

平板真机完整课在同一标签页刷新或切换正常窗口，会从服务器读取未结束的课堂和设备回执。页面内只存会话标识、等待中的版本号与静默选择，不保存临时密钥或未发送的草稿。恢复后关节保持关闭，尚未发送的句子需点「继续播报本句」。退出情境或结课后清除续课入口。

可以提前缓存教材固定台词。当前台词播放期间，后端会准备下一道固定主线台词。内存只保留一条待用结果，限同会话、同台词、同语速且 90 秒内使用一次。临时答疑与主动询问按实际内容合成。教师讲解分别展示合成总时长和本轮实际等待时长。

### 本地试课 vs 真机模式
- **本地试课 · 电脑播音（默认）**：快速练习可在无实体悟空、无 API Key 时体验。点击「开始练习」后电脑直接播放英文发言（精确匹配台词走本地 MP3，动态/降速/解释台词走浏览器英语 TTS），并依据真实音频播放完成事件自动推进；展开右侧「**悟空镜像**」抽屉可输入模拟学生英文转写、指向（`T / R / H`）、求助、让轮，或切换「手动回执模式」测试失败/中断恢复；点击右上角「**教师讲解**」可查看 `T/M/S` 框架节点、决策原因与 4 项学习证据。
- **真机模式 · 悟空播音**：使用同源启动器 `启动悟空口语课.command` 打开 `/tablet.html?unit=unit-speaking-welcome`。电脑不外放，后端将 Ava 在线合成的英文音频转成 16 kHz 单声道 WAV，按 18% 幅度发送给已配对的悟空，并单独发送表情。常规语速上限 0.90 倍，降速重听为 0.78 倍。完整课可选择语音、文字或话轮按钮，只有主动开启语音才会请求浏览器麦克风权限。未取得播音完成回执时不自动重播。
- **动作互动**。默认仅显示平板镜像。需要有人现场看护，确认已拔线、平地站稳、周围无遮挡、无异响后，才可点「站姿互动」。每次动作前复查供电、姿态、关节稳定和设备能力。迎新点头，询问时侧头，申请话轮用抬手邀请，结束时抬手鼓励。重听不重复动作。点击「暂停后续动作」可停用接下来的动作，退出后恢复默认。回位异常时停止动作，现场检查前不要重试。此单元不会自动起立或复位，摄像头默认关闭。

### 核心教学与交互能力
- **真实分支决策**：支持情境 A（希望少走 → 中线 Market Ramp）与情境 B（赶时间 → 右线 Glass Hall）；同一句 `"this one"` 按指向动态核实不同路线；一次说清自动跳过冗余追问；学生继续发言时自动撤销举手申请。
- **听力理解修复**：支持完整重听（`Could you say that again?`）、0.78x 降速重述（`Could you speak more slowly?`）、局部核实（`Where did you say you wanted to go?` / `What do you need to avoid?`）与词义解释（`What do you mean by step-free?`），处理完毕后保留原任务进度返回。
- **真机适配契约**：后端独立路由 `/api/speaking/*` 仅输出高层语义意图（含 `directiveId`、`intent`、`attentionTarget`、`allowSpeech`、`utteranceEn`、`speechRate`），接收 `sent → running → completed / failed / cancelled` 回执与乐观锁 `sessionVersion`，不耦合具体舵机角度与 SDK 实现。

---

## 五、Unit 3 · 写作课与悟空真机运行手册

参考图示与演练脚本：[案例组件架构图](docs/architecture.png) · [可编辑图源](docs/architecture.html) · [13 步全流程演示脚本](docs/悟空伴写-全流程演示脚本.md) · [写作课堂介入规则](写作课堂介入规则.md) · [安卓平板独立版说明](tablet/README.md)。

### 1. 音频输出（本机浏览器 / 蓝牙 / 悟空外放）
- 写作课顶部支持切换 **本机浏览器（默认，兼容 Windows 无真机演示）**、**Mac/平板蓝牙耳机** 或 **悟空外放**，可调节下一句音量（初始 25%，设为 0 保留动作）并试听。
- 悟空外放按比例衰减发送的 PCM 音频，不修改设备系统音量；蓝牙模式只向机器人发送动作，未检测到蓝牙输出时不回退到扬声器。
- 中文提示默认播放本地晓伊预录 WAV；开启「晓伊在线朗读个性化反馈」后将动态衔接与纠错提示发给微软 `edge-tts`（依赖 `edge-tts` 与 `ffmpeg`），异常时自动回退本地 WAV。重新合成离线音频：
  ```bash
  uv run --with edge-tts==7.4.2 backend/voice.py
  # 仅更新指定条目可追加：--replace start offer
  ```

### 2. 课堂 13 步体验与正文检查
1. 连接已授权实体悟空并在机器人打开 SDK Demo 的 `AgentBridgeActivity`（优先匹配已授权 USB 转发 8765，无 USB 时尝试已配对 HTTPS 记录）。无机器人时可用本地规则或大模型 + 浏览器播音完成全部 13 步（右侧「悟空镜像」抽屉内置一键填答案与 1~13 步调试跳转）。
2. 审题四空（主题、对象、范围、篇幅）→ 整理个人经历与影响 → 选立场并写中心句 → 开头练习与社团范例辨析 → 第一段分步写论点、例证、解释 → 第二段独立写作与 P/Ev/Ex 标签自检 → 结尾与四段全文修订导出（要求四段且 100–150 词）。
3. 开启模型陪写后，正文停笔约 4 秒触发初步反馈，提交时结合原题、当前栏与相关上文正式检查；同一步修订保留前一次反馈与尝试上下文。

### 3. 动作编排与站姿安全保护
- 每轮新的教学反馈最多编排两个动作并附表情与语音，按真实回执分别报告三通道结果；重听只播语音不重复动作，按机身胸键发起的第一问不动关节。
- 抬手前校验站姿与两次关节读数，动作后核对手臂、腰、腿是否回位（回位偏差不超过 4°）；未收到回执不补发、未确认回位停止后续动作并保留表情和语音。
- 开课检测到坐姿/跪姿/蹲姿时先弹窗确认周围安全再调用一次官方起立；教师确认安全后可点击「恢复手势」执行官方 `008` 姿态调整。

### 4. USB / Wi-Fi 无线课堂与机身摄像头
- **无线配对**：首次安装新版桥接或撤销配对后，在已授权 USB 连接下于 `backend/` 执行 `.venv/bin/python pair_wifi_camera.py`（请勿分享配对文件与密钥）。插线时如需强制走无线，启动后端前设置环境变量 `WUKONG_HOST`。
- **DeepSeek 直接看图**（需知情同意）：在模型配置勾选「让 DeepSeek 直接看悟空画面」或访问 `/tablet.html?vision=deepseek`，触发后取 3 张最长边 640px 照片发送至 `deepseek-flash`，当前课堂不保存图片。
- **本地姿态模式（默认）**：基于本地 MediaPipe Face Landmarker 与 Pose Landmarker Lite 在本机处理画面（摄像头图片与关键点不发给模型）。点进输入框 20 秒无操作、45 秒内删改两轮停 6 秒、或明显重复短语停 6 秒触发短暂观察（详见[写作课堂介入规则](写作课堂介入规则.md)），恢复输入、失焦或静默立即取消。

---

## 六、自动化测试

### 一键回归（提 PR 前推荐，不碰真机）

```powershell
# 跨平台顺序执行：后端 253 项单测（临时隔离库）+ 前端类型检查 + Vite 生产构建
python check.py
```

### 分项与端到端测试

```powershell
# 1. 后端单元测试（在 backend/ 目录也可直接运行 python -m unittest discover）
Set-Location backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
Set-Location ..

# 2. 前端类型检查与生产构建
Set-Location frontend
npm run typecheck
npm run build
Set-Location ..

# 3. 浏览器与场景测试（需 Playwright + Chrome，完整分类与真机开关见 tests/README.md）
node tests/writingVision.mjs        # 纯 Node：写作视觉观察逻辑
node tests/speakingWelcome.cjs      # Unit 2 情境口语全流程
node tests/speakingMotion.cjs       # 平板交互，拦截全部口语设备请求
node tests/courseSwitch.cjs         # 跨单元切换与写作草稿保留
node tests/workshop.cjs             # Unit 3 写作课流程（设 WUKONG_USB_TEST=1 测真机）
```
