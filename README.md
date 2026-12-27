# 声桥 · VibeLink

**真正的轮椅 在床上也能指挥电脑干活**

躺在床上看视频，想把音量调低一点？打开手机上的 SayHand，按住说一句「帮我把音量调低」，松手确认，电脑就会尝试照做。

[下载 Windows + 安卓完整包](https://github.com/Chemcrin/VibeLink/releases/download/v1.3.0/VibeLink-1.3.0-windows-android.zip) · [单独下载 APK](https://github.com/Chemcrin/VibeLink/releases/download/v1.3.0/VibeLink.apk) · [详细指南](docs/guide.md)

## 还能做什么

- **语音打字**　点好电脑输入框，在手机上按住说话。录音在电脑本机转成文字。
- **和 AI 对话**　给 Codex、DeepSeek 发消息，看进度、回答追问，拍张照片也能接着聊。
- **传文件和画面**　把照片、视频和文件传到电脑，也能让电脑实时查看手机相机画面。

![安卓模拟器中的问题选项、任务进度和文件菜单](docs/preview.png)

*上图为 1.2 版手机界面。1.3 版新增了第四个标签 SayHand。*

## 三步连上电脑

1. 在 Windows x64 电脑上安装 [Python 3.11](https://www.python.org/downloads/release/python-3119/)，保留默认的启动器和 Tk。解压完整包，双击 `setup.cmd`。首次联网安装需要下载约 240 MB 的语音模型，以后双击 `start.cmd`。
2. 手机和电脑连同一个家庭 Wi-Fi。用手机浏览器扫电脑左侧二维码安装声桥，再用声桥扫右侧二维码配对。
3. 手机选「电脑输入」就能语音打字。想直接操作桌面，再按下面的步骤启用 SayHand。

## 让 SayHand 操作电脑

1. 电脑端点 **部署 SayHand**，声桥会自动下载、校验并安装。点 **配置**，按引导连接模型账号，选择按键说话，再从系统托盘退出独立运行的 SayHand。
2. 在声桥电脑端点 **允许控制**。手机选第四个标签 **SayHand**，按住说话或打字，核对第一条指令后点 **执行**。
3. 在手机上看回复和操作进度。想中止就点 **停止执行**，想撤销授权就在电脑点 **关闭控制**。

手机和电脑通过局域网直连，无需中继服务器。SayHand 会将电脑截图和指令发给你选择的模型服务商，可能产生费用。请保持手机应用在前台，重要操作看清再确认。

[模型配置](docs/providers.md) · [隐私与安全](SECURITY.md) · [开源许可](LICENSE)

## 特别鸣谢

感谢 [Lenfaa](https://github.com/Lenfaa) 和 [SayHand](https://github.com/Lenfaa/sayhand) 项目。SayHand 是一款非常出色的 Computer Use 工具。我们尤其喜欢它在点击前再次核对画面、在人接手时暂停操作的设计。这些细节让语音和键鼠之间的切换更自然，也让声桥有机会把这份体验带到手机上。
