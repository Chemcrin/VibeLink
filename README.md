# 声桥 · VibeLink

把安卓手机或平板用作 Windows 电脑的语音遥控器。按住说话，松手后在电脑本地转写。可以将文字粘贴到当前输入框，也可以给 AI 发文字和照片、查看进度、回答问题。

![模拟器中的配对、输入与回复](docs/preview.png)

[下载最新版本](https://github.com/Chemcrin/VibeLink/releases/latest) · [配置模型](docs/providers.md) · [GPL-3.0-only](LICENSE)

## 快速开始

准备一台 Windows x64 电脑，安装含 Tk 和 py 启动器的 Python 3.11。手机和电脑需要处于同一可信的 IPv4 局域网。支持 Android 5.0 及以上的 APK 安装环境，无需 Google 服务或 USB 调试。

1. 下载文件名以 `-windows-android.zip` 结尾的发布包，解压到可写目录，里面已包含 APK。若使用纯源码，先按下方说明构建手机端，或将同版本的 `VibeLink.apk` 放在项目根目录。
2. 电脑双击 `setup.cmd`。首次运行会创建独立 Python 环境、安装依赖并下载约 240 MB 的中文语音模型。默认使用 Hugging Face，访问困难时可在项目目录运行 `setup.cmd --mirror` 使用 HF Mirror。再次启动只需双击 `start.cmd`。
3. 用手机浏览器扫电脑左侧安装码，或直接复制 APK 安装。打开声桥，扫右侧配对码。没有摄像头的设备也可从相册识别二维码，或用电脑的「复制配对串」和手机的「粘贴配对串」。
4. 在电脑记事本点入编辑区。手机按住说话，松开、核对文字，点箭头。启用「松手即输入」可直接粘贴新录的一段话。操作会覆盖剪贴板，不会按回车。

电脑端可一次配对一台设备。「重新配对」会撤销旧凭据并停止声桥中的任务。每个配对码单次有效，五分钟刷新。切换局域网或电脑 IP 改变后请重新配对。

## 选择 AI

| 方式 | 适用场景 | 需要准备 |
| --- | --- | --- |
| 电脑输入 | 任意能粘贴内容的编辑器、网页和 AI 客户端 | 将光标放在目标框内 |
| Codex | 编程、项目修改、图片和工具进度 | 已登录的 Codex CLI，支持 app-server |
| DeepSeek Harness | 编程、工具进度和单次授权 | 已配置 ACP 的 DeepSeek Harness 与 Node.js，或可用的 dsh.exe |
| 本地 ACP 程序 | 其他支持 ACP v1 标准输入输出的编程助手 | 可信的 Windows 可执行文件与启动参数 |
| 兼容 Chat Completions 的接口 | 模型对话、流式文本、可选图片 | 模型 ID、接口根地址，按需提供密钥环境变量名 |

点电脑端 **管理 AI**，添加或编辑服务。内置 Ollama、LM Studio、Gemini、Claude、通义千问和 OpenAI 地址预设，也能填自定义接口。选择实际有权限的模型，并按模型能力启用图片。手机会自动更新，左右滑动可切换服务。普通聊天接口只发送对话与所选图片，没有文件或执行命令的权限。具体配置见 [接入指南](docs/providers.md)。

## 新对话在哪里

| 操作 | 实际行为 |
| --- | --- |
| 手机点「新对话」 | 清空该服务当前上下文，等第一条消息到来再创建会话 |
| 电脑点「手机会话」 | 查看声桥管理的当前对话、进度、状态与会话尾号。Codex 使用临时线程，DeepSeek 使用独立的 ACP 会话。原生桌面客户端不会自动打开窗口 |
| 电脑点「桌面任务」 | 自选一个现有的 Codex 或 DeepSeek 日志，手机在「电脑输入」页跟随最近输出。回复经剪贴板粘贴，仍需在原程序提交与审批 |

同一服务同时处理一个任务。不同服务的草稿和上下文独立。收到声桥发起的任务的交互请求时，手机前台会振动并展示问题或授权卡。普通文字追问直接继续对话。保持应用在前台以接收进度，后台没有推送。停止任务、关闭窗口、换项目或重新配对可能清除上下文，已经写入项目的文件会保留。

## 使用边界

- 「选择项目」会设置编程助手的工作目录。仅选择信任的程序和项目。Codex 请求工作区写权限，其他 ACP 程序按其自身权限和规则运行。
- 单段录音最长 45 秒。按住后上滑可取消。音频在电脑本地转写。相机每次发送一张确认过的照片，未实现连续视频流。相机或麦克风不可用时可使用相册和文字。
- 已验证 Android 5.0 与 11 模拟器安装和界面，厂商系统、摄像头、录音硬件及第三方模型服务需要在对应设备上验证。无法安装安卓 APK 的系统不适用。
- 电脑端使用 TCP 17661 提供 APK 下载，TCP 17662 提供 HTTPS 配对和数据通信。请勿向公网开放。详见 [数据与安全说明](SECURITY.md)。

## 从源码构建

需要 JDK 17 或 21、Python 3.11、Android SDK Platform 35 和 Build Tools 35.0.0。在项目根目录运行下列 PowerShell 命令。

```powershell
py -3.11 android/build.py "$env:ANDROID_HOME"
.\setup.cmd
```

脚本下载并校验 ZXing，生成 APK 和本地签名。构建目录默认为 `android/build`。妥善保管自己的签名密钥及密码，重建时复用这个目录。不同密钥签名的 APK 无法互相覆盖。切勿将构建目录上传到仓库。

安装依赖后运行本地测试。测试不需要模型密钥，也不会调用收费模型。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 许可证

Copyright © 2026 VibeLink contributors

本项目按 [GNU GPL 第 3 版](LICENSE) 发布，SPDX 标识为 `GPL-3.0-only`。本软件不提供任何担保。发布包内包含相应版本的完整项目源码和构建脚本。

## 致谢

- 扫码使用 [ZXing Core](https://github.com/zxing/zxing)，二维码生成使用 [python-qrcode](https://github.com/lincolnloop/python-qrcode)。
- 本机转写使用 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 与 [SenseVoice 量化模型](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17)。模型权重单独下载，遵循原项目的许可。
- 电脑端还使用 aiohttp、cryptography、Pillow、NumPy、pywin32、psutil 和 python-zstandard。项目代码的许可见 [LICENSE](LICENSE)。第三方依赖、模型和外部服务分别适用各自的条款。
