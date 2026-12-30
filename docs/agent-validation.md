# Agent Runtime 验收与代码审查

## P0 连续课堂

使用最新本地 P0 学习账号验证听力 11 题、口语 20 题、写作 12 题。按题核对音频、表情、课程计划、完成动作和回位。检查口语第 17 题后输入法是否收起，并在提交各章最后一题后等结课反馈完成。每一轮只统计实际完成的通道。静止回合没有动作是预期结果。

离线测试见 [连续联动回归](../tablet/p0/test_course_link.py)。构建后在仓库根目录运行 `python -B tablet/p0/test_course_link.py`，或把环境变量 `P0_VOICES` 指向本地语音包并在同级 web/social 目录准备教材录音。该测试使用模拟桥接并隔离账号和数据库。

## P0 平板朗读与原版入口

以教学证据分支的 `cda499c` 为基线。此处只记录 media11 的验证结果。

- **教学与界面**　区分问路、路线用时与场地活动时长。补测四个扩展课同名目标。用模拟课堂核对第 17 题提交后键盘视口恢复、一次进入第 18 题及重试焦点。听力加练按本题已有录音启用中英文朗读。
- **录音与回执**　固定教材录音经 [P0 独立工程](../tablet/p0/README.md) 打包。读题时仅允许已选音色和服务端核实的本题录音，表情由课堂状态选定。查询不重发。新版本保留升级或暂停前同一教学话轮的回执，下一话轮不沿用旧结果。错误录音、未连接、设备忙、部分成功、丢失回执和并发重试通过模拟测试。
- **平板验证**　iPA2575 上原位更新 P0 独立包。登录中的模拟账号在书架和章节卡片分别打开原版 1.0，两处均到达原版入口，点击跳转未产生 P0 POST 请求。系统返回后保留书架或选章位置，三章作答次数仍为 1、17、0，历史朗读和表情完成回执可读。原版应用未更新。
- **范围**　原版入口已实测，P0 只读连接成功。机身播报和表情使用模拟桥接回归，未验证实际声学效果。未调用麦克风或摄像头。

## 本次模块化改造

基线为 `c9ddf46`，开发分支为 `refactor/agent-skill-boundaries`。本次把课程判断移出 Runtime 和 Loop，拆分内置技能，统一管理课堂上下文、通用记忆与课程记忆提交。入口和示例见[运行手册](agent-runtime.md)。

