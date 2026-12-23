# 配置 AI 和编程助手

电脑端点 **管理 AI**。每个服务的名称就是手机上的标签名。保存后已连接的手机会自动刷新，无需重新打包 APK。内置 Codex 和 DeepSeek 外，可添加十个自定义服务。勾选图片前请检查模型及接口是否支持图片输入。

## 使用本地或云端聊天接口

在「管理 AI」选择预设，填写显示名称、模型 ID、接口根地址和密钥环境变量名。声桥会在地址末尾拼接 `/chat/completions`。只能用 HTTPS 或本机回环 HTTP 地址，不跟随重定向。

| 预设 | 默认根地址 | 设置方法 |
| --- | --- | --- |
| [Ollama](https://docs.ollama.com/api/openai-compatibility) | `http://127.0.0.1:11434/v1` | 启动本机服务。填写已下载的模型名，默认不需要密钥 |
| [LM Studio](https://lmstudio.ai/docs/developer/openai-compat) | `http://127.0.0.1:1234/v1` | 开启本机服务并加载模型，填写实际模型标识 |
| [Gemini](https://ai.google.dev/gemini-api/docs/openai) | `https://generativelanguage.googleapis.com/v1beta/openai` | 使用 `GEMINI_API_KEY` |
| [Claude](https://platform.claude.com/docs/en/api/openai-sdk) | `https://api.anthropic.com/v1` | 使用 `ANTHROPIC_API_KEY` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 使用 `DASHSCOPE_API_KEY`，按地域修改地址 |
| OpenAI | `https://api.openai.com/v1` | 使用 `OPENAI_API_KEY`，与 Codex 独立 |

在 Windows 的用户环境变量中添加对应变量并重新启动声桥。字段中只填变量名，避免把真实密钥粘贴到界面或仓库。如果使用自建接口，请核对目标域名及密钥用途。各服务是否可用取决于账户、访问区域、配额和模型能力。

接口支持标准文本流及返回完整 JSON 的响应。每个服务保留最近八轮文本上下文，图片只在发送当轮提交。点击「新对话」可清空。通用聊天接口不会读取项目目录或执行本地工具。

## 使用其他 ACP 助手

选择「本地 ACP 程序」。通过「浏览」选择已安装的可信 Windows 可执行程序，按其说明填写 JSON 参数数组。程序需要通过标准输入输出支持 [ACP v1](https://agentclientprotocol.com/protocol/v1/initialization)。如果程序要求子命令 `acp`，参数填 `["acp"]`，无需参数则填 `[]`。脚本入口可将对应解释器选为程序并以参数传入脚本绝对路径。

- 手机不能新建命令、指定项目路径或改变服务地址。服务只能在电脑端添加。
- 首次发送会执行初始化、创建会话、提交任务。声桥接收消息、工具状态、计划和单次权限请求。未实现客户端文件读写、终端托管或交互式登录，使用前请在电脑完成鉴权。
- 自定义 ACP 若未声明图片能力，会阻止本次带图发送。内置 DeepSeek 会先在手机询问是否允许使用 Codex 转述图片，仅在你确认且 DeepSeek 未声明图片能力时转交。

## 数据位置

服务配置位于 `%LOCALAPPDATA%\VibeLink\providers.json`，包含接口地址、环境变量名、本地程序路径和参数，保持私有。配对信息与本机证书保存在同一目录。更新或移除某个服务会清空它的上下文，其他服务不受影响。默认工作目录为 `%LOCALAPPDATA%\VibeLink\Projects`。
