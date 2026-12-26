# 悟空一对一口语 Agent

## 开课

Mac 上安装 Chrome、Node.js、uv、ffmpeg 和 Swift 工具链，在仓库根目录运行 `./启动悟空口语课.command`。窗口默认进入 Unit 2 的完整课。服务绑定本机 5173 端口。其他平台可先在 frontend 运行 `npm ci && npm run build`，再进入 backend，用 Python 3.12 安装 requirements.txt 并执行 `python -m uvicorn classroom:app --host 127.0.0.1 --port 8000`，在 Chrome 打开 [平板模拟入口](http://127.0.0.1:8000/tablet.html?unit=unit-speaking-welcome)。

1. 使用页面临时密钥、服务端环境变量 `DEEPSEEK_API_KEY` 或 Mac 启动器生成的 `backend/.venv/bin/configure-deepseek`。完整课只访问官方 DeepSeek。不要提交密钥、配对文件、学生数据库或现场日志。
2. 要复现迎新演示，打开「悟空镜像」，选 A「希望少走」，收起面板。勾选「演示提词」。情境 B 会改为赶时间，推荐路线和封路后的走法都会改变。演示例句按辅助练习记录。
3. 真机选择「悟空麦克风」和「语音开课」。若需要动作，先现场检查机身，确保已拔线、平地站稳、两侧净空、无异常且有人看护，再选「语音＋动作」。默认不驱动关节。课堂不会远程起立或解除机身保护。无设备时可选电脑播音并打字。
4. 听到问候后看到绿色收音状态就回答。无需故意沉默。指图题先选路径。示例可填入回答框，检查后自行发送。临时追问和加练会改变当前参考句。开口困难时可请求提示、说 “Repeat” 或 “Slow down, please”。
5. 点击「重新开始」可保留情境、课程和设备选择，从首轮重新练习。刷新同一标签页会核对会话和回执。收音、动作不会自动恢复。设备回位未确认时停用动作并现场检查。

## 一个话轮如何完成

| 阶段 | 责任 |
| --- | --- |
| 观察 | 浏览器在学生话轮收音或收文字、地图点击。连续静默 12 秒可触发提示。举手检测另行开启。 |
| 决策 | speaking_agent 使用当前任务、最近对话、课堂记忆、已点路线及上次表现，向 DeepSeek 请求推进、追问、示范、答疑或加练的结构化结果。 |
| 校验 | 后端检查输出结构、任务、地图、单位、可用表情及动作。模型无法下发关节角度。地图点错或数字明显矛盾会触发纠正。 |
| 执行 | speaking_api 通过版本和指令 ID 认领一次执行。speaking_robot 在设备锁下检查姿态和电量，协调外放、表情、头部和单臂动作，核对回位。 |
| 反馈 | 每个设备通道单独记录结果，完成后再打开下一话轮。练习记录区分参考过提示、修正后完成和独立完成。 |

推理连接异常或 502、503、504 最多重试一次，可能增加在线用量。鉴权、余额、限流或输出校验失败时保留原进度。已经发出的实体动作不自动重发。双臂庆祝已禁用，迈步和双手示意只在平板预览。

## 语音与数据

- **学生书架**使用[按课准备语音](agent-runtime.md#选课后准备悟空语音)。在口语课中明确同意并开始学习后，按当前进度提前合成最多 4 句教材固定台词，预备和播放都用 0.85 倍速。原版口语课仍保留下面的批量准备方式和下一句预测。两种入口按各自语速匹配缓存。
- **收音**。机身麦克风输出 16 kHz 单声道 PCM16LE。USB 使用桥接的 `GET /audio-stream`，配对 Wi-Fi 使用 `POST /lesson-mic`。课堂通过 Web Audio 构建音轨交给 Chrome Web Speech API，识别语言为 en-US。需要支持音轨识别的新版 Chrome。断开时不会偷偷切换到本机麦克风。
- **外放**。edge-tts 在线合成微软 en-US-AvaNeural，ffmpeg 转码，按 18% 幅度送至悟空。正常速率上限 0.90，慢速 0.78。可在 backend 运行 `python -m app.speaking_cache` 提前准备教材固定台词，失败后重新执行只补缺失文件。默认存放在 backend/data/ava，可用 `WUKONG_AVA_CACHE` 指定目录。按文本及语速精确匹配，损坏或缺失时重新在线合成。自由回答不写入缓存。可通过 `WUKONG_AVA_RETRY_PROXY` 指定合成重试使用的代理。
- **数据边界**。课堂不保存麦克风录音。识别服务可能在线处理声音。课堂数据库保存已提交文字、反馈、学习证据和动作回执。DeepSeek 接收必要文字上下文，Ava 接收要播报的台词。开启举手检测后，画面在浏览器本地分析。
- **桥接依赖**。需另备与悟空配对的兼容机身桥接。仓库不含厂商 SDK、签名或 APK。[机身补丁](robot-bridge/lesson-mic.patch) 适用于已有 StudyLanServer 和 ClassroomArm 的 SDK Demo 定制工程。在该工程根目录先用 `git apply --check` 检查匹配，再应用补丁并按原有流程构建安装。Wi-Fi 麦克风要求配对证书指纹、令牌和课堂媒体授权，空请求返回 octet-stream 和 `X-Audio-Format: pcm16le-16000-mono`。单次最多 35 秒。旧设备可使用支持的 USB 桥接，或主动选择本机麦克风。

## 验收

在 backend 运行 `python -m unittest discover`。在仓库根目录安装可供 Node 加载的 Playwright 并启动上面的本机服务，设置 `LESSON_URL=http://127.0.0.1:8000`，运行以下命令。测试使用独立的练习数据库更便于清理。不要把真实学生数据用作测试夹具。

```sh
mkdir -p output/playwright
for suite in speakingAgent speakingWorkshop speakingRestart speakingRecovery speakingMotion speakingObservation speakingVoice speakingWelcome courseSwitch; do
  node "tests/$suite.cjs" || exit 1
done
```

在线模型验收需另行授权 API 用量。在 backend 运行 `python check_speaking_agent.py --online --scenario A` 或选 B。该命令使用教材例句、模拟点图和回执，不请求麦克风或真机。真实外放测试须单独设置 `WUKONG_SPEAKER_TEST=1`。真人转写和实体动作需现场核验。
