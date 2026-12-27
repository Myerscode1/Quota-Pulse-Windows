[Setup]
AppId={{8CB6949F-092B-4EF9-AA64-371EB22CB4F9}
AppName=Quota Pulse
AppVersion=1.0.2-r5
AppPublisher=Myerscode1
AppPublisherURL=https://github.com/Myerscode1
AppCopyright=Copyright (c) 2026 Myerscode1
VersionInfoVersion=1.0.2.5
VersionInfoDescription=Quota Pulse Desktop Companion Setup
VersionInfoCompany=Myerscode1
DefaultDirName={localappdata}\Programs\Quota Pulse
DefaultGroupName=Quota Pulse
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
DisableWelcomePage=no
AllowNoIcons=yes
WizardStyle=modern
OutputDir=..\dist
OutputBaseFilename=Quota-Pulse-1.0.2-r5-Windows-x64-Setup
SetupIconFile=QuotaPulse.ico
UninstallDisplayIcon={app}\QuotaPulse.ico
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=no
RestartApplications=no
ChangesAssociations=no
SetupLogging=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "zh"; MessagesFile: "..\.build\tools\ChineseSimplified.isl"

[Messages]
zh.WelcomeLabel2=开发 Myerscode1 · 角色原设计 ZipZipPipe%n%n个人非商业代码许可，商用须书面授权。美术和品牌另计。安装目录提供 LICENSE、ARTWORK.md、NOTICE.txt 和 PRIVACY.md。%n%n程序读取本机 Codex 登录状态、用量与会话记录。标题可能显示在提醒中。请先退出正在运行的 Quota Pulse。
en.WelcomeLabel2=Myerscode1 · Character design by ZipZipPipe%n%nPersonal noncommercial code license. Commercial use requires written permission. Artwork is separate. See LICENSE, ARTWORK.md, NOTICE.txt and PRIVACY.md in the app folder.%n%nReads local Codex login, usage and activity records. Alerts may show chat titles. Exit Quota Pulse first.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\.build\payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "QuotaPulse.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Quota Pulse"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\type_b\pet.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\QuotaPulse.ico"; AppUserModelID: "Myerscode1.QuotaPulse"
Name: "{group}\{cm:UninstallProgram,Quota Pulse}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Quota Pulse"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\type_b\pet.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\QuotaPulse.ico"; AppUserModelID: "Myerscode1.QuotaPulse"; Tasks: desktopicon

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\type_b\pet.pyw"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,Quota Pulse}"; Flags: postinstall nowait skipifsilent
