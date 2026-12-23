# 悟空 Agent Runtime v1

详见 [PR #3 感知、授权画像与专项再练](agent-runtime-v2.md)。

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

一个 Agent 绑定一节课，agents 与 sessions 为同一 ID 的两个入口。start、普通输入、工具执行异步返回作业，使用 GET /api/v1/executions/{id} 核对 completed 后再读进度。提交成功只代表入队。取消使用 POST /api/v1/executions/{id}/cancel。重传沿用 event_id，失败后明确重试使用新 ID。可带 version 防止旧页面提交。interrupt 直接暂停。restore 会暂停运行中的会话，GET 只读。重置后使用新的事件 ID。

full 为默认在线模式。由服务端配置 DEEPSEEK_API_KEY 或项目原有钥匙串。完整课缺少凭证或推理异常时保留进度。quick 为口语快速规则练习，写作 quick 和 demo 共享本地检查。完整课会把必要文字、教学档案与近期学习摘要发给官方模型。只有具备授权的数据才可用于在线模式。v1 不接收音视频，camera 仅接受 hand、away、present 分类并检查 visual_consent。语音输入提交转写文字。旧课堂的 Ava、Chrome ASR、缓存和机身媒体权限仍见 [口语说明](speaking-agent.md)。

每个回合最多 4 次规划、16 次工具调用、40 秒，课堂技能 35 秒，普通工具默认 5 秒。每次模型输出最多 700 token。每轮扣减序列化字节加输出预留，合计上限 64000。若需货币限额，按自己的合同同时填写 WUKONG_TURN_COST_LIMIT、WUKONG_INPUT_PER_MILLION、WUKONG_OUTPUT_PER_MILLION，使用同一币种。按输入字节与输出上限估算，无法替代供应商账单或账户限额。未配置价格时仅执行用量预算。

## 架构与迁移边界

```mermaid
flowchart TB
  A[口语与写作应用] --> V[FastAPI v1]
  V --> R[AgentRuntime]
  R --> B[会话 FIFO 与定时器]
  B --> L[run_turn]
  L --> C[Context 与分层记忆]
  C <--> S[(SQLite)]
  L --> K[SkillRegistry]
  K --> P[Planner]
  P --> M[DeepSeek 或兼容 Provider]
  P --> T[Registry 与 Policy]
  K --> T
  T --> E[Engine]
  E --> D[模拟器与平板状态]
  E --> X[可选 BackendAdapter]
  R --> H[Trace 与 SSE]
  O[旧口语输入与写作下一步] --> F[Classroom 内部绑定]
  F --> E
  E --> U[原课程判定与原数据库]
  F --> W[仅已认领设备指令]
  W --> G[悟空原保护锁与真实回执]
```

旧口语会话仍由 speaking_api.apply 校验版本和写入，原写作步骤仍由 agent_engine.plan_writing 处理。两者通过 Classroom 内部工具进入共享执行引擎。旧机器人派发只接受同源课堂已经认领且 running 的指令，仍由 speaking_robot.perform 检查姿态、播放和回位。麦克风依然在既有锁和话轮检查下开启。旧端点的身份边界没有整体迁移，禁止将合并服务直接暴露到公网。旧课堂的页面定时器、原数据库与 v1 作业、记忆和历史彼此独立。v1 独立调试页只控制模拟设备。

## 回合与工具

```mermaid
sequenceDiagram
  participant U as 学生或定时器
  participant R as Runtime
  participant DB as SQLite
  participant K as Skill
  participant M as Planner
  participant E as Engine
  U->>R: Event 与可选版本
  R->>DB: 作业去重
  R->>DB: 载入快照和隔离记忆
  R->>K: 解释输入与教学约束
  opt 需要在线推理
    loop 有工具请求且预算充足
      K->>M: 任务、历史和工具描述
      M->>E: 校验并执行单个动作
      E-->>M: 回执或可恢复错误
    end
    M-->>K: 结构化教学决策
  end
  K->>E: 地图或写作校验后编排输出
  E-->>K: 语音、表情、动作回执
  K-->>R: 评估和下一任务
  alt 进度有效且关键通道完成
    R->>DB: 同事务提交版本、快照、记忆、作业、终态事件
  else 失败或取消
    R->>DB: 仅记失败或取消，保留旧进度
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

profile 支持等级、掌握点、薄弱点、语法、发音、偏好、复习计划。教师 PUT profile 可带 ttl 秒数，DELETE memory 需要先暂停课堂。删除长期记忆不会删除课程快照、作业、历史回执或旧表。没有自动生成发音评分。请按部署要求另设记录留存和备份策略，限制 SQLite 文件访问。MemoryRepository 只定义读写边界，其他数据库、外部检索和向量服务仍需实现和事务适配。

GET /api/v1/sessions/{sid}/stream 使用带授权头的 fetch 或 curl。每个 SSE 帧的 id 为 seq，event 为 kind，data 为 Record JSON。断线使用 after=最后收到的 seq，历史查询每页最多 200 条。空闲每 15 秒发送注释心跳。trace_id 等于作业 ID，event_id 对应输入，tool_call_id 唯一标记一次调用。/traces/{sid} 与 /sessions/{sid}/history 支持这三个筛选参数。事件包括 student.input.received、agent.state.changed、model.called、agent.decision.created、tool.execution.started/completed/failed、robot.state.changed、lesson.evaluated、lesson.progress.updated、memory.updated 和 system.error。工具完成不保证回合已提交，核对执行状态和版本。

## 扩展示例

在 create_runtime 返回前注册。以下 Python 片段在 backend 导入，不需改循环。

```python
from app.agent import create_runtime
from app.agent.tools import Tool, Content
from app.agent.skills import Writing

runtime = create_runtime()

async def word_count(params, ctx):
    return {"data": {"words": len(params.text.split())}}

runtime.engine.registry.register(Tool(
    "lesson.word_count", "统计英文单词", word_count, Content,
    permissions=("skill", "model", "teacher"), idempotency=True,
))

class Intro(Writing):
    skill_id = "intro"
    learning_objectives = "用一句话介绍自己"
    required_tools = ("tablet.show_question",)

    async def run(self, ctx):
        if ctx.event.type == "ready":
            ctx.snapshot.update(task="intro", feedback="What is your name?")
            await ctx.call("tablet.show_question", {"text": "What is your name?"})
        elif ctx.event.type == "text":
            ctx.snapshot.update(task="done", completed=True, feedback="Thank you!")
        return ctx.progress()

    def summary(self, ctx):
        return {"completed": True}

runtime.skills.register(Intro())
```

新设备先做模拟适配。生产硬件需另行实现受监督入口、权限校验、紧停和回执，保持通用 execute 对实体动作拒绝。

```python
from app.agent.adapters import SimulatorAdapter

class Preview(SimulatorAdapter):
    async def execute(self, name, params):
        if name == "gesture" and params["name"] == "encourage":
            params = {"name": "nod"}
        return await super().execute(name, params)

# sid 取已创建的会话
runtime.devices[sid] = Preview()
```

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

停服，使用 SQLite backup 保存数据库副本。回到基线 1dbf3ac 时原表无需修改。可保留新增表，或仅在已备份的副本上运行 [回滚 SQL](agent-rollback.sql)，四张新表及其记录将删除。不要在同一库同时运行多个 Runtime。变更可用 `git diff 1dbf3ac...feat/agent-runtime -- backend/app` 审查。参见 [验收报告与缺口](agent-validation.md)。
