# 悟空口语课｜Agent Runtime 感知与学情联调

PR #3 集成版 · 基线 `1dbf3ac` · Unit 2 迎新服务台 · 供苗骞、刘俊毅联调

**先跑接口**。进入 `backend`，在已安装依赖的 Python 环境运行 `python -m unittest test_runtime -v`。测试使用临时数据库和合成事件，无需真机、摄像头、密钥或运行中的服务。下方是暂定协议，收到感知端样本后再校准。

## 刘俊毅 · 两组输入怎么试

每行 JSONL 是一次 `POST /api/events`，请求类型为 `application/json`。时间单位为秒。开课后在「悟空镜像 → 本轮模拟证据」查看学生和会话 ID。可用查询参数 `?studentId=pad_…&sessionId=spk_…` 传两个 ID，也可放进每条 JSON 的顶层，正文优先。每次重开要换会话 ID。示例见 [runtime-events.jsonl](runtime-events.jsonl)。

**一、快速练习里验证学生指图。** 选「本地试课 · 电脑播音」与「快速练习」，等新生问完。以下两条指图事件任选一条。优先使用路线码，未提供路线码时才读坐标。

```json
{"source":"video","type":"map_point","t":1.0,"detected_t":1.08,"confidence":0.96,"data":{"route":"H"}}
```

```json
{"source":"video","type":"map_point","t":1.0,"detected_t":1.08,"confidence":0.96,"data":{"x":0.82,"y":0.45}}
```

坐标暂定以**屏幕上的地图内容区**左上角为原点，向右、向下为正。感知端先完成裁剪、镜像修正和归一化。横向分区为 `[0,1/3)` 左 T（Library Terrace）、`[1/3,2/3)` 中 R（Market Ramp）、`[2/3,1]` 右 H（Glass Hall）。纵坐标只校验范围。坐标缺失、越界、未知路线或置信度低于 0.75 清除旧指向。点图本身不计成绩。

依次发送下面两句，中间观察一次状态。第一句后 `candidate="H"`、`currentDirective.allowSpeech=false`，悟空先示意等待。学生继续说话时会撤回示意。明确让轮后才问 “Via Glass Hall?”。不确定时会先问是哪条路线。

```jsonl
{"source":"audio","type":"asr_final","t":2.0,"detected_t":2.12,"confidence":0.96,"data":{"speech_id":11,"speaker":"student","text":"I'd take this one."}}
{"source":"audio","type":"asr_final","t":3.0,"detected_t":3.12,"confidence":0.96,"data":{"speech_id":12,"speaker":"student","text":"Go ahead."}}
```

**二、在「体验复盘 · 4 次回应免密钥」或完整课验证举手。** 进入新会话，等界面显示「轮到你了」，单独发下面这一条。也支持 `hands_up`。

```json
{"source":"video","type":"behavior_start","t":4.0,"detected_t":4.08,"confidence":0.94,"data":{"behavior":"hand_raise","speaker":"student"}}
```

预期 `mappedSignal="hand_raise"`，符合话轮条件时产生已有的 `workshop_offer`，学生可接受或拒绝。不会自动判分、调用模型或直接发硬件命令。每题最多询问一次，同一会话跨题冷却 60 秒。置信度低于 0.75、学生在说话、播报中、已给提示或「本课静默」时不询问。静默由课堂端通过 `quiet_on / quiet_off` 同步到会话。快速练习不使用这套主动求助流程。

两种视频信号都用 `source="video"`。声源请显式标注 `data.speaker`，非学生信号不会进入课堂，缺省按学生处理。语音段请同步发 `speech_start` 和 `speech_end`，同一段沿用整数 `speech_id`，新语句换号。完整课的公开 `asr_final` 只记录，不发给 DeepSeek。快速练习沿用既有语言理解配置，离线验证请留空模型配置。

**核对状态**。接口返回的 `ok` 和 `mappedSignal` 只表示事件已接收和分类。以 `GET /api/speaking/sessions/{sessionId}?studentId={studentId}` 的 `activePointing`、`candidate`、`workshop.offer`、`currentDirective` 为准。SSE 只提醒页面刷新，前端不重复提交事件。

