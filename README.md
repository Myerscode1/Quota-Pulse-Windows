# StellaQuota

**Designed and developed by [Myerscode1](https://github.com/Myerscode1)** · Windows x64 · v1.0.3

![白龙娘与额度悬浮窗](docs/windows-ui/companion.png)

**StellaQuota 是一款带白龙桌宠的 AI 用量助手，原名 Quota Pulse。** 目前支持 Windows 上的 Codex。

悬停即可看剩余额度和重置时间，打开托盘能看详细用量。任务需要你回答时，白龙会抬头看向星轨问号。

[**下载 Windows x64 安装包**](https://github.com/Myerscode1/StellaQuota/releases/download/v1.0.3/StellaQuota-1.0.3-Windows-x64-Setup.exe) · [SHA-256](https://github.com/Myerscode1/StellaQuota/releases/download/v1.0.3/StellaQuota-1.0.3-Windows-x64-Setup.exe.sha256) · [版本记录](https://github.com/Myerscode1/StellaQuota/releases)

目前只读取 Codex 返回的账号额度与本机活动。Claude、Gemini 和 DeepSeek 是后续考虑接入的服务，本版暂不支持。

## 使用与分享

**个人非商业使用和分享免费。商用或企业统一部署须事先取得 [Myerscode1](https://github.com/Myerscode1) 的书面授权。**

你可以在工作电脑上查看自己的额度。可以免费分享官方链接或原版安装包，也可以学习、修改和免费分享自有代码。请保留署名和许可，修改版须注明改动。美术、品牌与第三方组件单独适用各自的使用条件。

[代码许可](LICENSE) · [美术与品牌](ARTWORK.md) · [数据与隐私](PRIVACY.md) · [第三方声明](NOTICE.txt)

## 安装与使用

从 Quota Pulse 升级时，先退出旧版，再用原安装目录覆盖安装即可。已有设置、额度记录和桌宠位置会保留。

1. 安装并登录自己的 Codex 桌面客户端，确保本机可用 `codex.exe`。需要 Windows 10/11 x64、Windows PowerShell、.NET Framework 和 Microsoft Edge WebView2 Runtime。
2. 请从本仓库下载并核对 SHA-256。安装包未做 Windows 数字签名，系统可能提示未知发布者。升级前请先退出旧版。软件安装到当前用户目录，自带 Python。
3. 从开始菜单打开 StellaQuota。单击托盘图标打开快捷面板，选择「详细分析」查看用量。设置页末尾显示作者及版本。

账号额度和 Token 来自 Codex 返回的当前账号统计。任务、消息、插件调用和热力图只覆盖本机记录，可用时长由本机额度历史估算。任务监控暂停时，账号额度仍可单独刷新。点击快捷面板的任务状态进入任务中心，可查看原因并重新检测。面板也会每 4 秒自动检测一次。

程序根据实际返回的额度窗口显示 5 小时和周额度。用量趋势和提醒按本机数据计算，官方读数与本机统计分开展示。无需提供密码、密钥或聊天内容给作者。

## 界面

![用量分析、预算指针与本机使用热力图](docs/windows-ui/analytics-dark.png)

[查看浅色版和快捷面板](docs/windows-ui/README.md)。示例采用模拟数据。重置卡到期时间仅采用客户端返回的明细。如只有次数，将显示“暂无到期时间”。

## 上下文提醒与桌宠

- 白龙悬停时只显示临近压缩的对话数量和最紧急对话的剩余百分比。快捷面板可查看对话名称、Token 用量和容量，任务中心可展开查看本机近期对话。
- 默认在距离预计压缩点约 20K Token 时提醒。设置中可选 10K、20K、30K 或关闭提醒。上下文余量和压缩点均为本机估算，实际压缩可能提前或推迟。点击右下角提醒卡可打开对应的 Codex 对话。自绘卡片不进入 Windows 通知中心。
- 未答的问题在当前轮次内持续提醒。如果已关闭 Codex 问题卡，右键白龙选择「忽略本次提醒」即可收起该条问号。此操作仅在本次运行中生效，不会代答、批准请求或隐藏下一条问题。
- 右键白龙选择「隐藏桌宠」后，托盘、监控和通知继续工作。右键托盘选择「显示桌宠」或在设置中重新打开。显示偏好会保留到下次启动。

## 数据与退出

程序使用当前账号的 Codex 客户端、任务状态和本地活动记录。设置、临时读数和额度历史保存在当前用户的 `%LOCALAPPDATA%\CodexMeter`。右键白龙或托盘即可退出。卸载前先退出程序。在 Windows 已安装的应用中选择 StellaQuota 卸载。卸载保留用户数据。

## 开发与验证

- 源码运行使用 Windows x64 Python 3.14，含 Tk。执行 `start.cmd`。默认解释器位于 `%USERPROFILE%\AppData\Local\Programs\Python\Python314`。
- 在项目根目录执行 `python -B -m unittest discover -q`。图像与集成测试需要 Windows 和对应的运行素材。
- 仓库包含运行图集、前端成品和打包脚本。修改前端时进入 `type_b/workspace_ui`，运行 `npm ci --ignore-scripts` 和 `npm run build`。
- [安装包构建说明](packaging/README.md) · [Plus 测试清单](packaging/Plus-test.txt) · [作者与第三方声明](NOTICE.txt)

## 项目署名

产品设计、开发与维护由 **Myerscode1** 负责。白龙娘角色原设计为 [ZipZipPipe](https://space.bilibili.com/4168597)，本项目参考[作者作品](https://www.bilibili.com/video/BV1bARXBYEZz/)进行 AI 辅助改绘与动画制作。第三方组件和运行库保留各自署名与许可。本项目独立维护，与 OpenAI 无隶属关系。
