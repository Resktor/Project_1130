# 学生记忆如何从一次作答进入下一节课

## 当前后端

桌面端使用 FastAPI 和本地 SQLite，默认库为 `backend/data/wukong_agent.db`，也可通过 `DB_PATH` 指定。每个库使用一个服务进程和一个 worker。启动时自动建表并导入[本地书目](../backend/kb/library.json)。学生端以结构化记录和知识点标识检索记忆，本地模式无需大模型或向量数据库。正式云端账号、跨设备同步和生产部署尚未接入。

## 一条作答的路径

```mermaid
flowchart TD
  Login[学习账号] -->|后端校验| API[学生课堂 API]
  API -->|会话、事件 ID 和版本| R[AgentRuntime]
  R --> C[当前回合 Context]
  B[(course_book 教材版本)] --> T[教材 Skill]
  S[(agent_session 课堂快照)] --> C
  M[(course_student 个人知识点和偏好)] --> P[加练规划器]
  C --> T
  T --> G[本地评分]
  G --> U[同一个 SQLite 事务]
  U --> E[(course_evidence 作答证据)]
  U --> M
  U --> S
  T --> P
  P -->|保留原题，再按需要加练| Task[下一项学习任务]
  Task -->|屏幕呈现| API
  Task -->|手动授权| Device[悟空表情或英文朗读]
```

[账号服务](../backend/app/classroom_auth.py)从登录凭证得到 owner，学习者由后端固定为 learner。[课堂 API](../backend/app/agent/skills/adaptive/api.py)检查会话归属，前端不能传入任意学生 ID。学习状态按 `owner + student + unit` 读取，同一账号不同章节分别积累。当前没有默认的跨学科或跨章节推断。

| 层次 | 记录与用途 | 生命周期 |
|---|---|---|
| 教材依据 | `course_book` 保存章节内容、教材版本和必做清单的来源。同章新旧版本可同时存在 | 本课固定版本。版本摘要不覆盖音视频文件内容 |
| 当前回合 | [Context](../backend/app/agent/context.py)持有输入事件、题次、临时判定和待写证据 | 一次事件处理。通用对话历史对教材 Skill 关闭 |
| 本节课堂 | `agent_session.snapshot` 保存题目、错答次数、提示、已完成的原题、加练、时间和作文草稿 | 逐次提交，可暂停和重启恢复。新课创建新快照，历史小结可回看 |
| 学习证据 | `course_evidence` 按章节、教材版本、课次、事件、题次、知识点、变式、结果、错因、时间记录 | 启动时清理超过 90 天的行。提示和跳过有记录，不作知识错误处理 |
| 长期学习状态 | `course_student.preferences` 保存兴趣、安静与提醒偏好。`progress.targets` 记录错因、独立完成数、重点、掌握和前次独立表现。`recent` 用于避免紧邻重复 | 跨课保留，无 90 天自动清空。达到条件标记掌握，后续出错可重新进入复习 |
| 执行记录 | `agent_job` 按会话与事件去重，`agent_trace` 记录执行状态，`course_dispatch` 按会话版本认领真机操作 | 用于排查和防重。物理操作不参与学习评分 |

[Runtime](../backend/app/agent/runtime.py)按会话排队。[教材 Skill](../backend/app/agent/skills/adaptive/skill.py)在事件处理期间准备反馈和下一步。[记忆适配器](../backend/app/agent/skills/adaptive/catalog.py)在提交前复查学生记录版本。有效事件的证据、派生状态、作业状态和课堂快照在同一个事务内生效，任一步失败都回滚。题内第一次错误可以留下证据，终局成绩用唯一索引限制为每题次一次。网络重传不会再计一笔成绩。外部设备操作不可由数据库撤回，单独保存认领与回执。

## 两节问路课的实际例子

1. 第一节课，时间差回答为 10 meters。记录一次 `wrong_unit`。学生自行改正，第一项加练允许跳过。
2. 接下来距离差回答为 40 seconds。两次错误都归入 `units`，标记为「时间与距离单位」重点。此时教材完成 9/20，当前仍在第 10 项。
3. 关闭后端再启动并登录，恢复第 10 项和第一次错答。求助后答对按受助完成记录。第一节课共 20 项必做，另安排两项加练，跳过的加练不计对错。
4. 第二节课，读取上一课的重点，预排一项同知识点加练。跨课并在不同题目上独立完成，标记掌握。再次开课仍然有 20 项教材任务，不再常规追加该重点。

[回归测试](../backend/tests/test_classroom_catalog.py)的 `test_restart_preserves_a_cross_task_priority_after_evidence_expiry` 另外验证清理过期证据不会连带删除重点。以上为合成作答，未衡量真人学习效果。

### 本地试用规则与尚未打通的部分

- [规划器](../backend/app/agent/skills/adaptive/planner.py)按已标注的知识点 ID 聚合同类错误。两次明确错误可来自同一道题的两次不同作答，也可来自不同题。错因、受助和自行修正都可触发复练。掌握需要两次相隔课次且题目标识不同的独立正确证据。只是切换 A、B 情境编号不能证明迁移。单知识点每课至多加练 2 项，每章每次至多 6 项。这些数值仍需教研验证。
- 学生书架的优先级主要由同章错点和受助情况驱动。[独立 v1 练习模式](../backend/app/agent/personalization/planner.py)另有基于 `learning_evidence`、`learner_state`、`review_plan` 和 `coach_offer` 的实验功能，复习间隔为 1、3、7、14 天。原口语课另有 [speaking_focus_memory](../backend/app/speaking_focus.py)。这些历史和实验数据不会自动进入书架的学习状态。
- `agent_memory` 另存通用进度、最近经历和总结，默认 90 天有效。该期限不覆盖课堂快照、写作定稿、账号和长期错点。退出只撤销当前登录。书架还没有完整的教师纠错重算、学生自助清除或跨版本知识点映射流程。
- [可选模型](../backend/app/agent/skills/adaptive/generator.py)只接收当前任务所需材料、目标、偏好和最近两项结果的类别。原题和评分留在本地。写作草稿和定稿需保存到课堂快照以供恢复与导出，不能把整个 SQLite 文件当作匿名日志共享。

使用说明见[运行手册](agent-runtime.md)，验收结果见[测试记录](agent-validation.md)，产品目标和待确认项见[项目需求](../REQUIREMENTS.md)。