## 跨课画像 · 只读

合并服务的 `GET /api/runtime/profile/{student_id}` 仅允许已认证且有归属关系的教师访问。沿用 [v1 令牌配置](agent-runtime.md)，另由运维设置 `WUKONG_LEGACY_OWNERS`，值为原始学生 ID 到唯一 owner 的 JSON 映射，例如 `{"sample":"school"}`。缺少令牌返回 401，学生令牌返回 403，未映射或跨账号返回 404。独立 v1 服务不暴露此原始画像接口。返回 `studentId` 和 `units`。只汇合同一个 ID 的记录，缺失返回 `null`，不初始化记忆、不写表。请用测试账号在本机联调，复盘可能包含学生原话。

| 字段 | 数据与来源 |
| --- | --- |
| `units["unit-1"]`、`units["unit-3"]` | 分别按原 ID 和 `unit-3:` 前缀查旧记忆，返回 `kpMastery`、`weakPoints`、`independentWins`、`updatedAt`。旧表没有可靠来源，标为 `source="unknown"`，不计入正式或模拟桶。 |
| `units["unit-speaking-welcome"].real`、`.simulated` | 各取最新已完成且有复盘的一轮，包含 `source`、`sessionId`、`completedAt`、`reflection.weaknesses` 和下轮任务。跳过免密钥试练、未结课和无复盘的记录。当前课堂创建的是模拟会话，使用实体播音也不改变来源。 |

各课当前可能使用不同 ID。该接口不会凭昵称或设备自动把不同账号认成一个学生。

## v1 复盘和授权学情

在 `POST /api/v1/sessions` 中设置 `use_legacy_profile: true` 可按上面的映射启用跨课参考。默认关闭。只允许把教材已知的未掌握知识点和口语任务键加入规划上下文，保留来源区分，不向模型传输旧课原话、评语或身份信息。旧表须存在于同一 SQLite 文件中。不要让两个服务进程同时管理该文件。

v1 口语课完成后，查看 `snapshot.lesson.reflection`。下一轮创建时传入上一节 v1 会话 ID，例如以下请求体，调用时替换 ID。学生、owner、技能和模式必须相同，不指定 scenario。服务端在创建与开课时分别核对上轮终态，切换情境并生成四轮任务。原课堂的 spk_ ID 仍使用下方原接口。

```json
{"student":"sample","skill":"speaking","mode":"demo","previous_session_id":"0123456789abcdef0123456789abcdef"}
```

v1 选题仅从本轮修正或受助的任务中采用模型建议，优先参考历史重复弱项作为备选。缺少可用建议时保留教材规则。课堂回执失败不会写入完成复盘。

## Step 1 · 复盘与再次核验

**这次验证的问题**是学生讲错一次以后，系统能否依据真实作答，换一个条件再考同一项，并区分独立完成、修正后完成和借助提示完成。

学生说 “Glass Hall is twenty seconds faster than Market Ramp.”，经追问补答 “Ten seconds.”。结课后保留第一次尝试，参照地图给出 **4:40 − 4:30 = 10 秒**。下一轮新生从希望少走改成赶时间。学生要再次比较两条路，推荐路线也从 Market Ramp 改为 Glass Hall。系统单独核验时间比较这一步。

## 本次接入范围

1. **输入**。沿用 `POST /api/events` 和 `POST /api/speaking/sessions/{sid}/input`。前者供感知服务使用，后者处理课堂输入和模拟回执。SSE 只通知页面刷新。完整课的公开 `asr_final` 不直接触发付费模型判分。
2. **决策与执行**。`backend/app/speaking_api.py` 的 `apply` 检查学生和版本，分发给课程策略或回执处理器，再交还原来的 SQLite 条件写入。纯观察不递增版本。现有规则、模型校验、话轮、设备锁和动作保护仍在课程及硬件层。
3. **复盘**。只有最后一句 `workshop_finish` 成功完成才生成 `reflection`，与终态一起保存。失败、取消、过期指令不结课。记录最多两句独立作答和两组原话对照。指错地图单独处理。演示提词本身不推断薄弱项。
4. **再练**。`backend/app/speaking_review.py` 优先选修正过的任务，其次选受助任务，切换 A/B 情境并复用对应教学阶段的四张任务卡。全对时转向比较或改道挑战。专项练习默认收起提词，不插临时加练，结课时按 `focusKey` 核验。原课堂基于规则和教材选题。v1 在线模式可在最后一次教学决策中建议重点，不追加模型请求。

