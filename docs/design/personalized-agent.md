# 悟空专属学习伙伴｜主动教学与长期记忆实现方案

设计稿 · 基于 `feat/agent-runtime@3a043ed`（[PR #4](https://github.com/Resktor/Project_1130/pull/4)）· 目标环境为单学生专属终端、单进程 Python/FastAPI、SQLite 和 React。已实现部分见下方交付范围，其余章节描述后续设计。下文所有时间、权重及上线阈值均为首轮实验参数，可通过版本化配置调整。

## 当前交付范围

学生书架已在本地开发分支接入三种课型。[教材清单](../textbook-inventory.md)记录已收录内容和缺口。[教材课堂](../../backend/app/agent/skills/adaptive/skill.py)固定全部必做顺序，在[规划器](../../backend/app/agent/skills/adaptive/planner.py)中按近期错因与历史重点安排加练。每章数据按学习账号、学生和单元分开。教材课堂、原版口语课堂与 v1 模拟试验使用各自的记录和判定规则，不能将不同来源的成绩合并为掌握证据。

书架试行同章、同一具体学习目标复测。听说课按教材题目标识区分同组的单词、词形和听辨目标。问路课可根据原错因更换练习数据。到期时间、独立完成、受助与已掌握状态会影响加练计划。每次判定有对应的历史状态，排除误判后重算。详见[学生记忆说明](../student-memory.md)和[本地验收结果](../agent-validation.md)。

下文保留 Unit 2 原版课堂的复练机制与设计计划。学生书架采用的策略及未验收范围见[当前运行手册](../agent-runtime.md)和[已确认需求](../../REQUIREMENTS.md)。

### 原版 Unit 2 与 v1 口语

在 Unit 2 完整口语课中，课堂上下文和长期重点共用[重点复练模块](../../backend/app/speaking_focus.py)。复练不需要单独的模型调用。进入下一节课时保留未掌握的重点，已掌握项退出练习队列。以下行为优先于后续章节的初始设计。

| 状态 | 转入条件 | 下一步 |
|---|---|---|
| watch 观察 | 本地规则识别出第一次明确错误且课堂要求修正 | 记住概念、信号和任务键，暂不打扰 |
| priority 重点 | 同一概念第二次出错，也可以来自不同题目、不同课次 | 屏幕提供可跳过的二选一变式题 |
| verify 待验证 | 连续两道不同练习题正确 | 等待学生在正常课堂独立运用 |
| mastered 已掌握 | 复练达标后独立运用一次，或不做复练而在两个不同课次独立运用。均须本地规则验证，未受助、未修正 | 保留记录，停止推题，再次出现明确同类错误时重新激活 |

当前词表含 where/when、faster/farther、时间与距离单位、地图方向、路线差值五组，每组四道变式。比如时间题错用 meters、距离题错用 seconds 共同触发单位练习。跳过和达到上限只在本节课生效。每课同一重点最多四次，总共六次。静默、学生发言、当前有帮助邀请或加练任务时不显示练习。复练不改变主课题号、不操作设备，不把选择题通过计入独立掌握分。

SQLite 的 speaking_focus_memory 按 owner、student、source 保存必要统计、用于独立运用去重的课次 ID 和掌握状态，无 90 天自动过期，保留到显式清除。区分课堂内临时的练习次数、跳过标记与长期的错误计数、题卡游标和连续正确数。课堂状态和重点同事务提交，使用 revision 防止旧窗口覆盖新结果。脚本演示与预览不读写长期重点，快速课不含练习卡。旧课堂使用保留的空 owner，沿用浏览器 pad_ 学生 ID。清空浏览器存储会失去原 ID。v1 按认证 owner 隔离，两个入口不自动合并，模拟与正式数据也不混用。

v1 的四张分析表在 Runtime 初始化时由 [SpeakingMemory.initialize](../../backend/app/agent/skills/speaking/memory.py) 应用 [001_learning.sql](../../backend/app/agent/personalization/001_learning.sql) 创建，agent_schema_migrations 校验版本与摘要。分析证据开关 PERSONALIZATION_MODE 默认 off，shadow 只采集模拟完整课，active 仅接受 real。当前 v1 全部为模拟课堂。该开关不影响上述课堂重点。独立分只采纳本地规则能验证的已通过答案，暂不对失败作终局判分。受助或修正后预置 24 小时后的复习记录，完整间隔调度、策略效果学习、习惯模型和教师管理面板仍待后续实现。

**现有 API** 以 /api/v1/students/{student} 为前缀。GET /concepts 返回学情和重点，GET /evidence 按 before、limit 翻页，教师 POST /evidence/{seq}/invalidate 撤销分析证据并重算，GET 与 PUT /preferences 读写偏好，更新时提交 expected_revision。以上默认 source=real，试课使用 ?source=simulated。偏好当前仅存储。教师 DELETE /memory 清除本账号该学生两种来源的重点、偏好、分析数据和 KV，要求先暂停。它不删除独立的旧课堂记录、原始对话及执行历史。撤销单条分析证据不修改独立的错题统计。完整清除接口仍属设计。

复练在旧课堂使用 input 请求，v1 使用 sessions/{sid}/events。提交 type=focus_answer、text=选项原文或 skip、version=当前版本，旧课堂还需 studentId。v1 从 snapshot.lesson.workshop.focus 读取卡片。离线测试在 backend 运行 `python -m unittest tests.test_personalization tests.test_agent_runtime tests.test_agent_modularity`，浏览器在本地模拟服务运行时执行 TEST_FOCUS=1 node tests/speakingWorkshop.cjs。

## 1. 先交付一条可观察的教学闭环

第一版只做 Unit 2 迎新服务台的「说清路线」。学生第一次停顿时，悟空等待。学生两次尝试仍漏掉途经点，且已经让出话轮，屏幕出现“要一个开头吗？”学生点开后看到 “Go via …”。本次答对记录为受助完成。第二天打开课堂，学生可以选择用另一张路线图独立完成同一能力的练习。连续独立完成后，悟空逐步减少提示，拉长复习间隔。学生选择“这节课让我自己试”，所有自动提示立即停止，手动求助仍可用。

**成功标准**是下次换情境能独立完成。提示点击率仅用于检查交互。第一版不开机主动说话、不做课外推送、不做情绪或性格推断、不新增真机动作。没有第二张合适的题卡时跳过复习并记录内容缺口，不能把原题改个编号当迁移。

| 当前入口 | 已有行为 | 增量改造 |
|---|---|---|
| [store.py](../../backend/app/agent/store.py) | 按 owner、student、key 存 JSON，默认 90 天 | 保留旧读写，增加可撤销证据和按知识点聚合的状态 |
| [memory.py](../../backend/app/agent/memory.py) | 统一暂存进度、最多 30 条经历及结课总结。模型按当前技能取用 | 通过技能返回明确评分事实，任务切换本身不计成功 |
| [runtime.py](../../backend/app/agent/runtime.py) | 每次提交后重排课时与静默定时器，按 sid、event 去重 | 分离等待时间、打扰冷却与课时截止，提交时校验会话版本 |
| [口语技能](../../backend/app/agent/skills/speaking/skill.py) | 口语使用共用 reducer，模拟 directive 回执 | 展示以 UI 回执为准 |
| [observation.ts](../../frontend/src/modules/speaking/observation.ts) | 旧课堂在浏览器筛选举手、停顿、重试等 | 旧路径维持原行为，新路径只传活动信号，由服务端裁决 |
| [api.py](../../backend/app/agent/api.py) | 角色与学生授权，教师可改 profile、删除 KV | 增设偏好、证据纠错、复习与完整清除协议 |

## 2. 口语课堂的运行边界

沿用一人一台的前提和现有 Account、Access 授权。owner 来自认证上下文，student 经 Access.student 校验后从会话读取。按 (owner, student) 隔离数据。本期只在 Unit 2 口语课堂内跨次练习和复习。SQLite 数据保存在运行服务的机器上。

## 3. 七类记忆及边界

| 类别 | 例子 | 写入与有效期 | 读取用途 |
|---|---|---|---|
| 工作记忆 | 当前题、话轮、最近输入时间、安静模式 | 会话 snapshot，结束即退出检索 | 防抢话、断点恢复 |
| 显式档案 | 教师指定难度、学生偏好文字 | 复用 profile，新增受限偏好，默认 90 天可续 | 限定可用策略 |
| 情景记忆 | 题卡 B 受助完成 | 已提交的结构化事实，90 天 | 回顾与纠错 |
| 知识与能力 | route.via 独立表现分及样本量 | 从未过期证据重算，最长 90 天无证据即未知 | 难度、复习 |
| 交互习惯 | 正常响应时长分布 | 最近 20 个有效样本，30 天 | 决定等多久 |
| 策略效果 | 句首支架后能否在下一题独立完成 | 同技能同概念分策略统计，90 天 | 选择帮助方式 |
| 前瞻记忆 | 明天用不同路线复练 | 一条可更新的计划，失去来源即撤销 | 下次开课提供选择 |

统一使用 (owner, student) 隔离新表数据。技能固定为 speaking，概念使用受版本控制的词表，如 route.via。题卡映射由教研确认，未知 task key 只记进度。语音识别失败不计为发音错误。

### 3.1 数据契约与存储

[001_learning.sql](../../backend/app/agent/personalization/001_learning.sql) 给出四张分析表与唯一索引。迁移使用独立 agent_schema_migrations 表，记录版本及校验和，逐版本执行一次。SQLite 每条连接启用 foreign_keys；新增非空字段采用建新表、校验、切换步骤。

- 学生偏好存入 learner_state 的 preference 分区，skill=speaking，concept 使用保留键 _settings。允许 proactive、preferred_format、review_enabled、timezone，教师关闭的能力学生不能开启。
- learning_evidence 只追加事实，invalidated 标记撤销。每一题生成稳定 task_instance，跨重试不变。一次提交用 event_id 去重；同一 task_instance 的多次作答只取一个最终成绩，避免重试增加样本数。练习中间错误不计为终局失败，已验证的重复错误由重点复练模块单独处理。
- learner_state.facet 取 mastery、latency、strategy、preference。前三种为派生缓存，存 evidence_count、source_max_seq、algorithm_version 和计算结果；过期时间取下一条来源到期或重算时刻的较早值。显式偏好独立版本，不由推断覆盖。
- review_plan 每概念最多一个任务。coach_offer 记录实际策略、展示时间、是否接受与后续结果。UTC 秒用于持久化，客户端和进程内时长用单调时钟。超时、时钟回拨或异常跨度不进入习惯统计。

示例为内存中的证据对象，入库时标识与时间拆入列，其余经严格 Pydantic 模型验证后写入 data_json。只允许枚举、小整数和题卡 ID，无任意模型文本。

```json
{
  "sid": "demo_s1", "event_id": "evt_17", "task_instance": "t_4",
  "skill": "speaking", "concept": "route.via", "kind": "assessment",
  "data": {"item_id": "route_A_04", "result": "assisted_correct",
           "attempts": 2, "strategy": "sentence_start", "rubric_version": 1}
}
```

### 3.2 从一轮事件到持久化

建议在 `backend/app/agent/personalization/` 新建 contracts、repository、extractors、mastery、policy、reviews、retrieval 七个模块。计算函数接受显式 now 和配置，无网络和设备依赖。Context 增加只读 LearnerView；run_turn 从二元组迁移到 TurnResult(result, legacy_updates, facts, offer_intent)，所有提前返回走统一工厂。

1. API 先鉴权并核对会话归属，再用现有 sid + event_id 去重入队。单会话仍串行；同一学生最多一节主动课堂，第二个窗口只读或返回 409。
2. 读取当前题及相关概念，构造有上限的 LearnerView。技能执行前保存必要字段的不可变副本。口语从 reducer 新增的 answers、assisted、revised 及经题卡规则验证的结果提取事实。缺明确评分或仅模型猜测时标为 unknown。模拟、demo、取消、过期版本及设备失败不进入正式档案，测试使用独立沙盒库。
3. 在 AgentRuntime.consume 原成功事务内，先验证会话 version、偏好 revision、删除作业状态 和作业 running。保留现有 snapshot、job、KV 写入。新增证据用 ON CONFLICT DO NOTHING RETURNING seq，仅对真正新增的事实重算对应概念，更新复习任务和待展示提示，最后写脱敏 trace。一处失败整体回滚。模型调用及设备 I/O 均在事务外。
4. 提交成功后才向 UI 发布 offer。当前技能可能在提交前 render，因此新主动分支必须绕开该路径；学生接受后再走原有技能和工具权限。UI 以 offer_id 去重，按 sid、task_instance、version 和有效期校验，重连只读当前有效项。模型超时用本地模板，模板缺失就等待。
5. 显式反馈和教师纠错另起事务，版本冲突返回 409。撤销一条证据后按 occurred、seq 回放该概念，连带重算策略、复习、成长报告。每日和启动时清理过期项，读取时同步过滤；删除或过期不允许从旧 KV 自动回填。

## 4. 学生模型与检索

### 4.1 分开衡量独立表现与支架需求

每个技能、知识点取最近 90 天至多 50 个不同题次。只接受教师确认或可复现评分规则生成的终局结果。首版采用带平滑和时间衰减的**独立表现分**，不将其解释为经过校准的真实掌握概率。

```text
w = 2 ** (-max(0, age_days) / 30)
S = sum(w for independent_correct)
F = sum(w for independent_incorrect)
score = (1 + S) / (2 + S + F)
support_rate = assisted_finished / all_scored_finished
```

独立正确必须在没有内容提示时完成；独立错误只计明确提交且最终未解决。受助正确、受助错误单列；跳过、断线、识别失败、未展示建议全部排除。分母为 0 时 support_rate 返回 null。学生自行修正后通过可计独立正确，同时记 revised 供复习使用。课堂中收到帮助邀请但没点开不算受助。

- S+F < 3 为证据不足，采用教师设定的默认难度。例如一次受助正确后分数仍为 0.5，独立样本量 0；近期三次独立正确且一次独立错误约为 0.67。
- S+F ≥ 3 且 score < 0.45 时，下一题降低一个支架难度等级，例如先给选项。score ≥ 0.8 且最近两次在不同课次使用不同题卡独立成功才减少一级支架。其余保持，每课每概念最多调整一次，教师锁定优先。证据过期回到未知。
- 教师手动标注与行为分开显示。冲突时按教师设置教学，同时显示“近两次练习仍使用提示”供核对。学生可随时改文字/语音偏好。没有来源的“你总是……”类说法禁止生成。

### 4.2 记忆读取与模型边界

先按身份、授权、有效期、课程白名单硬过滤。读取本题概念、最多一个同单元相邻概念、一个到期任务和最近三条对应事实。情景排序用 `0.5 * relevance + 0.3 * 2^(-age_days/14) + 0.2 * importance`，本题相关度 1，相邻 0.5；独立突破或重复受助重要度 1，普通任务 0.3，同分按 seq 倒序。禁止全库向量搜索作为首版依赖。

默认本地生成结构化建议。允许远程模型时，仅向 Planner 传枚举化的概念、分段表现与候选策略，新增记忆上下文限制 1 KB UTF-8，超限逐条丢弃低排名情景。排除姓名、设备 ID、完整对话、原始音视频、自由文本偏好。检查现有 Planner 拼接 episodes 和 legacy_profile 的路径，避免双重注入。此预算只覆盖新增记忆，现有课堂正文外发需单独授权。模型只能润色既定提示，不能更改成绩、开关、工具权限和调度。

## 5. 主动决策与防打扰

### 5.1 事件与优先级

服务端维护单一决策入口 `decide(context, observation, now) -> Decision`，输出 wait、offer_hint、offer_review、answer_help 或 stop，以及 reason_code、next_check_at、strategy。Decision 是内部类型，与现有 AgentDecision 分开。每次只允许一个动作，按下表首次匹配执行。

| 顺序 | 条件 | 结果 |
|---|---|---|
| 1 | 权限失效、暂停、课时到、停止、失效版本 | stop，撤销待展示项，保留原课时逻辑 |
| 2 | 学生正在说、编辑、播放中、页面隐藏、教师接管或未让轮 | wait，直到明确结束；求助可排队到安全话轮 |
| 3 | 学生主动 Help | answer_help，不受自动提示冷却限制 |
| 4 | 安静模式、未授权、预算耗尽、已有提示、同题已展示 | wait，不调用模型 |
| 5 | 开课选择页有到期复习且没有指定续课 | offer_review，可跳过，不插入进行中的题 |
| 6 | 连续两次识别失败 | 提供切换文字输入，禁止学业扣分 |
| 7 | 获授权的明确举手，或两次有效错误后已静默至少 3 秒 | offer_hint，只显示轻提示 |
| 8 | 仅静默达到个性化等待时间 | 首次仅显示可忽略的求助入口，无语音、无动作 |
| 9 | 其他 | wait，按最早有效时间重排 |

首版只开放屏幕建议。举手需要 visual_consent 和有效分类；多人、无信号、低可信均忽略。外部 silence 只作观察，计算以服务端最后活动时间为准。新输入到达先取消正在进行的静默计算和未展示建议，旧回执不得改变新题。

### 5.2 等待、冷却与学习策略

- 有效响应时长从题目播放完成到首次输入或开始讲话，剔除挂起、离开页面、求助和设备错误。按技能取最近 20 条，至少 5 条才使用最近秩 P75。等待秒数为 clamp(1.3 × P75, 12, 45)，向上取整；样本不足取 20 秒。P75 为 18 秒时等 24 秒。
- 服务端保存 last_activity_at、last_shown_at、quiet_until、pending_offer_id，禁止因后台心跳重置学生等待。runtime.schedule 保留 deadline 定时器，另设一次性唤醒，时间取候选触发与冷却结束的较晚者。无候选或条件持续禁止时不循环唤醒。恢复应用先重查当前状态，不补发历史提示。
- 自动建议间隔至少 max(60, Settings.cooldown) 秒，每课最多 3 次，每题最多展示一次，含复习邀请。pending 预留名额，15 秒无展示回执即过期，同题等待下一次真实活动再评估。拒绝后静默 5 分钟，连续两次拒绝则本课不再自动介入。客户端关闭提示立即生效，离线时本地也能拦截。
- 候选策略由教研按概念登记，例如关键词、句首、二选一。显式偏好优先，之后看相同概念、难度及策略的后续独立表现。仅把接受后 7 天内首个不同题卡的独立结果归因给最近一次有效帮助，一题只归因一次。未知不计。每种至少 5 条才比较 (成功数+1)/(有效数+2)，差值低于 0.1 保持原顺序。样本不足使用教研默认。此统计受选题影响，只用于排序，不能证明因果。

### 5.3 复习调度

受助、明显修正或独立失败在课末按概念合并，创建 stage=0 的次日复习。复习间隔按 [1,3,7,14] 个本地自然日计算，取目标日当地 08:00 转 UTC；未配置时以设备时区为准。独立通过升一级并按新间隔预约，stage=3 再通过标 done。仍需帮助或失败回到 0。跳过则 snoozed 至下一天，不修改成绩。正常课程已有同概念且符合异题要求的独立测验可以抵扣当次复习，同一证据只消费一次。

开课时查询 due ≤ now 且 state 为 due 或 snoozed 的记录，按逾期时长、低独立分、概念键稳定排序，只取一个。用 revision 条件更新为 offered 并设置 15 秒展示租约，展示后延长至选择结束或课堂退出；无人回应则下节课再问，本课不重试。接受后把 offer_id 和目标题卡写入会话，完成与更新计划同事务。崩溃后按会话状态恢复或释放租约。教师指定任务、previous_session_id 四步续课优先，避免重排课程。无常驻后台线程、无离线唤醒。

## 6. 接口与前端接入

以下为拟新增协议，前缀 `/api/v1`。使用 Strict 模型，禁止额外字段。身份从认证上下文取得。写接口采用 request_id 幂等与 expected_revision 乐观锁，事件继续使用 event_id 和 version。重复相同请求返回原结果，键相同内容不同返回 409。授权失败 403，跨范围对象统一 404，参数错误 422。

| 方法与路径 | 权限 | 语义 |
|---|---|---|
| GET /me/learning | 本机学生 | 当前偏好、近期进展、可选复习、偏好版本 |
| PATCH /me/preferences | 本机学生 | 只修改允许的提示形式、安静和复习偏好 |
| GET /students/{student}/concepts | 授权教师或本人 | 分页返回概念、样本数、独立分、证据摘要和复习时间 |
| POST /students/{student}/evidence/{seq}/invalidate | 教师 | reason 枚举，撤销与重算，返回受影响概念 |
| POST /sessions/{sid}/events | 原有会话权限 | 增加 activity、offer_response，仍通过作业队列 |
| POST /students/{student}/erasure | 教师二次确认 | 返回 202 与作业 ID，GET 同路径加 /{id} 查询结果 |

```json
{"event_id":"e_22","version":12,"type":"offer_response","offer_id":"o_7","response":"accepted"}
```

protocol.Event 增加互斥字段验证。response 仅允许 shown、accepted、dismissed、quiet；仅 pending → shown → accepted/dismissed，quiet 可直接取消。回执延迟时前端先确认 shown 作业成功再提交选择，使用返回的新版本。学生无权使用现有教师 receipt 通道。activity 只传 editing_start、editing_end、foreground、hidden、playback_start、playback_end 等枚举，编辑中本地持续阻止展示。页面重新可见需重新同步会话；不上传草稿或按键轨迹。事件流新增 coach.offer、coach.cancelled、learning.updated，沿用原 cursor 机制，断流后以快照为准。

前端分三步接入。先在独立调试页加入合成时钟、决策原因、证据和复习队列。再给 Unit 2 新增独立 v1 客户端和 useCoachOffer，开课时在 legacy 与 v1 二选一，v1 禁用旧 useObservation 的自动发送；同一答案不得提交两套 reducer。最后增加学生端“为什么提醒我”“这节课安静”“忘记这条”和教师端证据核对页。新增 POST /me/disputes 接受证据 seq 和原因枚举，学生请求纠错可即时隐藏争议项，教师确认后重算。旧课保持既有路由、设备保护锁与功能。

## 7. 数据治理、迁移和降级

**先解决删除语义，再开放长期记忆。** 现有 DELETE /students/{student}/memory 只清 KV。启用新版后，旧入口也必须清除新记忆、关联复习、个性化缓存和待展示项，禁止从旧快照重新学习。保留兼容响应字段，并在 UI 区分“重置学习记忆”和“清除全部数据”。

完整清除作业按以下顺序幂等执行。

1. 将删除作业标记为 erasing，禁止该学生读写和新建会话，断开 SSE，等待正在执行的任务退出。旧任务提交时再次检查删除作业状态。
2. 按 owner、student 收集全部 sid，在同一事务内先删 trace、job，再删 session、KV、四张新表中该学生的记录。另行清理经确认关联的旧课程数据、客户端存储和临时文件。无法确定旧数据归属时不得误删或声称已全部清除，列出待核对范围。
3. 日志只记随机作业号、计数、时间与状态。失败保留冻结状态并重试。旧备份恢复前应用删除记录，无法确认的备份不得自动恢复。逻辑删除不等于磁盘安全擦除，终端需启用磁盘加密。第三方留存及离线副本单独列明。
4. 新增 trace 只写原因码、策略版本、分桶时延和结果，不写原文。上线前检查旧 trace、dialogue 和 job.result 的保留期与可见范围，建议结束后 7 天清理可恢复正文，需保留的复盘改为结构化摘要，不能破坏仍有效的续课引用。

**迁移与回退。** 默认关闭新功能，建表前备份测试副本，校验旧记录数量。只迁移教师确认的偏好，旧 episodes、last_* 作只读参考，不反推成绩。保留 use_legacy_profile 的明确授权。配置 PERSONALIZATION_MODE=off|shadow|active，单独设置 PROACTIVE_ENABLED 和 REVIEW_ENABLED。off 走原版，shadow 仅在授权沙盒计算并对比，不发提示，active 启用新版。紧急关闭主动提示必须同时禁用旧自动提示，不能因切回旧路径恢复打扰。关闭后仍执行删除与过期清理。

**失败处理。** 读模型异常时当前课退回固定教学且不主动。写入失败保持原进度、返回可重试错误；先查原 job，已失败的重试须用新 event_id 并关联原请求，按 task_instance 去重。无网络时使用本地题卡和模板。模型输出不合规丢弃。身份不明时禁止读历史。首版不启用真机连接，不改变 motion、视觉授权与设备锁。

## 8. 可分工的 PR 路线

所有 PR 基于包含 #4 的代码，未合并时使用堆叠分支并注明基线。下列编号为方案内部编号。每项交付实现、迁移或接口说明、自动测试和关闭方式；接口变更同步生成 OpenAPI。保留原编号。B 和 C 可以并行，D 和 E 在两者完成后并行。先完成 B–F 的口语演示，再交付 G。

| 包 | 依赖 | 可认领工作 | 合并验收 |
|---|---|---|---|
| B 记忆仓库 | 基线 | 迁移、证据、状态、清除与纠错 | 重放幂等，删除后恢复无旧记忆 |
| C 教研与评分 | 可先独立设计 | 两套异题、题卡映射、独立与受助标注样本 | 正反例逐条可复现，未知结果拒绝评分 |
| D 学生模型 | B、C | TurnResult、抽取、聚合、检索 | 固定时钟重放分数一致，模型看不到原文记忆 |
| E 主动交互 | B、C | 策略函数、定时器、展示回执、Unit 2 客户端 | 抢话、拒绝、旧版双发测试通过 |
| F 复习闭环 | D、E | 课末计划、租约、次日异题、复习反馈 | 隔日重启可复习，重复提交只推进一级 |
| G 成长档案 | D、F | 策略效果、学生解释与教师纠错面板 | 每个指标可查来源，撤销后同步变化 |

## 9. 验证和发布门槛

设计阶段可在仓库根目录执行 `python3 docs/design/check_personalization.py -v`。使用内存库检查学情分区唯一性、证据去重、提示占位与取消、复习唯一性。不覆盖下列待实现的业务测试。

| 测试 | 输入 | 必须观察到 |
|---|---|---|
| 连续两日 | 第一天受助通过，第二天重启换题独立通过 | 首日独立样本 0；次日 1；下次间隔 3 天 |
| 等待边界 | P75=18 秒，23 秒时开始说话 | 24 秒时无展示，结束后重新等待 |
| 并发 | 静默事件和学生输入同到，重复 SSE、重复 accepted | 不抢话，最多一次接受与一次策略记录 |
| 反馈 | 拒绝两次，手动 Help，再开新课 | 本课自动关闭，手动可用，新课按显式偏好恢复 |
| 证据污染 | ASR 失败、未完成、低置信指图、模型擅自判对 | 独立分不变，不产生薄弱项 |
| 时间 | 跨午夜、夏令时、回拨、离线七天 | 每概念一条计划，开课最多一条，无积压连播 |
| 清除 | 模型请求中权限失效、删库后恢复旧页面 | 旧提交失败，重连无历史，日志无新原文 |
| 兼容 | 开关关闭、旧课续练、设备锁开启 | 既有课堂测试通过，无新增硬件调用 |

单元层用注入时钟和固定 ID。集成层用临时 SQLite、假模型、模拟设备及事务失败注入。浏览器层用两窗口和刷新测试提示去重，覆盖旧课堂与新版入口。测试数据不含真实学生信息。

首轮发布先回放合成事件，再授权试点。硬门槛是越权读取、明确发言中自动展示、同题重复展示、重复计分均为 0。建议在目标终端用 1 万条合成证据测量，本地策略与相关查询合计 P95 小于 50 ms，不含模型和播放。记录 eligible、shown、accepted、dismissed、next_independent_result 和 policy_version，按学生与概念聚合。核心指标为「到期后 7 天内首次有效异题独立通过数 / 有有效异题测验数」，同时报告复测覆盖率、受助比例、每课打扰次数和拒绝率。未复测单列，避免只统计愿意回来的学生。比较相同概念与难度下的固定策略和个性化策略，样本不足不下效果结论。
