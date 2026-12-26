# 悟空 Agent Runtime v1

详见 [PR #3 感知、授权画像与专项再练](agent-runtime-v2.md)。

## 学生端教材课堂

学生端按一人一台平板设计。直接使用学生页可在横屏与竖屏间切换。桌面浏览器可从[平板预览](http://127.0.0.1:5173/tablet.html)切换 1024 × 768 和 768 × 1024。转屏保留当前题、路线选择、作答草稿和进度。整页刷新时，服务恢复题次与已提交进度，未提交的文本仅写作课提供草稿恢复。

桌面版 `classroom:app` 在同一地址提供编译后的 React 页面和 API。开发时可运行 `app.main:app` 并由 Vite 代理 API。打开 [本机入口](http://127.0.0.1:5173/)，创建学习账号或登录，依次选择书、章及学习偏好。原版课可通过 `?unit=unit-1`、`?unit=unit-speaking-welcome`、`?unit=unit-3` 打开。Android 内嵌包仍用原版入口，独立 v1 服务不提供学生登录页面。

| 学生操作 | 同源接口，前缀为 `/api/classroom` | 约束 |
|---|---|---|
| 登录或退出 | POST `/register` / `/login` / `/logout`，GET `/me` | [本机账号](../backend/app/classroom_auth.py)校验学习名和密码。专属终端默认勾选 30 天，取消后只使用会话 Cookie，服务端最长 12 小时。再次登录使旧会话失效。退出回执丢失时只读查询 `/me`，确认无登录后清除本地状态，否则提示重试 |
| 选书、选章和回看 | GET `/courses`，GET `/lessons/{sid}` | 后端从 Cookie 确定 owner，学生固定为该账号下的 learner。`session` 优先返回当前在学课，旧库同章其他断点列在 `other_sessions`。可选一个继续，也可回看本人上一次完成的小结和作文 |
| 开课 | POST `/lessons` | `course` 提供 book、unit，可选 interest、minutes、proactive、quiet。时长为 5 至 90 分钟，默认 45 分钟。后端校验书章对应关系，每章同时只允许一节在学课堂。无自选题数入口 |
| 回应、求助、暂停 | POST `/lessons/{sid}/turns` | 每次提交携带 event_id、version 和 action。选项和点图须符合当前题。暂停、继续和结束在写入事务中复核版本及状态，冲突返回 409。时长用尽会暂停。服务正常关闭时冻结教材课剩余时间，已手动暂停的课堂不变。断电等异常退出缺少准确停机时间，仍按原截止时间恢复 |
| 查看记忆 | GET `/memory/{unit}` | 本章逐题结果、重点、复测和提醒统计。以 before 和 limit 翻页 |
| 排除一次判定 | POST `/memory/{unit}/exclude` | 提交 revision、sid、instance 和 reason，排除该题次全部尝试并按原顺序重算。保留原结果、排除原因及教材完成位置 |
| 清除本章记录 | POST `/memory/{unit}/clear` | 结束本章课堂后提交 revision、password 和 scope。learning 保留作品和课堂记录，chapter 同时删除本章课堂、小结和作文 |
| 提前准备语音 | POST `/lessons/{sid}/prepare-voice` | 仅接受 version 与 online_voice。授权后按当前进度准备最多 4 句固定教材英文，返回 ready、total 和 stopped。独立于授课队列，不增加课堂版本或成绩 |
| 真机互动 | POST `/lessons/{sid}/robot` | 每个版本只认领一次，仅表情或口语课额外授权的英文朗读，禁止动作。指令编号、版本或所需通道回执不符时标记 unconfirmed，重启也不自动重放 |
| 口语收音 | POST `/lessons/{sid}/microphone` | 每轮携带 consent、event_id、version 和 task，点图题还需 pointing。单次最多 35 秒。自动模式另传 auto_submit，默认关闭。收音本身不判分 |

普通请求使用 `X-Classroom: learning`，实体悟空沿用 `X-Classroom: speaking`。学习账号仅供本机或受信的同源 HTTPS 部署使用，默认没有学校统一身份、找回密码或管理员审批。凭据不写入课程快照或普通日志。账号表保存学习名、随机盐和 scrypt 派生值，Cookie 设置 HttpOnly 与 SameSite=Strict，HTTPS 下还设置 Secure。参考 [OWASP 密码存储指南](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)和[会话管理指南](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)。

### 教材、生成与加练

1. [目录导入](../backend/app/agent/skills/adaptive/catalog.py)读取[书目](../backend/kb/library.json)和各单元来源，按内容摘要保存版本。[课纲](../backend/app/agent/skills/adaptive/syllabus.py)固定听说题库、口语情境任务和写作步骤。修改教材重新启动服务后，新开课读取新版本，在学课仍按旧版本继续。素材和缺口见[教材清单](textbook-inventory.md)。
2. [教材技能](../backend/app/agent/skills/adaptive/skill.py)通过 `validate_settings` 检查教材配置，使用 `retain_dialogue=False` 关闭通用原话历史。必做题干、评分依据与顺序不交给模型决定。没有模型仍可根据偏好、错因、已用素材与近期表现进行本地组题。
3. [生成器](../backend/app/agent/skills/adaptive/generator.py)只在授权使用模型且提供服务时发送必要教材片段、目标、偏好、难度和最近两项结果类别。选择题、地图和明确事实只允许模型选择预审过的提示策略。问目的地时仅允许从符合所选兴趣的场景中选择，保留本地题干和提示。开放写作示例须通过本地检查。单次最多等 10 秒，异常或核验失败时回到本地材料。模型不能改必做题、评分依据或掌握状态。
4. [规划器](../backend/app/agent/skills/adaptive/planner.py)结合历史重点、到期状态、先修关系和剩余时间安排加练，每个具体学习目标至多 2 项、每章每次至多 6 项。时间不足时延后加练。换题、跳过只用于加练。相同目标两次明确错误进入重点，需跨课并换题独立通过才可解除。相同口语卡只换情境编号不算换题。掌握后撤掉尚未展示的常规加练，保留全部教材题。
5. [主动帮助](../backend/app/agent/skills/adaptive/coaching.py)需开课时同意。通常停顿 20 秒后才申请提示邀请，反复出错时缩短到 3 秒。至少间隔 60 秒，每题一次，每节课最多三次，连续拒绝两次就停止。学生发言、编辑、播放、切到后台、暂停或启用安静模式时不主动询问。邀请不算受助，出现实质性答案线索才算。邀请返回前已点击的作答仅在同一未判题次上提交一次。冲突时保留输入并提示核对。
6. [插问](../backend/app/agent/skills/adaptive/clarification.py)优先使用本地释义。在线课堂还需单次授权才允许模型分类问题，最多等待 7 秒。无论由谁选题，服务端按当前任务和实际回复判断是否提供线索。格式、出处、无关词义不影响独立性。本题词形规则、能排除选项的释义或直接给出答案的例句会计为受助。
7. [问路意图](../backend/app/agent/skills/adaptive/questions.py)和[指路核验](../backend/app/agent/skills/adaptive/directions.py)同时检查任务、时态、方向、否定对象、路标顺序和本题选点。语音转写可能没有问号。询问能否选择一条路线与实际推荐这条路线分开处理。明确说反会得到纠错，无法确定时先请学生澄清，保留题次和尝试次数。

[单词变式](../backend/app/agent/skills/adaptive/word_practice.py)先核对本课版本中的词条和原题，再从已编写的句型中选择新语境。时间与地点练习可换活动顺序、教室和集合条件。只改变兴趣标签不会产生新的独立复测证据。[词形反馈](../backend/app/agent/skills/adaptive/word_coach.py)区分原形、第三人称单数、-ing 形式和常见拼写错误，学生能追问过去式的原因。解释范围以已接入的教材词条和规则为限。

[数值加练](../backend/app/agent/skills/adaptive/route_practice.py)改变时间、距离和偏好，保留教材中的路线名称和台阶条件。[口语复练](../backend/app/agent/skills/adaptive/oral_practice.py)按具体错点出题。练习识别通行条件时可给出新路线和不同的台阶位置，标为「新设练习数据」。表格和[判分](../backend/app/agent/skills/adaptive/route_claims.py)读取同一组数据。点图题继续使用教材原图，原题和加练分别编号。

### 教材原音与听辨证据

原音加载或播放失败后，再次点「播放教材原音」将重新加载本地音频并定位到本题起点。失败的加载不会产生播放证据，已经播放过的答案线索仍保留。

- [听辨加练](../backend/app/agent/skills/adaptive/listening_practice.py)只取所选版本的音频索引和带时间标记的原对话。当前 7 个听辨或听写目标需要播放依据。考查 `prepare` 过去式等词形题可独立用文字完成，即便教材也提供了示范音频。
- `exercise.answer_audio` 表示该词形题的原音含答案。开始播放后即按线索处理，答题时携带当前题次 `played_task`。同标签页用题次标记支持刷新，提交完成或退出时清除。浏览器禁用存储或换端时，提交前的播放状态可能丢失。
- 当课堂返回 `exercise.listening_check` 时，[播放器](../frontend/src/modules/classroom/LessonMaterial.tsx)核对浏览器连续播放的时间范围。播放到结尾且范围覆盖本题音频，才在本次 `answer` 中附上 `played_task`，值为当前 `task`。只有点播放、中断、定位到末尾或换题都不能取得新题的播放依据。刷新后须重新听完。播放本身不提交答案。评分后仍可复听，但不会补记听辨或改变下一题的记录。
- [服务端](../backend/app/agent/skills/adaptive/evidence.py)按课次、事件、版本、题次和题型校验。错题次返回 409，无对应音频任务或混入其他操作返回 422。通用 v1 教材课堂可在带版本的 `text` 事件附相同字段。旧客户端省略该字段仍能完成作答。没有新增设备权限、外部合成或音频上传。
- 播放完成由学生端报告，可核对本题是否播完。系统无法据此判断学生当时是否专心、设备是否发声或是否真正听懂。见[听辨与文字的记录规则](student-memory.md#听辨与文字怎样分开记录)。

实体互动和收音需要分别授权。仅支持 `127.0.0.1` 或 `localhost` 的 HTTP 本机来源，端口限 5173 或 8000。设备操作异常保留平板进度。

### 口语课自动收音

1. 先连接悟空并开启机身麦克风权限。在「校园问路与指引」勾选「同意本课由悟空自动收音，听清后自动提交」，或在课中打开「悟空收音设置」同意。默认关闭，授权只对当前打开的课堂有效。浏览器可能使用在线语音识别服务。收音不授权 Ava 合成、朗读、模型推理或肢体动作。
2. 显示「悟空正在听」后直接说英语。地图题先点选路线，换路线会取消旧收音。判定完成后先看反馈，再点「下一题」。听清了但意思不明时，先显示原话并请学生澄清，不计入对错。需要澄清或答错后可以重试时，悟空会在原题重新等待回答。学生可以改用文字，收音期间仍可主动求助。
3. [识别器](../frontend/src/modules/classroom/lessonMicrophone.ts)仅接收悟空传入的音轨。客户端沿用 Chrome 140 及以上的版本检查，还需浏览器支持指定音轨识别。无可用设备时保留文字作答，不回落到平板麦克风。全部片段都为终稿且最低识别置信度达到服务端给出的 `auto_submit_confidence` 时才自动提交。当前试用 0.90，还需实机校准。若缺少置信度或结果不确定，请先核对、修改、确认或重说。没有听清时应等待学生确认。选择单次收音时须手动核对、填入并提交。
4. [话轮控制](../frontend/src/modules/classroom/useLessonListening.ts)会在编辑、播放、提问或展开实体控制面板时让出话轮。失焦、切后台、暂停、安静、退出、刷新和设备断流后需重新开启。提交失败时在本页保留转写，先核对再重试。

**等待确认**　[收音确认状态](agent-validation.md#等待确认时重新收音)跟随题次。提示和插问改变课堂版本，编辑或清空文字也不会自动开麦。点「再说一次」重新收音，点「确认提交」提交核对后的文字。收音回执仍按版本校验。

[收音服务](../backend/app/agent/skills/adaptive/voice.py)沿用设备锁。仅在明确开启自动提交且收到首个非空音频块后，在进程内为该课堂保留一次提交资格，最多 40 秒。新收音替换上一次资格。自动提交时，`/turns` 的 `answer` 操作沿用收音的 `event_id`，并携带 `recognition.task` 和 `recognition.confidence`。服务端等待原音轨释放，检查课次、题次、版本、选点和阈值。置信度来自浏览器，不能证明发音或知识是否正确。通过检查后才进入与文字作答相同的评分和记忆流程。重复、过期和不匹配的结果不能再次评分。

### 选课后准备悟空语音

在「校园问路与指引」的开课设置中勾选「同意让 Ava 在线提前合成本课必做对话」，再点「开始本章学习」。浏览书架、关闭设置、启用模型或开启收音都不会代替这次授权。已开课时也可以在「连接实体悟空」里开启。自动收音时该面板名为「悟空朗读与表情」。语音尚未备好时可以直接答题。

1. [学生端](../frontend/src/modules/classroom/useLessonVoice.ts)收到成功开课的题目后，在后台请求准备语音。每完成一项教材任务，按新进度再请求一次。求助、重试和加练不推进预备范围。
2. [服务端](../backend/app/agent/skills/adaptive/narration.py)校验本人的运行中课堂、版本、安静设置和有效时间。按锁定的教材版本和本课 A 或 B 路线，取未完成的前 4 项必做台词。只允许预审过的公开英文原句。听力沿用教材录音，写作、学生回答、即时纠错和模型生成的场景均不预送。
3. [语音缓存](../backend/app/speaking_cache.py)按 Ava 版本、语速与完整文本匹配，预备和朗读均使用 0.85 倍速。缺失或损坏时才调用 Ava，转为 16 kHz 单声道 PCM16 WAV，校验后原子写入 `backend/data/ava` 或 `WUKONG_AVA_CACHE` 指定的目录。同一句正在准备时，点朗读可复用结果。默认目录已排除在 Git 之外。
4. 关闭「提前合成」、切换安静模式、暂停、退出或离开课堂会停止后续请求。已发送的一句可能完成并留下公开缓存。刷新或恢复后需重新开启。网络或写盘异常时页面可重试，只补缺失音频。已备好语音仍需在「连接实体悟空」中明确选择朗读并点击发送，受原真机锁与防重规则保护。

在线朗读依赖后端的 `edge-tts` 和可用网络。[音频转换](../backend/app/wukong_transport.py)优先使用 `ffmpeg`。在未安装 `ffmpeg` 的 macOS 上，已按目标语速合成的 MP3 可用系统自带的 `/usr/bin/afconvert` 转为 WAV。其他系统或另需调整播放速度时请安装 `ffmpeg`。

### 扩展书架和替换依赖

[CourseDefinition](../backend/app/agent/skills/adaptive/tracks.py) 由服务端注册，教材 JSON 不能导入代码。用 `key`、`module_type`、`label` 和 `targets` 描述课型，提供 `freeze`、`syllabus`、`task`、`practice` 和 `assess`。按需提供情境、作品记录和先修关系。书目新增章节时须使题目标识唯一且知识点有效。单章导入异常会提示并尽可能保留已有版本，不妨碍其他有效章节开课。

**扩展课目标**　课程标识随学习进度保存。复用 `access`、`destination` 等目标名时，按本课注册的评分器判定，复习和重算不套用内置口语条件。参见[反义词对照](agent-validation.md#扩展课复用目标标识时判定不一致)。

必做的 `task` 无法生成时保留断点。可选的 `practice` 抛错、结构不合法或示例不能通过本地评分时，当前课略过尚未发出的这道加练，提示学生并保留复习资格。换题失败保留已展示的加练。必做与其余加练均结束时正常结课，不伪造成绩。

参考可执行的[词汇课示例](../backend/tests/test_classroom_extensions.py)和[独立数据库示例](../backend/tests/test_classroom_store.py)。`create_runtime(courses=[VOCABULARY], store=Store(connect))` 将课型和存储限定在该 Runtime。`connect()` 每次返回新的 SQLite 连接，设置 `row_factory = sqlite3.Row`。登录、教材、执行记录和记忆使用同一存储。成绩、证据与进度共用一次提交。当前只验证了 SQLite。

`model_factory` 可注入实现结构化输出的服务，书架保留逐轮授权限制。`device_factory` 按会话创建适配器，见下文预览示例。教师或学生在本人授权范围用 `GET /api/v1/students/{student}/courses/{unit}/evidence` 查询教材证据。同范围的教师可以用 `POST /api/v1/students/{student}/courses/{unit}/evidence/invalidate` 排除误判。原版口语课的 `/evidence` 接口继续独立工作。

有关表关系、写入和遗忘策略，见[学生记忆说明](student-memory.md)。这些是本地试用参数。每次课默认 45 分钟，用尽后允许续课。待确认项见[需求与开发原则](../REQUIREMENTS.md)。

## 本地试课

Python 3.12，从仓库根目录执行。仅启动 v1 时不需要构建 React。

```sh
cd backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python agent_demo.py
```

已有虚拟环境可直接执行最后一行。打开 [调试台](http://127.0.0.1:8134/api/v1/debug)，复制终端一次启动有效的令牌，选口语或写作，点击「新建演示课」。演示课使用教材判定和模拟回执，不请求云模型。口语可输入 `Hi! Where are you going?`，指图使用 T、R、H。写作首题按 `社交媒体|大学生|人际交往|100-150` 格式提交。保留会话 ID 即可在重启后用新令牌重新连接。调试台不保存令牌。演示库是 backend/data/agent_demo.db。请勿将终端输出重定向到日志。

原课堂仍按 [项目说明](../README.md) 启动。app.main 和 classroom 同时提供 v1 和旧接口。原页面不必填写 v1 令牌。Android 独立包使用旧版依赖，不加载新 Runtime。建议服务端单独使用 app.agent.server，它只提供 v1、文档和调试页。每个 SQLite 文件只启动一个进程、一个 worker。避免与原课堂共用同一 DB_PATH 并行启动。隔离服务不启动传输配对监听。

## 受控启动与调用

使用仅教师可访问的终端。WUKONG_ACCOUNTS 是环境变量 JSON 数组。每个令牌应随机、唯一且至少 32 字符。相同 owner 的教师共享命名空间。学生记录还须包含 student，且只能访问自己在该 owner 下的课堂。未设置凭证时仅开放健康状态、静态调试页和文档。不要把令牌放在 URL、仓库或数据库中。

```sh
# 在 backend 目录
export TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export WUKONG_ACCOUNTS="$(.venv/bin/python -c 'import os,json;print(json.dumps([dict(owner="school",role="teacher",token=os.environ["TOKEN"])]))')"
export DB_PATH=data/agent_v1.db
.venv/bin/python -m uvicorn app.agent.server:app --host 127.0.0.1 --port 8134 --workers 1
```

下例在能读取同一 TOKEN 的终端执行。也可在 [Swagger UI](http://127.0.0.1:8134/docs) 使用 Authorize。完整合并版 [OpenAPI](openapi.json) 包含旧接口，独立服务的 /openapi.json 仅包含 v1。

```sh
base=http://127.0.0.1:8134/api/v1
auth="Authorization: Bearer $TOKEN"
sid=$(curl -fsS -H "$auth" --json '{"student":"sample","skill":"speaking","mode":"demo","scenario":"A"}' "$base/sessions" | .venv/bin/python -c 'import sys,json;print(json.load(sys.stdin)["id"])')
curl -fsS -H "$auth" -X POST "$base/agents/$sid/start"
curl -fsS -H "$auth" --json '{"event_id":"answer1","type":"text","text":"Hi! Where are you going?"}' "$base/sessions/$sid/events"
curl -fsS -H "$auth" --json "{\"session_id\":\"$sid\",\"arguments\":{}}" "$base/tools/lesson.get_progress/execute"
curl -fsS -H "$auth" "$base/sessions/$sid"
curl -fsS -H "$auth" "$base/traces/$sid?event_id=answer1"
curl -NsS -H "$auth" "$base/sessions/$sid/stream?after=0"
```

一个 Agent 绑定一节课，agents 与 sessions 为同一 ID 的两个入口。start、普通输入、工具执行异步返回作业，使用 GET /api/v1/executions/{id} 核对 completed 后再读进度。提交成功只代表入队。取消使用 POST /api/v1/executions/{id}/cancel。重传沿用 event_id，失败后明确重试使用新 ID。interrupt 直接暂停。restore 会暂停运行中的会话，GET 只读。重置后使用新的事件 ID。

教材技能通过 `versioned_events` 指定 text、voice、click、point 和 help 必须附当前 `version`。已入队的同一事件返回原作业，新事件缺版本返回 422，入队前发现过期返回 409，消费与提交时再次核对。`validate_activation` 在启动或续课的写入事务内检查同一学生和章节。已有课堂时 v1 不会启动第二节，409 响应头 `X-Existing-Session` 给出原会话。旧库有多个暂停断点时，先暂停当前运行的课堂再切换。

full 为默认在线模式。由服务端配置 DEEPSEEK_API_KEY 或项目原有钥匙串。完整课缺少凭证或推理异常时保留进度。quick 为口语快速规则练习，写作 quick 和 demo 共享本地检查。完整课会把必要文字、教学档案与近期学习摘要发给官方模型。只有具备授权的数据才可用于在线模式。v1 不接收音视频，camera 仅接受 hand、away、present 分类并检查 visual_consent。语音输入提交转写文字。旧课堂的 Ava、Chrome ASR、缓存和机身媒体权限仍见 [口语说明](speaking-agent.md)。

每个回合最多 4 次规划、16 次工具调用、40 秒，课堂技能 35 秒，普通工具默认 5 秒。默认 v1 模型单次预留 700 个输出 token，书架服务预留 480 个。每次尝试扣减序列化输入字节、请求余量和输出预留，每轮合计上限 64000。默认只限制用量。配置 `WUKONG_TURN_COST_LIMIT` 后，还需按同一币种填写 `WUKONG_INPUT_PER_MILLION` 和 `WUKONG_OUTPUT_PER_MILLION`。缺少正数单价或预计超限将阻止调用。调用前按预估值扣减预算，调用后记录服务商返回的用量，费用以服务商账单为准。

## 架构与迁移边界

```mermaid
flowchart TB
  AA[学生书架] --> AB[学习账号与课堂接口]
  AB --> R
  A[v1 调试台或客户端] --> V[FastAPI v1]
  V --> R[AgentRuntime]
  R --> B[会话 FIFO 与定时器]
  B --> C[ContextManager 组装本轮上下文]
  C --> K[SkillRegistry]
  C --> N[MemoryManager]
  C --> L[run_turn]
  L --> T[Registry 与 Policy]
  T --> E[Engine]
  E --> S[当前 Skill]
  S --> Q[口语课程]
  S --> J[写作课程]
  S --> AC[教材课与加练规划]
  AC --> AD[受限生成与本地评分]
  AC --> F
  S --> P[Planner]
  P --> M[模型 Provider]
  P --> T
  E --> D[模拟器与平板状态]
  E --> X[可选 BackendAdapter]
  R -->|版本校验与提交| N
  N --> F[可选 SkillMemory]
  N --> DB[(SQLite)]
  F --> DB
  R --> H[Trace 与 SSE]
  O[旧口语输入与写作下一步] --> Y[Classroom 内部绑定]
  Y --> E
  E --> U[原课程判定与原数据库]
  Y --> W[仅已认领设备指令]
  W --> G[悟空原保护锁与真实回执]
```

| 改动目标 | 入口 | 责任 |
|---|---|---|
| 调度和控制 | [AgentRuntime](../backend/app/agent/runtime.py) · [run_turn](../backend/app/agent/loop.py) | 排队、版本、超时、暂停、终止、语音保护、提示冷却和通用教学工具选择 |
| 课程接入 | [Skill 和 SkillRegistry](../backend/app/agent/skill.py) · [内置课程注册](../backend/app/agent/skills/__init__.py) | 统一校验标识、教学元数据、工具名、异步入口和 Pydantic 模型。开课时检查必需工具的可用性 |
| 教学规则 | [口语](../backend/app/agent/skills/speaking/skill.py) · [写作](../backend/app/agent/skills/writing/skill.py) | 课程内容、评估、反馈、总结和可选专项事件。口语负责复练答题与出卡期间的提示抑制 |
| 课堂上下文 | [ContextManager](../backend/app/agent/context.py) | 为每个作业构建 Context，绑定当轮技能、设备、回执记录和模型视图，限制对话长度与快照大小 |
| 学生记忆 | [MemoryManager](../backend/app/agent/memory.py) · [Store](../backend/app/agent/store.py) | 按账号、学生和课程检索，暂存进度、经历、总结和教师备注，跟随作业事务提交或回滚 |
| 口语长期重点 | [SpeakingMemory](../backend/app/agent/skills/speaking/memory.py) · [证据提取](../backend/app/agent/skills/speaking/evidence.py) | 恢复卡片、检查修订号、保存重点和可核验的学情证据，处理 v1 学情查询与清除 |

自定义课程可以只注册自己的技能和工具。默认服务在 `create_runtime()` 里组合内置课程和旧课堂桥接。通用 Runtime、Loop 和模拟器可单独运行，详情见[独立扩展测试](../backend/tests/test_agent_modularity.py)。

旧口语会话仍由 speaking_api.apply 校验版本和写入，原写作步骤仍由 agent_engine.plan_writing 处理。两者通过 Classroom 内部工具进入共享执行引擎。旧机器人派发只接受同源课堂已经认领且 running 的指令，仍由 speaking_robot.perform 检查姿态、播放和回位。麦克风依然在既有锁和话轮检查下开启。旧端点的身份边界没有整体迁移，禁止将合并服务直接暴露到公网。旧课堂的页面定时器、原数据库与 v1 作业、记忆和历史彼此独立。v1 独立调试页只控制模拟设备。

## 回合与工具

```mermaid
sequenceDiagram
  participant U as 学生或定时器
  participant R as Runtime
  participant C as ContextManager
  participant N as MemoryManager
  participant L as Loop
  participant E as Engine
  participant K as 当前 Skill
  participant M as Planner
  participant DB as SQLite
  U->>R: 事件与课程要求的版本
  R->>DB: 按会话去重，核对运行状态与版本
  R->>C: 使用当前快照创建独立上下文
  C->>N: 读取学生档案与本课程记忆
  C-->>R: Context
  R->>L: 执行一轮
  L->>N: 已开课时先刷新课程记忆
  L->>E: 课堂工具调用
  E->>K: 校验权限后运行课程
  opt 需要在线推理
    K->>M: 当前任务与评价约束
    M->>C: 读取筛选后的模型上下文
    loop 有工具请求且预算充足
      M->>E: 校验并执行单个动作
      E-->>M: 回执或可恢复错误
    end
    M-->>K: 结构化教学决策
  end
  K->>E: 编排必要输出并等待回执
  K-->>L: 经 Engine 返回评估结果
  L->>N: 首轮创建课程后恢复长期重点
  L->>C: 追加对话，暂存进度与课程总结
  L-->>R: 本轮结果
  alt 作业仍有效
    R->>DB: 开始事务，核对作业仍在运行
    R->>N: 通过同一连接提交课程与通用记忆
    N->>DB: 校验修订号，合并最新经历
    R->>DB: 按版本写入快照和终态事件，提交事务
  else 失败或取消
    R->>DB: 丢弃本轮更新，保留已提交的进度
  end
```

```mermaid
stateDiagram-v2
  [*] --> created
  created --> running: start
  running --> paused: pause / restore / 服务重启 / 到时
  paused --> running: resume
  running --> completed: 课程验收
  running --> stopped: stop
  paused --> stopped: stop
  created --> stopped: stop
  stopped --> created: reset
  completed --> created: reset
  paused --> created: reset
  running --> created: reset
```

```mermaid
flowchart LR
  A[模型或调用方] --> B[工具注册表]
  B --> C{权限、设备模式与输入有效}
  C -->|否| X[拒绝或失败记录]
  C -->|是| D[超时与资源锁]
  D --> E[异步 handler]
  E --> F{输出和关键回执有效}
  F -->|否| X
  F -->|是| G[回传结果并评估]
  G --> H{仍需规划}
  H -->|有预算| A
  H -->|结束| I[提交]
```

每个会话最多排队 32 条，全局同时执行 8 个任务。没有事件时消费者退出。静默提示使用一次性计时器，学生发言期间抑制，重复观察按冷却时间合并。模拟语音、表情和动作使用独立资源锁并发执行。物理动作不会从 v1 发出，模型不接触任意角度、设备解锁或物理重试。回放只读取记录。

## SQLite 和 SSE

| 表 | 写入与恢复 |
|---|---|
| agent_session | owner、student、配置、状态、版本和课程快照。工作中的修改保留在本轮 Context，成功后落库。最近 80 条摘要，另含原课程结构 |
| agent_job | 会话和事件 ID 唯一。保存作业状态和结果。重启时未完成任务标记 interrupted，输入队列不重放 |
| agent_trace | seq 递增，sid、时间、事件类型、三个关联 ID、结构化摘要。执行过程与最终提交分开记录 |
| agent_memory | owner、student、key 联合主键。profile、progress、last_speaking、last_writing、最近 30 个突破事件和教师备注。默认有效 90 天，启动或读取清理过期记录 |
| speaking_focus_memory | 按 owner、student、source 保留口语重点与掌握状态。模拟与正式来源分开，重点跨课保留，无通用 KV 的 90 天期限 |
| learning_evidence、learner_state、review_plan、coach_offer | 由口语记忆适配器沿用已有迁移。证据采集默认关闭，详见[个性化交付范围](design/personalized-agent.md) |
| course_book | 每个章节、版本一份只读教材内容及当前版本标记 |
| course_account、course_login、course_throttle | 桌面端学习账号、凭证摘要与节流计数。分开管理 v1 教师授权 |
| course_student、course_evidence | 个人偏好、错因和跨课重点，另存按题次去重的证据。启动时清理超过 90 天的证据，不按此期限清空未掌握重点 |
| course_generation | 仅保留 owner、student、unit 与清除后的版本下限。防止旧确认在新课重用，不含成绩或作品 |
| course_checkpoint | 证据写入前的知识点状态及排除记录。未完成重试跨过保留期时，用快照中的 `retry_prior` 衔接首次作答前的状态 |
| course_dispatch | 教材课堂显式真机操作的认领和回执状态，按会话与版本去重。删除整章后，迟到回执不能重建执行记录 |
| course_capture | 按会话与请求标识认领一次收音，单会话同时最多一个有效请求。只存操作状态，不存录音和转写 |

已提交的阶段性作文和定稿保存在课程快照中，清理逐题证据或退出登录仍可在下次登录回看。未提交的本页草稿在浏览器 `sessionStorage` 按会话与题次保留最多 12 小时，确认退出后清除。[账号变更通知](../frontend/src/modules/classroom/account.ts)由应用接收，即使某标签页已切到原版课堂，也能清除其中的书架草稿，不影响原版课堂。优先使用 BroadcastChannel，不支持时使用同源存储事件。两者都不可用时，其他标签页需要刷新核对登录状态。学生可[排除误判或清除本章记录](student-memory.md#怎样核对和纠正记录)。升级前停止服务并备份 SQLite 文件，回退时停服再切回原版本。原表和迁移校验值保留，旧版看不到新增表中的课程记录。

### 上下文与长期记忆

* **单轮**　`ctx.local` 存放临时值，例如本轮判题前的答案数。工具计数和模型预算逐轮重建。只有调用 `ctx.planner` 时才创建模型实例。
* **单节课**　`ctx.snapshot` 存放当前任务、课堂对话、技能状态与未完成的复练题。每次执行读取独立副本。主课保留最近 80 条对话，快照序列化后沿用 100 万字符上限。专项答题不推进主课。另一节课已经更新复练卡时，旧卡提交会返回 `focus_changed` 并刷新快照。
* **跨课**　`ctx.memories` 只带入本课程的进度、经历和上次课总结，以及同一学生的共享档案和教师备注。新经历带有 `skill`，同一学生合计保留 30 条。提交时读取最新列表，避免另一节课在等待模型期间追加的记录被覆盖。旧版缺少课程标识的经历仍能通过授权的学生记忆接口查看，模型不使用它们。
* **发给模型**　默认随请求附带当前课程最近 3 条经历。模型通过 `memory.get_learning_history` 可查本课程保留的经历。口语技能自行提供上次口语弱项。旧课堂摘要仅在 `use_legacy_profile` 已启用且账号归属校验通过时加入，范围见[授权画像](agent-runtime-v2.md)。
* **提交失败**　工具和模型执行期间不持有写事务。作业、课程记忆、KV、快照与终态事件共同提交。版本冲突、写入失败或快照超限会回滚。已发生的工具调用及其执行记录仍然可见。

profile 支持等级、掌握点、薄弱点、语法、发音、偏好、复习计划。教师 PUT profile 可带 ttl 秒数。教师 DELETE memory 前须暂停该学生所有运行中的课。清除范围包含 KV、口语重点、分析证据和偏好，同时移除该学生 v1 快照中残留的复练卡。其他快照内容、执行历史与独立旧课堂数据仍保留。请按部署要求另设留存和备份策略，限制 SQLite 文件访问。其他数据库与向量服务仍需适配事务。

GET /api/v1/sessions/{sid}/stream 使用带授权头的 fetch 或 curl。每个 SSE 帧的 id 为 seq，event 为 kind，data 为 Record JSON。断线使用 after=最后收到的 seq，历史查询每页最多 200 条。空闲每 15 秒发送注释心跳。trace_id 等于作业 ID，event_id 对应输入，tool_call_id 唯一标记一次调用。/traces/{sid} 与 /sessions/{sid}/history 支持这三个筛选参数。事件包括 student.input.received、agent.state.changed、model.called、agent.decision.created、tool.execution.started/completed/failed、robot.state.changed、lesson.evaluated、lesson.progress.updated、memory.updated 和 system.error。工具完成不保证回合已提交，核对执行状态和版本。

## 扩展示例

在后端的应用组装代码中创建 Runtime，先注册工具和技能，再调用 `runtime.initialize()`。以下示例使用一个本地词数工具，注册一节独立的英语表达课。工具只向技能开放。

```python
from app.agent import create_runtime
from app.agent.skill import Skill
from app.agent.tools import Content, Tool


async def word_count(params, ctx):
    return {"data": {"words": len(params.text.split())}}


class Intro(Skill):
    skill_id = "intro"
    description = "练习一句英语自我介绍"
    learning_objectives = "用至少四个英文单词介绍一项爱好"
    required_tools = ("lesson.word_count", "tablet.show_question")
    prompts = "Tell me about a hobby in four or more words."
    success_criteria = "本例只检查词数"
    assessment_policy = staticmethod(lambda words: words >= 4)
    completion_conditions = "词数达标一次"

    async def run(self, ctx):
        if ctx.event.type == "ready":
            ctx.snapshot.update(task="intro", feedback=self.prompts)
            await ctx.call("tablet.show_question", {"text": self.prompts})
        elif ctx.event.type in ("text", "voice"):
            result = await ctx.call("lesson.word_count", {"text": ctx.event.text})
            if self.assessment_policy(result["data"]["words"]):
                ctx.snapshot.update(task="done", completed=True, feedback="Thank you!")
            else:
                ctx.snapshot["attempts"] += 1
                ctx.snapshot["feedback"] = "Add one more detail."
        else:
            await ctx.call("tablet.show_question", {"text": self.prompts})
        return ctx.progress()


runtime = create_runtime()
runtime.engine.registry.register(Tool(
    "lesson.word_count", "统计英文单词", word_count, Content, idempotency=True,
))
runtime.skills.register(Intro())
```

Skill 实例由多节课共享。每个学生的数据放在 `ctx.local` 或 `ctx.snapshot`。默认输入和状态模型为 Event 和 LessonState。课程可覆盖 `summary`、`material`、`model_context`、`suppress_hint`、`handle_auxiliary` 或 `followup`。有独立持久化需求时实现 SkillMemory 的 `initialize`、`restore`、`commit`、`forget`，这些同步方法使用传入的数据库连接，不自行提交或调用外部服务。

从 `backend` 运行以下命令可验证独立词汇课的注册、错误重试、结课、历史写入和进程依赖。

```sh
.venv/bin/python -m unittest tests.test_agent_modularity -v
```

新设备先做模拟适配。生产硬件需另行实现受监督入口、权限校验、紧停和回执，保持通用 execute 对实体动作拒绝。

```python
from app.agent import create_runtime
from app.agent.adapters import FutureRobotAdapter

def preview_device(sid):
    return FutureRobotAdapter(
        "desk",
        gestures={"nod": "head_nod", "rest": "idle"},
        expressions={"grin": "smile", "smile": "ready", "thinking": "thinking"},
        speech=True,
    )

runtime = create_runtime(device_factory=preview_device)
```

上述映射只预览语义动作名。自定义模拟设备须声明 `simulated = True`，通过 `execute(name, params)` 返回字典。查询状态和连接操作返回布尔值 `connected`，查询能力返回 `capabilities` 列表。动作成功返回 `status="completed"`。回执携带的模式和动作必须与请求一致。状态缺失或类型不正确时接口返回 503。参见[设备契约测试](../backend/tests/test_classroom_devices.py)。

外部服务只在运维注入后可用，默认无地址。以下是构造示例，不会主动发请求。配置前应确认学生数据处理授权。服务端绑定服务名、操作和固定 HTTPS 地址，禁止模型指定目的地。使用 Bearer、5 秒 HTTP 超时、无重定向、写入不重试。LocalBackend 和 MockBackend 使用同样的二元键映射异步函数。结果含 mode 和 data 或 error。九类服务名见 adapters.Service。

```python
import os
from app.agent import create_runtime
from app.agent.adapters import RestBackend

backend = RestBackend(
    {("LearningRecordService", "save_progress"): os.environ["APPROVED_PROGRESS_URL"]},
    os.environ["SCHOOL_TOKEN"],
)
runtime = create_runtime(backend=backend)
```

## 回滚和审查

本次模块化改造以 `c9ddf46` 为基线，沿用既有数据库结构和迁移文件。回到该基线时先停服，使用 SQLite backup 备份，切回代码后再启动同一数据库。请保留原表。[旧版回滚 SQL](agent-rollback.sql) 会删除四张 v1 表，仅适用于移除最初引入的 Runtime 数据。

在本分支执行 `git diff c9ddf46...HEAD -- backend/app backend/tests tests docs` 可审查本次变更。验证结果见[验收报告](agent-validation.md)。