## 接口对接

| 维护方 | 现有契约与本轮变化 |
| --- | --- |
| 刘俊毅 · 感知 | `PerceptionEventRequest` 使用 `source=audio/video`、`type`、`t`、`detected_t`、`confidence`、`data`。携带实际 `studentId`、`sessionId`，同段语音复用整数 `data.speech_id`。内部 `Input.version` 由服务端适配。 |
| 苗骞 · 模型与设备 | 继续使用 `speaking_agent.Decision` 与 `currentDirective`。高层意图包含 `directiveId`、`intent`、`allowSpeech`、`utteranceEn`、`speechRate`、`expression`、`gesture`。设备执行走原 `/robot`，由服务端负责真机回执。新一轮默认不继承动作授权。 |
| 佳灿 · 运行与交互 | 课堂策略产出指令，Runtime 处理事件、回执与保存。结课返回 `reflection.highlights / optimizations / weaknesses / nextSessionPlan / verificationZh`。弱项使用当前课的任务键，如 `time`、`point`。 |
| 文慧 · 教学 | 核对五段任务的首句、改写示例、换情境后的约束及独立完成标准。 |

感知事件示例，发送到 `POST /api/events`，时间单位为秒。替换为当前课堂的两个 ID。

```json
{"source":"audio","type":"asr_final","t":8.1,"detected_t":8.3,"confidence":0.94,
 "studentId":"pad_…","sessionId":"spk_…","data":{"speech_id":12,"speaker":"student","text":"Ten seconds."}}
```

两种新开课方式都使用 `POST /api/speaking/sessions`。专项只提交上轮 ID，由服务端校验学生、课程、模拟来源和结课状态，读取已保存的方案。免密钥试练禁用真机，记录保存在本地模拟会话中，不进入常规历史。原有快速练习保持原流程。

```json
{"studentId":"pad_…","lesson":"preview","scenarioId":"A"}
```

```json
{"studentId":"pad_…","lesson":"followup","previousSessionId":"spk_…"}
```

## 复现与下一步

运行 `./start-dev.ps1` 后，打开 [Unit 2](http://127.0.0.1:5173/?unit=unit-speaking-welcome)，选择「本地试课 · 电脑播音」和「体验复盘 · 4 次回应免密钥」。按下面顺序打字提交。第一题先故意答错，再补答。

| 任务 | A · 希望少走 | B · 点击「开始专项练习」后赶时间 |
| --- | --- | --- |
| 比较时间 | Glass Hall is twenty seconds faster than Market Ramp. → 追问后另发 Ten seconds. | Glass Hall is ten seconds faster than Market Ramp. |
| 比较路程 | Glass Hall is forty meters longer than Market Ramp. | Glass Hall is forty meters longer than Market Ramp. |
| 选路 | I recommend Market Ramp because it is shorter. | I recommend Glass Hall because it is faster. |
| 纠正走法 | Take the middle path via Market Ramp. | Take the right path via Glass Hall. |

验收见 `backend/test_runtime.py`、`backend/test_speaking_workshop.py`、`backend/test_speaking_agent.py`、`tests/speakingReflection.cjs` 和 `tests/speakingPerception.cjs`。浏览器测试沿用 [口语课验收环境](speaking-agent.md#验收)。完整课仍依赖官方 DeepSeek。

**建议下一次只验证一个具身交互**。学生指图说 “this one” 时，悟空先等待。学生继续讲就撤回举手，明确让轮后才澄清。记录打断次数、指图匹配率和让轮到回应的延迟。

- **苗骞**负责模型输出约束、真机超时与回位异常、现场硬件验证。本次保留既有接口。
- **刘俊毅**请提供脱敏举手、指图和语音各一条 JSONL。确认举手名称、指图输出的是路线还是坐标、坐标是否已裁剪和镜像修正，以及能否区分学生与悟空的声音。
