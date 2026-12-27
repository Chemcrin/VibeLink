# 声桥社区版 · VibeLink + SayHand

用 Android 手机给 Windows 电脑输入文字、查看屏幕、收发文件，也可以连接 AI 助手。社区版基于 [Chemcrin/VibeLink](https://github.com/Chemcrin/VibeLink)，加入了自托管中继、SayHand、看屏、任务提醒和配对后更新。

## 快速开始

1. 从[社区版 1.5.0 发布页](https://github.com/tanlicai/VibeLink-SayHand-Community/releases/tag/v1.5.0)下载文件名以 `windows-android.zip` 结尾的压缩包，解压到可写目录。里面包含电脑端、手机 APK 和源码。GitHub 自动生成的 Source code 压缩包需要另行构建 APK。
2. 在 Windows x64 上安装 Python 3.11，保留 Python 启动器和 Tk。双击 `setup.cmd`。首次安装会创建本地虚拟环境，下载依赖和约 240 MB 的语音模型并校验文件。模型下载慢时可以在终端运行 `.\setup.cmd --mirror`。
3. 手机和电脑连到同一可信 Wi-Fi。安装 `VibeLink.apk`，或使用手机浏览器扫面板左侧的下载码。Android 端最低 API 21。打开「声桥社区版」扫右侧配对码。也可在电脑上复制一次性配对串，用手机粘贴连接。
4. 下次双击 `start.cmd`。电脑一次配对一台设备，面板的「重新配对」会撤销旧授权。切换局域网和外网模式时需重新配对。

局域网输入、看屏和文件传输可独立使用。电脑端需要能使用私有 IPv4 地址的网络适配器。社区版与其他声桥版本使用相同端口，同一台电脑请一次运行一个面板。

## 手机使用

- **电脑输入**　先在电脑点好目标输入框。普通模式只粘贴文字。在支持回车发送的 AI 客户端中，打开「AI 直发」可以粘贴并按回车。切换焦点前先核对目标。
- **看电脑**　支持双指缩放、切屏、光标高亮、跟随 SayHand、三档画质和省流量。触摸只调整手机显示。支持画中画的设备可点「小窗」。在电脑端取消勾选「允许手机看屏」可以停止分享。
- **文件**　从手机选择文件传到电脑，或在电脑点「发到手机」，再在手机选择「接收电脑文件」。电脑可随时取消分享。手机相机预览由电脑面板的「手机画面」查看。
- **设置与历史**　从「已连接」进入。可管理快捷指令和本机历史、开启结果朗读和任务通知。后台提醒每次最多一小时，可从通知栏停止。朗读依赖系统中文语音引擎。
- **更新**　手机连接电脑后会核对 APK，下载新版并请求系统安装确认。更新时请把配套的电脑端和 APK 一起更新。社区版使用独立包名和签名。
- **登录启动**　电脑勾选「登录时启动声桥」，下次登录 Windows 时会按勾选时的模式启动。

## 可选的 SayHand 和 AI 服务

单独安装支持 `run --start --execute` 和标准输入的 Windows 版 SayHand。将 Windows 用户环境变量 `SAYHAND_HOME` 指向包含 `sayhand.exe`、`settings.toml` 和自有密钥配置的目录。默认目录为 `%USERPROFILE%\SayHand`。配置好按键转写模式并退出单独运行的 SayHand，然后重启声桥。此集成按 SayHand 0.1.0 的日志格式读取进度。

选择手机上的「SayHand」标签发送任务，或在看屏页点「启用语音」。按住说话、唤醒词、连续对话三种方式均可用。默认唤醒词为「小声桥」。免按模式仅在看屏页前台监听，切到后台或小窗即停止。SayHand 会操作鼠标和键盘。人工接管后点「继续」恢复，双按 Esc 可中止任务。

其他 AI 服务的配置方法见 [模型配置](docs/providers.md)。请在自己的电脑配置所需账号和密钥。

## 可选的自托管外网模式

每台电脑使用一个独立中继实例。手机和电脑均需信任该服务器，使用前请阅读 [数据说明](SECURITY.md)。

1. 在自己的服务器上用 Python 3.11 运行 `relay/server.py`。通过 `python -c "import secrets; print(secrets.token_urlsafe(32))"` 在本地生成随机值，作为服务器与电脑端共同的环境变量 `VIBELINK_TOKEN`。请通过部署平台的密钥设置保存它。
2. 中继监听 `PORT` 指定的端口，默认 3000。仅让反向代理访问该端口。用自己控制的 HTTPS 域名代理到中继根路径，保留 `X-VL-Control`、`X-VL-Auth` 和 `X-VL-Content-Type` 请求头。代理超时建议至少 65 秒，允许单次请求最多 16 MiB。中继请求队列位于进程内，使用单进程、单实例。
3. 在 Windows 用户环境变量中设置相同的 `VIBELINK_TOKEN`，将 `VIBELINK_RELAY_HOST` 设为中继域名，例如 `relay.example.org`，可带端口，省略协议和路径。关闭旧面板，从新启动的终端运行 `start_remote.cmd`。
4. 在手机上重新配对。外网模式下由电脑主动连接中继。手机上传受中继单次请求上限约束。电脑向手机回传采用分块传输。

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
