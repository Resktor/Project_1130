# 悟空教学项目协作

[团队任务池 #5](https://github.com/Resktor/Project_1130/issues/5) · [可认领](https://github.com/Resktor/Project_1130/issues?q=is%3Aissue+is%3Aopen+label%3Atask+no%3Aassignee+-label%3Ablocked) · [我的任务](https://github.com/Resktor/Project_1130/issues?q=is%3Aissue+is%3Aopen+label%3Atask+assignee%3A%40me)

## 发布、指派与认领

选择 Issues → New issue → 开发任务，写清目标、验收条件和依赖。任务模板自动添加 task。请选择一个优先级，P0 为安全或核心阻塞，P1 为本轮重点，P2 为后续改进。

| 场景 | 操作 |
|---|---|
| 指定人做 | 在 Assignees 中选择负责人 |
| 团队认领 | 留空 Assignees，默认仅团队成员可以自动认领 |
| 开放给外部用户 | 维护者在 task 上额外添加 `open-claim` 标签，移除标签可停止新的外部认领 |
| 暂时不能做 | 加 blocked，注明依赖编号。依赖满足后由维护者移除标签 |
| 自己认领 | 打开具体任务，选择 Assign yourself。没有权限则在评论申请，由维护者指派 |
| 释放任务 | 留下已完成的步骤和分支链接，然后取消自己的指派 |

以 Assignees 为准。认领前先确认没有其他负责人。大任务请拆为多张可以各自验收的 Issue。

## 评论命令

在具体任务中单独发一条评论。仓库协作者、所有者及所属组织成员可认领普通任务。外部用户仅能认领同时带有 `task` 和 `open-claim` 标签的任务。只处理新评论，不处理修改后的评论。

- `/claim` 认领开放、无负责人且未被 blocked 的 task。
- `/unclaim` 只移除自己的指派，不会影响其他负责人。移除 open-claim 后仍可释放本人任务。

请确认右侧 Assignees 已更新再开始开发。条件不满足的命令不会改动任务。多人同时认领时按同一任务串行处理，以最终指派为准。没有自动认领权限或工作流不可用时，可用上方的手动方式。

## 提交变更

例如认领 #6 后，在干净的工作区执行以下命令。没有仓库写权限的贡献者可以从自己的 Fork 提交。

```sh
git fetch origin
git switch -c task/6-motion-recovery origin/main
# 完成修改、测试并提交
git push -u origin task/6-motion-recovery
```

向 main 提交 PR。完成任务时在正文写 `Closes #6`，合并后 GitHub 会关闭对应 Issue。部分完成时写 `Refs #6`。请逐项给出验收结果和未覆盖的场景，等待审核。每个 PR 尽量只解决一个独立任务。

使用合成数据或脱敏样例。默认模拟设备，不要在无人看护或未授权时操作真机。不要提交密钥、学生原话、音视频、配对文件或数据库。