**验收状态**　下表为原分支历史结果。合并后的本地修复与测试见[本轮离线回归](#本轮离线回归)。

| 验证 | 结果 | 核对方式 |
|---|---|---|
| 后端回归 | 主分支基线 253 项，`34e47ed` 时 342 项，`01006a6` 时 399 项，`09fbea5` 时 427 项，本轮 459 项通过 | Python 3.12，临时 SQLite，包含独立进程、并发、取消、语音准备、口语收音和失败恢复。另从 Git 归档运行一键检查，构建产物与浏览器测试版本一致 |
| 新增课程 | 通过 | 单独运行词汇课和抽题工具，完成答错、重试、结课及记忆写入。进程未加载内置课程、USB 和无线设备模块。另通过独立服务 HTTP 接口验证教师不能直接执行仅限技能使用的工具 |
| 课堂与个人记忆 | 通过 | 同一学生两节课可并发追加记录，旧题卡刷新后不误判，写作提示和模型历史工具不会读入口语弱项。注入写入故障后，重点、学情证据、快照与 KV 一起回滚 |
| 新技能自有记忆 | 通过 | Runtime 启动后注册带独立数据表的课程，验证只初始化一次、失败重试不重复写入、按学生清除 |
| 双向兼容 | 通过 | 旧代码生成两次同类错误的暂停课，新代码续课答对一道复练，再切回旧代码继续主课。各阶段 SQLite 完整性检查通过，旧表定义和迁移校验值保持一致，教材表与索引按增量添加 |
| OpenAPI | 一致 | 合并服务生成的规范与 [openapi.json](openapi.json) 相同，共 94 个路径，其中 14 个学生课堂接口。独立服务的 36 个路径与合并版 v1 定义完全一致 |
| 前端 | 通过 | TypeScript 类型检查、Vite 构建、两项写作算法脚本。写作停顿提示中的模型配置按钮可用，未启用模型时没有取景请求 |
| 浏览器回归 | 通过 | Chrome 与 Playwright 的 40 组原课堂及 Runtime 场景通过，含同脚本的多种配置。另跑学生书架、临时词汇课、跨课复练和独立练习模式。学生端以平板横屏、竖屏和触控模拟验收 |
| 文档与工具 | 通过 | Ruff 检查、4 项个性化数据结构测试、手册中的 Intro 技能开课和结课、5 张 Mermaid 图解析与渲染 |
| 平板课程资源 | 通过 | 在临时目录运行打包脚本，校验归档完整性和共享 Python 模块。未安装 APK |

本次使用合成学生数据、本地模型夹具和模拟设备。单独获准使用 4 句公开教材对白测试在线 Ava 合成。未调用线上大模型推理或语音识别，未连接实体机器人、摄像头、麦克风和学校业务系统。平板测试使用浏览器和网页预览，实体平板、Android 独立包和教学效果仍需现场验收。

### 书架和跨课记忆

- [教材清单](textbook-inventory.md)的三章共 43 项必做通过本地核验。浏览器在口语课插入 2 项针对性练习，教材 20 项全部按顺序完成。写作定稿可以从学习记录重新查看。听说两项原视频缺失，有明确的音频替代提示。未做正式原书逐页校勘。
- [课堂测试](../backend/tests/test_classroom_catalog.py)覆盖账号隔离、登出撤销、教材版本固定、课时用尽暂停、重复事件、事务回滚、生成校验、模型超时回退、真机操作去重和重启恢复。清理过期的逐题证据后再次打开课堂，未掌握重点仍保留。
- 实际启动三个独立的本地后端进程，按顺序复用同一临时库。问路课两题混用时间和距离单位。进程重启后恢复 9/20 和第 10 项第一次错答。第一节课完成 20 项教材任务，另安排 2 项加练。下次启动预排 1 项加练。跨课换题独立答对后，第三次开课保留 20 项必做且不再安排该加练。全程没有真机认领记录。
- 本地试用与原版课堂的记忆表分开。书架按章节计算复习到期、换题复测与复发，支持排除判定、重算和按范围清理。学生及同一授权范围的教师使用教材记录专用接口，详见[学生记忆说明](student-memory.md)。

### 评分与记忆复查

在 `09fbea5` 上，旧的 427 项测试均通过，但临时账号仍能复现下表中的误判。修复后使用独立 SQLite、模拟收音和本地教材音频重新验收。增加 32 项后端测试，并把听写复测、插问和新路线表加入平板浏览器回归。

| 旧行为 | 修复后实测 | 复现入口 |
|---|---|---|
| 选对开放路线，说出“避开它”也被判对，第二课误报掌握 | 第 17 题，A 情境选 Glass Hall 后说 “Avoid Glass Hall.”，B 情境选 Market Ramp 后说 “Avoid Market Ramp.”。两次都指出了点选与说法冲突。各情境连续说错两次后，「临时改道」仍是重点，追加 1 项练习。模拟识别置信度为 0.98 | [自动提交](../backend/tests/test_classroom_auto_voice.py)、[方向判断](../backend/tests/test_classroom_directions.py) |
| 第 1、5、8、19 题分别接受了询问去年旅行、背离广场、否认坡道位置和从终点向校门带路 | 原例均不再获得独立正确。检查当前目的地、否定范围、指图和途经顺序。无法判定时先澄清，保留题次 | [任务意图](../backend/app/agent/skills/adaptive/curriculum.py)、[指路核验](../backend/app/agent/skills/adaptive/directions.py) |
| 列错无台阶路线后，答对“能否走楼梯”就能解除复练 | 第 7 题两次答 “Neither Market Ramp nor Glass Hall is step free.” 后，改用新路线表复测列举能力。下一课答对第 2 题仍保留该重点。跨课独立列对路线后才撤下未展示的加练。每节仍有 20 项必做 | [细分目标与回退](../backend/tests/test_classroom_oral_focus.py)、[平板路线表](../tests/classroomTransfer.cjs) |
| 听写题 `lis-q3` 错填两次 `history`，两课只填 `math` 从未播放原音也能掌握 | 只填文字保留成绩和复习资格。中断、跳到末尾、已评分后补听和其他题次的播放都不能补记。分别在对话加练和下一课的单句填空中听完原音再独立答对，才解除重点。只改变前置对话长度仍算同一加练 | [播放与复测](../backend/tests/test_classroom_listening_evidence.py)、[浏览器连续三课](../tests/classroomEvidence.cjs) |
| 在 `prepared` 题问 `headphones`，或在问路开场问 `seconds`，都会记受助并多加 1 题 | 两例首次答对均计独立完成，未新增加练。实际解释本题的词形、举例泄露答案或帮忙排除选项仍计受助。答对 `gather` 不能解除 `prepare` 错点 | [插问与解释](../backend/tests/test_classroom_explanation.py)、[词形复测](../backend/tests/test_classroom_focus.py) |
| 写作加练更换兴趣后，同一修订题会被当作新题 | 同一组草稿只改兴趣或重排选项，仍只算一种任务。模拟旧题号回放后，两次独立成绩都保留，完成另一道修订任务才确认掌握。暂停中的段落、题次与作文预览保持不变 | [写作复测与旧记录](../backend/tests/test_classroom_upgrade.py) |

[加练组合检查](../backend/tests/test_classroom_practice_matrix.py)遍历四种兴趣和三个难度，核验 1,608 组配置（口语 612、听说 588、写作 408）。核对示范答案可提交、归属正确、相同作答条件未重复计算，以及教材库内容没有被改动。这里统计的是配置次数，包含同一道题在不同条件下的检查。

**升级、回退和再升级**　用 `c9a79ea` 生成有旧版听写掌握和口语归组问题的临时库。连续两次启动新版后，63 条原始证据逐条不变，重新列出「听写学科名称」与「列出无台阶路线」两个重点。旧版可读取并答完已发加练。再次升级后按题号归类，问路课完成 20 项必做。另用 `01006a6` 验证 14 条原始证据和听说课 11 项必做。详见[旧版判定与回退](student-memory.md#旧版判定与回退)。

**结果边界**　另外构造了 100 条问路表达检查能否判对，均符合开发时的预期。这组例句用于调整规则，不能估算课堂误判率。听说课的 17 个细分目标中有 7 个要求原音播放依据。`math` 在现有教材只有一句，复测改变的是任务和对话范围。播放记录来自客户端，不能证明学生实际听到或听懂。后续范围见[仍未解决的问题](../REQUIREMENTS.md#仍未解决的问题)。

**主动提示待确认**　开启停顿提示后，在三组独立浏览器会话内各观察 22.5 秒。正常空闲收到一次邀请，编辑文字时没有邀请。自动收音收到静默结果后音轨已结束，页面等待重说或文字确认，也没有邀请。[计时条件](../frontend/src/modules/classroom/LessonRoom.tsx)检查整个自动收音模式是否开启。等待确认时是否再提供帮助，留待试课决定。

**留待后续**　当前三章 43 项必做题中，42 项在模型模式下最多选择预设引导策略，另 1 项从限定的迎新情境中选择。该统计仅针对必做题，见[生成约束](../backend/app/agent/skills/adaptive/generator.py)。本轮不扩展生成策略，也不开展真机接入。按 [Android 启动配置](../tablet/src/main/python/tablet_agent.py)在本机加载服务，发现[服务入口](../backend/app/main.py)没有注册新书架的 14 个接口。另用本地测试客户端模拟 HTTPS 同源访问，书架返回 200，收音和真机操作均被[来源检查](../backend/app/speaking_api.py)拒绝并返回 403。没有连接物理设备、调用在线识别或变更设备权限。

### 课堂稳定性复查

在本地独立 SQLite、模拟学习账号和本地教材上复查。只核对原有教学规则在故障后是否仍生效，未扩大评分算法或接入设备。

| 现象 | 修复后复查 | 复跑入口 |
|---|---|---|
| 原音首次加载失败或播放中断后，网络恢复仍无法重播 | 点击重试重新加载本题片段。词形题的原音始终未播出时不算受助，中断的听辨片段不算完整播放 | [目录与教材原音](../tests/classroomCatalog.cjs)和[听辨复测](../tests/classroomEvidence.cjs) |
| 服务器已撤销登录，退出回执丢失后页面仍显示课堂 | 只读核对登录状态，确认后退出。请求未到达则提示重试并保留输入。切到原版课堂的窗口也清除书架草稿。另关闭 BroadcastChannel 验证同源存储事件 | [双窗口退出](../tests/classroomRaces.cjs) |
| 加练首次答错后换题，清除整章仍留下该题摘要 | 逐题证据过期后，分别执行仅清除学习记忆和删除整章。两者均无本章残留摘要，写作章和另一技能的同名任务保留 | [清除范围](../backend/tests/test_classroom_memory.py) |
| 正常停服后继续，停服时间也被扣掉 | 用模拟时钟验证剩余 120 秒时正常关闭，110 秒后恢复仍有 120 秒，原题及已完成 1 题不变，另一门已暂停的课保持原状。强制终止时无法精确确定停机时刻 | [时长与恢复](../backend/tests/test_classroom_catalog.py) |

本轮通过 228 项筛选后的后端回归，含 142 项课堂测试及 86 项验收、运行时和个性化相关测试。前端类型检查与构建通过。平板浏览器目录、并发、跨课复练和独立练习四组通过，三章完成 43 项必做及 2 项加练。合并服务 94 条路径的 OpenAPI 文档与当前接口一致。复跑命令见[测试说明](../tests/README.md)，优先复查以下两个后端场景。

```sh
cd backend
.venv/bin/python -m unittest \
  tests.test_classroom_memory.Records.test_clear_removes_rotated_attempts_after_evidence_expires \
  tests.test_classroom_catalog.Classroom.test_shutdown_freezes_running_lesson_time_without_touching_paused_lesson
```

### 词形换题跨越明细保留期

在独立 SQLite 中用模拟账号答错 `prepared`，进入加练后首次答错、换题、暂停。将临时库的旧证据时间调到保留期外，重启服务执行清理，再回到同一句。只保留重算所需的题次和知识点状态，未延长逐题明细保留期。

- 原先换回后能自行修正，但申请排除返回 409。现在[词形回归](../backend/tests/test_classroom_focus.py)核对排除成功，原教材 6 道进度和此前 2 次错误都保留。
- 两句交替答错时，分别测试清理前已改对和清理后才改对。原先在前一种情况下错误地允许撤销另一句的错点。现在证据不足时拒绝重算，仍有 4 次错误，成绩不变。清除本章学习记忆也移除换题时暂存的重试状态。
- 从根目录运行 `(cd backend && .venv/bin/python -m unittest tests.test_classroom_focus tests.test_classroom_memory tests.test_classroom_catalog.Classroom.test_same_event_stale_event_and_rollback)`，27 项通过。覆盖重复事件、过期版本、失败回滚、重启与排除重算。包含这些用例的 140 项非设备课堂回归通过。另复跑平板浏览器目录和并发两组，三章 43 项必做及 2 项加练完成。

### 断网和双窗口恢复复查

使用临时账号、独立数据库和本地教材。运行前端构建后，从根目录执行 `backend/.venv/bin/python tests/run_classroom.py --races`，见[并发回归](../tests/classroomRaces.cjs)。

| 操作 | 复现与验收 |
|---|---|
| 写作暂停并刷新，另一窗口答完本题后再恢复 | 原先直接换题，丢失未提交的输入。现在先展示只读原文供复制，确认同步后新题输入为空，尝试次数为 0 |
| 删除整章后中断逐题记录读取，再中断目录读取 | 原先仍显示已删除的 12 条判定。现在旧记录和旧小结入口失效，恢复连接后只读最新记录。旧窗口收到版本冲突后也要刷新 |
| 服务器已排除判定，但浏览器没收到确认 | 提示核对结果，隐藏旧确认入口。刷新后显示已排除，写请求仅一次 |
| 另一窗口有未提交的写作输入时退出 | 两窗口回到登录页，课堂草稿从当前标签页及收到退出通知的标签页清除 |

本次只修改前端恢复逻辑，未改变题次、原成绩、记忆重算规则或数据库结构。跨窗口检查使用支持 BroadcastChannel 的 Chrome。

### 问路追问与写作修订复查

- [问句检查](../backend/app/agent/skills/adaptive/questions.py)把问路动作和目的地一起核对。买票、报名、拍照或问钟点不能仅凭提到学生中心或楼梯就算答对。保留询问楼梯是否不便、请人指路、询问能否乘电梯等说法。
- [平板目录回归](../tests/classroomCatalog.cjs)在问路第 14 题提交 `I need to avoid stairs. Could you tell me what time it is?`。此前直接通过，现在先澄清，题号不变，再正确追问记独立完成。三章共 43 项必做和 2 项加练完成。
- [写作检查](../backend/app/agent/skills/adaptive/writing.py)提示单词反复堆叠，独立段落中仅改大小写或句末标点的同一句不重复计数。订正和加练后，标注页展示改好的三句。全文修订仍只检查四段和 100–150 词，核对 99、100、150、151 词及漏空行。未做论证质量或语义相似度评分。
- 复跑 `(cd backend && .venv/bin/python -m unittest tests.test_classroom_teaching tests.test_classroom_route_claims tests.test_classroom_directions)`，31 项通过。临时库非设备课堂回归共 137 项通过，前端类型检查和构建通过。本次未重跑设备相关套件。

### 学生端场景走查

使用 Chrome 平板视口、临时账号和独立 SQLite，按浏览书架、进入课堂、答错、加练、暂停、刷新、继续和查看记录的顺序检查。未接入机器人、麦克风或外部服务。本次筛选的 135 项非设备课堂测试、前端类型检查与构建、目录、并发及跨课复练三组浏览器回归通过。上一轮全量结果单独列在后面。

| 学生操作 | 原先现象 | 本次复测 |
|---|---|---|
| 问路时说 `I can't take the stairs. Is there another way?` 或 `How long's the walk?` | 正确表达被要求重说 | 两句均通过。问完成作业要多久会得到纠正，换成问步行用时后记自行修正。未能核实的活动先澄清 |
| 独立写段时使用 `Mr. Lee` 和 `6.30` | 三句话被拆成五项，两句话也能通过三句检查 | [分句与标注](../backend/app/workshop.py)使用相同规则，三句对应三个标签。已发题仍按当时展示的句子核对 |
| 选好第一句的「观点」后刷新 | 标签被清空 | [目录回归](../tests/classroomCatalog.cjs)验证刷新后保持选择，剩余项未选时仍不能提交 |
| 开头两次漏写句号，跳过加练，再修订全文 | 开头消失 | [写作回归](../backend/tests/test_classroom_teaching.py)验证重新登录后可修改最后一次提交，原成绩仍是未达标。平板浏览器另验证三句原文完整保留 |
| 词形题打开输入框 | 输入框提示填写听到的内容，原音却会透露答案 | 输入框改为提示填写正确词形，继续明确说明播放原音会计受助 |

复跑可从仓库根目录执行 `(cd backend && .venv/bin/python -m unittest tests.test_classroom_teaching)`。前端构建后按[浏览器回归说明](../tests/README.md)运行目录、并发和跨课复练三组。分句仅处理常见称谓、缩写和数字中的点。开放问句仍依赖本地规则，未评估真实学生学习效果。

### 本轮离线回归

在本地 `origin/main` 的 `8b4d67a` 复跑旧观察脚本，五组反例均出现。下节保留原始现象供对照。修复后用仓库测试断言预期行为。使用临时 SQLite、模拟账号、静音流、本地录音和模拟设备，不连接外部识别、合成、推理服务或真机。

| 路径 | 复查结果与回归入口 |
|---|---|
| R01、R02、R09、R10 | [目录](../tests/classroomCatalog.cjs)覆盖登录、选书选章、偏好、断线续学和范围清除。三章教材分别保留 11、20、12 项。新增双章节场景发现书架只按目录顺序选择续学入口，已优先显示运行中的章节，暂停课仍可从章节页继续 |
| R03、R04、R08、R11、R12 | [模拟收音](../tests/classroomListening.cjs)检查同题插问、低置信度求助、清空并失焦后的请求数和提交数，主动重说只增加一次收音。高置信度终稿只提交一次。[预备语音](../tests/classroomVoice.cjs)和[并发](../tests/classroomRaces.cjs)检查授权、停用、回执延迟和旧版本 |
| R05、R06 | [问路判断](../backend/tests/test_classroom_route_claims.py)覆盖下节五组问句、两种偏好和矛盾比较。[跨课复测](../backend/tests/test_classroom_oral_focus.py)验证时间题及单报米数不能撤销方向重点，换表独立复测后才解除。合并旧记录按题号拆分，排除误判后保留必做进度 |
| R04、R06、R07 | [词形](../backend/tests/test_classroom_focus.py)覆盖换回原句、服务重启、自行修正、受助和排除。平板[播放回归](../tests/classroomEvidence.cjs)使用教材原音并刷新，核对提交标记和终局成绩。先前的无关插问与听辨完整播放对照保留 |
| 课程扩展与恢复 | [扩展课](../backend/tests/test_classroom_extensions.py)中 `opposite`、`access`、`destination`、`comparison` 四组相同成绩均达到掌握，待做加练为 0。另核对重启后排除独立成绩会恢复重点 |

本地结果为后端 470 项通过，前端类型检查和生产构建通过。7 组浏览器回归覆盖目录、扩展课、并发、语音准备、自动收音、跨课复练和日常练习。另通过个性化设计 4 项、两组写作前端检查，核对 43 项必做与 94 条 OpenAPI 路径。

本轮未改 SQLite 表结构。升级重算只使用留存的有效事实，旧成绩不改判。缺少新判分依据的旧正确记录不授予新掌握。回退前保留升级前的库副本，旧版不能解释新细分状态。模拟结果不能估算真实课堂误判率或真机延迟。复跑命令见[复现本次检查](#复现本次检查)。

### 待修复问题的复现与验收

在 `018b037` 上，459 个后端测试和 7 组浏览器回归通过。下列实测现象为修复前的历史记录。当前要求见[补充验收场景](../REQUIREMENTS.md#补充验收场景)。

每组从临时账号和独立 SQLite 开始，跨课使用同一账号，其余题按教材示例作答。浏览器使用平板视口、静音流、模拟识别和本地教材录音。未使用真实学生数据、在线服务或实体设备。下列反例用于回归检查，不能据此估算课堂误判率。

**已写入记忆的误判**　按[记忆管理说明](student-memory.md#怎样核对和纠正记录)核实具体题次后可排除判定，操作不可撤回。临时账号排除误判后，「追问时间和距离」的掌握标记撤销，已完成的教材题保留。另一组排除词形判定后，下一课恢复了 1 项对应加练。

#### 等待确认时重新收音

在「校园问路与指引」开启本课自动收音，答完第 1 题。第 2 题模拟未听到语音，确认音轨已停止，页面出现「再说一次」和「确认提交」。分别检查以下操作。

| 操作 | 实测结果 |
|---|---|
| 在等待页静置 2 秒 | 累计收音请求保持 2 次，只有第 1 题提交过 |
| 只点「给我提示」，或插问「seconds 是什么意思？」后收起面板 | 同一题发出第 3 次收音请求。提示场景下，随后送入置信度 0.97 的新片段，系统自动提交、记为受助并追加 1 题。原静默片段未评分 |
| 另用置信度 0.49 的转写进入确认页，点提示后清空文字并移开焦点 | 点提示后转写还在，确认和重说按钮消失。清空文字并移开焦点后重新收音 |
| 先点「关闭自动收音」，再点提示并打字提交 | 收音请求数保持不变，只记录 1 次手动提交，可在修复前临时使用 |

**修复验收（R12）**　[收音状态](../frontend/src/modules/classroom/useLessonListening.ts)应在同一题的求助和编辑期间保留确认入口。收音请求数和答案数均不得增加。点「再说一次」只开启一次新收音，确认文字只提交一次。另测正常高置信度回答仍可免点击提交。

#### 问路课误判意图和推荐路线

连续完成 A、B 两个情境。下列五句在两课均被判为独立正确。第 2、3 题另用置信度 0.98 的模拟语音提交，转写与输入一致，误判相同。第二课「向导问路」和「追问时间和距离」显示已掌握。

| 题次与目标 | 被误判为正确的回答 | 应继续接受的对照回答 |
|---|---|---|
| 2　询问能否走台阶 | Can you take a photo of the stairs? | Can you use the stairs with that suitcase? |
| 3　询问路线偏好 | Which train is faster, the short one or the long one? | Would you prefer to arrive sooner or walk less? |
| 13　问怎么去学生中心 | How do I get from the Student Center to the Main Gate? | How do I get from the Main Gate to the Student Center? |
| 14　说明要避开台阶并问路 | I can't use the step-free route. Which path can I take? | I need a step-free route. Which path can I take? |
| 15　追问步行用时 | How long is the English class? | How long does it take to walk to the Student Center? |

第 11 题另测两次「比较正确、推荐错误」的回答。A 要求少走路，回答 `Although Market Ramp is shorter than Glass Hall, I recommend Glass Hall.`。B 要求更快，回答 `Although Glass Hall is faster than Market Ramp, I recommend Market Ramp.`。两次都获得独立正确，第二课「比较路线」显示已掌握。

第 9 题回答 `Glass Hall is ten seconds faster than Market Ramp. Actually, Market Ramp is faster.` 时，第二句推翻了第一句，系统仍反馈「路线、比较方向和差值都正确」。

**修复验收（R05、R06、A03）**　[问句评分](../backend/app/agent/skills/adaptive/questions.py)要核对动作、对象、起终点和否定范围。[路线评分](../backend/app/agent/skills/adaptive/route_claims.py)要分别核对比较事实和最终推荐。明确错误应指出原因，含义不明时先澄清且不记错。以上反例均不得计为独立正确或用于跨课掌握，右列对照仍应通过。

#### 时间题提前解除距离复练

1. 完成问路课 A。进入 B 后，第 10 题连续两次回答 `Glass Hall is forty meters shorter than Market Ramp.`。实际是远 40 米，系统已记录 `campus_distance` 的两次方向错误。跳过只要求数字和单位的加练。
2. 独立答对 B 第 18 题「改道多花 10 秒」，完成本课。再次进入 A，第 9 题前仍有 1 项待做的距离加练。
3. 第 9 题独立答对「Glass Hall 快 10 秒」。此时还没复测哪条路更远，`units` 的错误计数已归零，待做加练变为 0。第 10 题原题仍出现，页面提示「这个知识点已掌握」。

**修复验收（R06、R10、A05）**　检查[课表归组](../backend/app/agent/skills/adaptive/syllabus.py)、[距离加练](../backend/app/agent/skills/adaptive/route_practice.py)和[掌握判定](../backend/app/agent/skills/adaptive/planner.py)。答对时间差或只说对米数时，距离方向仍是重点。换一组路线数据，独立说对哪条更远并达到同一错点的跨课复测条件后，才撤下未展示的对应加练。每课保留 20 项教材必做。

#### 词形练习漏记答案线索

在「校园晨间与阅读社团」第 6 题 `voc-q2` 连续两次错填 `prepare`，确认「prepare 的过去式」成为重点。用不同测试账号分别复现以下路径。

| 路径 | 实测结果 |
|---|---|
| 第一课在加练独立答对。下一课先完整播放含 `Our teacher prepared a fun story about space travel.` 的原音，再填 `prepared` | 客户端播放 3.84 秒，提交未带播放标记。系统记为独立完成，解除重点并撤下加练 |
| 第一课在加练连点三次提示，看到 `prepared` 后连续换题四次回到原句，再答对 | 受助标记已重置，系统记为独立完成。下一课答对原题后解除重点。先答错一次再换回同一句也会漏算先前尝试 |

**修复验收（R06、R07、A04、A05）**　核对[教材播放](../frontend/src/modules/classroom/LessonMaterial.tsx)与[换题和评分](../backend/app/agent/skills/adaptive/skill.py)。原音直接给出词形时，保留当题成绩，不能据此确认独立掌握。听辨题必需的原音仍可作为听辨依据。换回同一句时，已看答案后答对计受助，先答错再自行改对计自行修正。无提示的新句子仍可用于独立复测。

#### 扩展课复用目标标识时判定不一致

使用[方向反义词示例](../backend/tests/test_classroom_extensions.py)，只替换课程目标表、课表、原题和加练使用的目标标识。保留同一评分函数，每组用新库。第一课对 `south` 依次错答 `west`、`east`，加练对 `east` 独立答对 `west`。第二课对 `south` 独立答对 `north`。

| 目标标识 | 相同四条证据产生的结果 | 待做加练 |
|---|---|---|
| `opposite`、`comparison` | 方向反义词已掌握 | 0 |
| `access` | 新记录显示「旧记录待复核」 | 1 |
| `destination` | 方向反义词仍为重点 | 1 |

**修复验收（模块职责清楚）**　[目标映射](../backend/app/agent/skills/adaptive/focus.py)和[掌握证据](../backend/app/agent/skills/adaptive/evidence.py)应遵循所属课程的定义。四组词汇课均应显示已掌握、待做加练为 0。内置问路课仍按原有无障碍和目的地规则验收。

### 逐项验收与复查

下表保留按[已确认需求](../REQUIREMENTS.md)检查现有三章时的用例结果。整书电子化暂缓。检查使用模拟学生数据。有关组合操作和跨课表现的例外，见[补充复查](#待修复问题的复现与验收)。

| 范围 | 本地观察 | 可复查的测试 |
|---|---|---|
| R01、R09 登录选课 | 选书、选章、断网重试、退出后旧凭证失效，同账号重新登录后可续课。其他账号看不到本人的记录 | [浏览器](../tests/classroomCatalog.cjs)、[账号与课程](../backend/tests/test_classroom_catalog.py) |
| R02、R10 动态备课与必做题 | 听说 11、口语 20、写作 12 项全部保留。先修关系、时长、错因和偏好影响加练或提示，教材顺序不变。模型不能用生成文本暗示错误选项，预算不足时回到本地材料 | [生成](../backend/tests/test_classroom_generation.py)、[教学](../backend/tests/test_classroom_teaching.py) |
| R03、R04、R05 课堂调整 | 问路接受多种有效问法。原用例中询问自己、无关问句与无法判定的表达均未计为正确。插问词义不推进主课。单次收音的低置信度转写可核对，未确认不提交 | [口语、插问和收音](../tests/classroomExtension.cjs)、[收音授权](../backend/tests/test_classroom_voice.py) |
| R06、R07 跨课记忆 | 同类错误聚合，受助不直接掌握。跨课换题独立通过后撤掉未展示的常规加练。误判可排除并重算，旧记录不足时拒绝猜测。刷新可恢复作文，未达标修订仍能回看 | [重算与清理](../backend/tests/test_classroom_memory.py)、[书架](../tests/classroomCatalog.cjs) |
| R08 悟空互动 | 模拟单次收音、失焦和断流，未重新同意不再收音。过期回执、缺失通道、设备状态不明和重试均受保护，学生仍可用平板继续 | [设备](../backend/tests/test_classroom_devices.py)、[语音](../backend/tests/test_classroom_voice.py) |
| R11 选课后准备语音 | 未开课和未授权时无语音请求。开课后只提前准备所选路线的 4 句必做台词。前进一项只新增一句，缓存命中时播放不再次合成 | [预合成与播放](../backend/tests/test_classroom_narration.py)、[浏览器](../tests/classroomVoice.cjs) |
| R12 口语课自动收音 | 同意一次后按话轮接听。模拟识别的各段终稿最低置信度达到 0.90 才自动提交一次，缺失或不足时先确认。换路线、切窗、安静、暂停和刷新后旧结果不计分。通用接口也不能把缺失置信度当满分 | [自动收音](../backend/tests/test_classroom_auto_voice.py)、[通用入口](../backend/tests/test_classroom_entrypoints.py)、[平板回归](../tests/classroomListening.cjs) |
| 模块化 | 临时注册第四种课型后可完整授课并记录掌握。单章异常不影响其他课。缺少书目时仍能使用其他技能。替换 SQLite 连接后登录、课堂和记忆只写入指定库 | [课型注册](../backend/tests/test_classroom_extensions.py)、[存储](../backend/tests/test_classroom_store.py)、[通用契约](../backend/tests/test_agent_contract.py) |

第一轮本地审查的九个复现场景均已通过。覆盖问路同义表达、说话人和意图、误导性选项、调用预算、词义插问、掌握后的冗余加练、未达标修订回看、设备调用异常和缺失书目。另核对旧模拟器缺少 `connected` 字段时会返回 503，提供布尔值后正常工作。

### 第二轮审查与回归

在 `34e47ed` 上，前四项问题对应的九个初始用例有七个失败，两个对照通过。扩充后的[专项测试](../backend/tests/test_pr20_acceptance.py)已纳入常规检查。下表保留第二轮审查编号，方便逐项复核。

| 编号 | 本轮验证结果 | 持续回归入口 |
|---|---|---|
| 01、04 | 两个页面各自确认过版本 24。第一次删除成功，重新完成 12 项后，旧确认返回 409，新作文仍可读。排除误判与暂停、继续、结束竞争时，旧写入不能恢复错误重点 | [并发提交](../backend/tests/test_pr20_acceptance.py)、[双标签](../tests/classroomRaces.cjs) |
| 02、03、06 | 八种等价时间差表达通过，反向比较、错量、错误否定不算独立正确。不明确时先澄清。模型不能把询问地点引向时间，提前暴露答案线索按受助处理 | [路线核验](../backend/tests/test_classroom_route_claims.py)、[受助与复测](../backend/tests/test_pr20_acceptance.py)、[生成](../backend/tests/test_classroom_generation.py) |
| 05、07 | 三行独立段落在修订、提交和导出中完整保留。邀请请求在途时首次提交依次收到 invite、answer，只有一次有效作答。冲突时保留输入供核对 | [作文与导出](../tests/classroomCatalog.cjs)、[延迟邀请](../tests/classroomRaces.cjs) |
| 08、09 | 答错后中止的题次可核对和排除，终局题数仍为零。模拟暂停 91 天后重试，排除整题能清掉首次错因。旧依据不足时拒绝部分重算 | [学习记录](../backend/tests/test_classroom_memory.py) |
| 10、11 | 书架和 v1 共用同章启动约束，缺版本、过期作答均不计分。重复开课能定位原会话，旧库多个暂停断点仍可选 | [入口与版本](../backend/tests/test_classroom_entrypoints.py) |
| 12、13 | 词汇扩展加练异常时仍能完成下一项必做，主课异常时保留断点。整章清除后迟到的回执不能重新写入轨迹 | [扩展](../backend/tests/test_classroom_extensions.py)、[回执](../backend/tests/test_classroom_devices.py) |

原复现程序另核对了 30 项后端观察和 6 项浏览器观察。加练样例覆盖 888 组配置，其中口语 276、听说 204、写作 408。这些是不同条件下的示例校验次数，不代表独立题目数量。

用 `34e47ed` 建立带有旧模型提示和多行作文的两节暂停课，再用新版本启动两次并切回旧版。首次恢复校正了屏幕与模拟悟空提示，补全未编辑的修订预览。再次启动版本不变，原有 11 条写作结果与学生分段保持一致，回退后可继续完成第 12 项。[升级测试](../backend/tests/test_classroom_upgrade.py)另验证学生已编辑的修订稿保持原文。历史终局成绩不会被批量改写，疑似误判按[记忆核对流程](student-memory.md#怎样核对和纠正记录)处理。

自动回归使用本机生成的静音 WAV 夹具。浏览器挂起第一句合成期间，学生仍能提交第一题并独立得分。中途停止后，已经发出的一句可完成，后续三句不再发送。断网可重试，退出、暂停及安静模式均会阻止后续合成。另在 macOS 上用教材原有的 24 kHz MP3 代替在线响应，验证无 `ffmpeg` 时的实际转码、WAV 校验和再次播放时的缓存读取。

口语规则仅覆盖已验证的情境和表达。提示时机、两次错误进入重点、复测间隔和 90 天明细保留期是试行参数。真实课堂须分别验证不同表达的误判率、提示打扰率、复习后的独立表现，以及真机和在线服务的授权、故障与时延。

### 具体错因、换题复测与平板操作

| 场景 | 实测结果 | 复现入口 |
|---|---|---|
| 同组单词相互干扰 | 旧版在 `prepared` 连错后，答对 `gather` 和下一课的故事主题会让整组提前掌握。新版本保留原错点，换句子复测目标词。受助、重复同题或换兴趣名称不会解除该重点 | [目标与排除](../backend/tests/test_classroom_focus.py) |
| 词形解释和主动邀请 | 能区分词形、时态与常见拼写错误。学生可询问过去式原因，也可以拒绝帮助后继续独立作答。答题标题不提前泄露目标词形 | [解释与授权](../backend/tests/test_classroom_explanation.py) |
| 跨课和转屏 | 第一节 11 项必做加 1 项变式。下一节保留重点，换题独立达标后只完成 11 项必做。通过触控模拟、浏览器转屏及 `/tablet.html` 续课检查。地图选点、答案与进度保持，路线选择按钮至少 44 像素高 | [跨课浏览器回归](../tests/classroomTransfer.cjs)、[平板书架](../tests/classroomCatalog.cjs) |
| 口语轮流作答 | 临时服务发送静音 PCM，浏览器以模拟识别完成 9 项教材任务。地图题等选点再接听。听清但意思不明确时先请学生澄清，原题自动接听下一次回答，不记错。另测中间转写、静默、重说、修改确认、首次答错后修正、主动求助、文字切换与断网草稿。全程不调用平板麦克风、真实识别、合成或设备 | [平板口语](../tests/classroomListening.cjs)、[收音与确认规则](agent-runtime.md#口语课自动收音) |
| 问路加练 | 依据新表独立计算差值，刷新后数据相同。答对后回到第 10 项，原地图数据不变。含有问号的差值先确认，不计错。覆盖不同兴趣、难度、单位与比较方向 | [变式与评分](../backend/tests/test_classroom_transfer.py) |
| 兼容与保留期 | `01006a6` 生成旧库，两个新版进程依次读取，再回退一次并升回新版。14 条原始证据在首次迁移前后逐条一致，第二次启动未重复升级，任务可续至 11/11。跨保留期的两次明确错答计一次成绩。明细不足时保留待复核信息，拒绝部分重算 | [升级与恢复](../backend/tests/test_classroom_focus_upgrade.py) |
| 模型和悟空接口 | 在内存中拦截实际客户端的请求，检查发送字段、错误策略回退、禁止改写路线与动作、语音权限及重复认领。请求没有离开本机 | [传输与设备契约](../backend/tests/test_classroom_transfer_contract.py) |

### 单次在线语音抽测

仅测试已选问路课路线 A 的前 4 句公开教材对白，语速 0.85 倍。空缓存首次准备共 19.59 秒，第二次全部命中缓存，共 3.5 毫秒。得到 4 段不同的非静音 16 kHz 单声道 PCM16 WAV，时长分别为 4.20、5.26、5.76 和 6.19 秒。无学生资料、无播放、无真机指令，课堂状态不变。这是一次网络环境下的观测值，未评估发音质量与设备端播放。下方复现命令均使用本地夹具，在线测试需另行授权。

### 复现本次检查

从仓库根目录执行。单元测试使用临时数据库，浏览器回归另按[场景清单](../tests/README.md)运行。Node 22.16 直接导入 TypeScript 时使用类型擦除开关。

```sh
backend/.venv/bin/python check.py
backend/.venv/bin/python backend/check_textbooks.py --json
backend/.venv/bin/python tests/run_classroom.py
backend/.venv/bin/python tests/run_classroom.py --extension
backend/.venv/bin/python tests/run_classroom.py --races
backend/.venv/bin/python tests/run_classroom.py --voice
backend/.venv/bin/python tests/run_classroom.py --listen
backend/.venv/bin/python tests/run_classroom.py --transfer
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
