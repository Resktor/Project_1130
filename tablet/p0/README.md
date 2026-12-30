# P0 平板课堂

这是独立安装的 Android 测试包。主线版安装名为「悟空课堂·P0 主线」，包名 `com.wukong.classroom.p0main`，服务仅在本机 18189 端口运行。与原 P0、正式版和同步版隔离，首次启动使用空的本机学习库。只在测试设备使用。打包工具不会读取、导出或导入设备配对。升级测试包时使用原签名原位覆盖，勿卸载或清空应用数据。

## 学生操作

- 「打开原版课堂」和章节卡片的「原版课堂」均启动平板上已安装的原版应用，回到其原有进度。请在原版应用内选课。系统返回键可回到 P0。若原版尚未安装或已停用，P0 会提示检查安装状态。网页端仍在网页内进入所选原版课程。

- 登录后在书架、选章页或课堂中打开「悟空与音色」。中文题目使用小雨，英文题干或对话可选 Heart 或 Emma。旧设备上已下架的选择自动回到对应语言的默认音色。安静模式隐藏课内的播放和设备操作。
- 「平板试听」播放示例。「平板读本题」播放必做或加练的题目。英文选项在口语课读对话，在听力和写作课读题干。没有匹配录音时会提示。试听中点击悟空朗读会先停止平板播放。切换、关闭或将应用切到后台会停播。听辨材料继续使用教材原音，试听不影响学习证据。
- 「连接悟空」只检查既有配对的设备。就绪后课堂内可手动发送指定教材录音及表情，或只发送表情。关闭面板后仍能作答。重新打开会读回本轮真实回执，查询不会重发。结果不明时先等悟空停下，再按需手动重试。升级学习记忆或暂停后恢复同一话轮时保留原回执。每次再读必须匹配最新回执的序号，并发或过期请求不会重复播放。断开只撤销当前会话的发送资格，配对记录仍保留。
- 应用仅与普通配对指定的私网地址通信。桥接、证书、状态异常时显示提示，仍能本地作答。打开面板只查询本机会话，点击「重新检测」才会刷新设备状态和电量。这个版本不使用摄像头、麦克风或在线合成。


## 独立构建

在仓库根目录执行。以下为 Windows 已验证的工具版本。需要 JDK 17、Gradle 8.7、Android SDK Platform 34、Build Tools 34.0.0、Python 3.12、Node.js、npm 与 FFmpeg。设置 `JAVA_HOME` 和 `ANDROID_HOME`，将可执行文件加入 PATH。项目使用 Android Gradle Plugin 8.5.1、Chaquopy 17.0.0、arm64-v8a，最低 Android 8。首次构建需要下载插件、软件包和模型。普通版仍有独立的 Gradle 配置。

- 由 [P0 Gradle 工程](build.gradle)生成 Python 运行时、编译 Java、打包课程并签名。它不读取其他工作区或已有 APK 的运行时。Android 依赖见 [requirements-android.txt](requirements-android.txt)，构建工具见 [requirements-build.txt](requirements-build.txt)。
- 获取 [Kokoro 模型](https://k2-fsa.github.io/sherpa/onnx/tts/pretrained_models/kokoro.html)的非量化版本，解压到同一模型目录下的 `kokoro-multi-lang-v1_0` 和 `kokoro-multi-lang-v1_1`。语音只在电脑生成。使用仓库外的录音目录，避免覆盖其他版本。
- 使用 [Chaquopy 的 Python 依赖配置](https://www.chaquo.com/chaquopy/doc/current/android.html)。Pydantic 2.11.10 所需的 Android pydantic_core 2.33.2 由 Gradle 指定 ARM64 wheel 和 SHA-256。可通过 `--core-wheel` 传入匹配的本地文件，本轮已按此方式验证。
- 默认使用 Gradle 调试签名。升级已安装的同名测试包必须沿用原签名。自有测试签名由环境提供 `P0_KEYSTORE`（绝对路径）、`P0_KEY_ALIAS`、`P0_STORE_PASSWORD` 和可选的 `P0_KEY_PASSWORD`。请勿提交签名文件或密码。

```powershell
py -3.12 -m venv backend/.venv-p0
$python = (Resolve-Path backend/.venv-p0/Scripts/python.exe).Path
& $python -m pip install -r tablet/p0/requirements-build.txt
npm.cmd --prefix frontend ci
& $python -B tablet/p0/build.py --models $models --voices $voices
```

`$models` 和 `$voices` 为上述本机路径。Gradle 未加入 PATH 时用 `--gradle` 指定 gradle.bat。已生成当前教材录音时可省略 `--models`，打包会按当前清单逐文件核对。使用本地 ARM64 wheel 和缓存的 Gradle 依赖时可用以下命令。Gradle 离线标志不控制 Python 或 npm 的下载。

```powershell
& $python -B tablet/p0/build.py --voices $voices --gradle $gradle --offline --core-wheel $wheel
adb -s $tablet install -r -t tablet/p0/build/outputs/apk/debug/ClassroomP0-debug.apk
```

设备序列号由 `adb devices` 确认。无配对时可使用本地课堂，手动朗读需要本应用私有存储中的普通配对。安装包不含配对或学习记录。保留旧版时请勿同时用多个应用控制同一台机器人。

## 验证范围

- [题库清单](bank_tasks.py)遍历主线必做题和加练模板。[朗读生成器](voice_lines.py)仅使用公开教材与[固定提示](../../backend/app/agent/skills/adaptive/reading_prompts.py)，不使用学生草稿或标准答案。中文断句和读音见 [readings.py](readings.py)。平板 24 kHz，机身 16 kHz。
- [课程打包器](course.py)只向独立包注入设备功能标记。[本地服务](src/main/python/runner.py)只为该宿主注册设备路由。普通网页不会添加这些端点。独立包限测试设备，禁止将 APK、音频、模型、密钥、配对与数据库纳入 Git。
- 在仓库根目录执行 `python -B -m unittest discover -s tablet/p0 -p test_voices.py` 和 `python -B tests/run_classroom.py --output`。从 backend 目录执行 `python -B -m unittest tests.test_tablet_output`。设备测试使用模拟桥接。实测说明见[平板验收](../../docs/agent-validation.md#p0-平板朗读与原版入口)。
