# 悟空伴学 · 具身学习智能体原型

基于「教材作知识库 + Agent 结构化生成式学习界面」的英语听说伴学全栈原型（React + TypeScript + Vite 前端原子卡片渲染 + FastAPI + SQLite 后端知识库与动态编排），支持服务端判分防泄题、双层记忆、外部感知事件 SSE 实时推送与延迟遥测导出。

## 目录结构

- `frontend/`：自适应 H5 前端（原子卡片动态舞台、虚拟悟空模拟层、遥测抽屉）
- `backend/`：FastAPI 后端（Unit 1 知识点图谱知识库、Agent 动态编排、DeepSeek 代理、SQLite 持久化）
- `start-dev.ps1`：Windows PowerShell 一键启动脚本

## 快速启动（Windows PowerShell）

**1. 创建后端虚拟环境并安装依赖**（Python 3.11+）：
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements.txt
```

**2. 安装前端依赖**（Node.js 18+）：
```powershell
Set-Location frontend; npm install; Set-Location ..
```

**3. 启动前后端**：
- （可选）如需接入真实大模型，执行 `Copy-Item backend\.env.example backend\.env` 并填入 `DEEPSEEK_API_KEY`（留空则自动使用内置智能 Mock 引擎，也可在页面右上角「模型配置」中填写）。
- 一键启动：
```powershell
.\start-dev.ps1
```

启动后访问前端 `http://127.0.0.1:5173`（后端 API 运行于 `http://127.0.0.1:8000`，SQLite 数据库自动生成于 `backend/data/wukong_agent.db`）。按 `Ctrl+C` 停止。
