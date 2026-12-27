# Windows x64 用户安装包

作者为 Myerscode1。请在干净的 Windows 源码目录使用原版 CPython 3.14.8 x64（含 Tcl/Tk 9）和 Inno Setup 6.7.4，与 [NOTICE.txt](../NOTICE.txt) 中核对的运行库一致。升级运行库时请同步复查其许可。前端和 WebView2 宿主随源码提供。重新构建宿主可用 `type_b/dashboard/build.ps1 -Sdk <解压的 Microsoft.Web.WebView2 1.0.4402.50 目录>`，脚本校验两个 DLL 的签名和哈希。

分发前须核实[美术与品牌](../ARTWORK.md)所列素材权利，并检查 [LICENSE](../LICENSE)、[PRIVACY.md](../PRIVACY.md)、[NOTICE.txt](../NOTICE.txt) 和第三方原始许可均已随包。请勿从开发仓历史、旧 Release 或本机归档直接生成公开版本。

1. 将 [Inno Setup 简体中文消息](https://raw.githubusercontent.com/jrsoftware/issrc/is-6_7_4/Files/Languages/Unofficial/ChineseSimplified.isl) 以 UTF-8 带 BOM 保存到 `.build/tools/ChineseSimplified.isl`。当前核对版本的 SHA-256 为 `b0fec1cc6a5b5c4a89a923a7f1dec87fe67fa499b0fc8f8f9712d2a550b105b2`。
2. 用 `python -B packaging/stage.py` 生成 `.build/payload`。脚本只写新目录以防混入上次的文件。
3. 运行 `ISCC.exe packaging\QuotaPulse.iss`。在 `dist` 中生成当前用户安装包。使用 `Get-FileHash -Algorithm SHA256` 计算校验值。
4. 在无旧实例的测试环境安装。按 [Plus 测试清单](Plus-test.txt) 复核，并从 Windows 设置卸载。

默认安装路径为 `%LOCALAPPDATA%\Programs\StellaQuota`。运行库与本机 Python 环境隔离。工具链、个人配置和历史审片包仅保存在开发机。

升级时沿用 Quota Pulse 的安装 ID、已有安装目录和任务栏标识。安装包沿用原图标文件名。为保留用户数据，缓存键及 CodexMeter 目录保持不变。
