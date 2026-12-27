[Setup]
AppId={{8CB6949F-092B-4EF9-AA64-371EB22CB4F9}
AppName=StellaQuota
AppVersion=1.0.3
AppPublisher=Myerscode1
AppPublisherURL=https://github.com/Myerscode1
AppCopyright=Copyright (c) 2026 Myerscode1
VersionInfoVersion=1.0.3.0
VersionInfoDescription=StellaQuota Desktop Companion Setup
VersionInfoCompany=Myerscode1
DefaultDirName={localappdata}\Programs\StellaQuota
DefaultGroupName=StellaQuota
UsePreviousGroup=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
DisableWelcomePage=no
AllowNoIcons=yes
WizardStyle=modern
OutputDir=..\dist
OutputBaseFilename=StellaQuota-1.0.3-Windows-x64-Setup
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
zh.WelcomeLabel2=开发 Myerscode1 · 角色原设计 ZipZipPipe%n%n个人非商业代码许可，商用须书面授权。美术和品牌另计。安装目录提供 LICENSE、ARTWORK.md、NOTICE.txt 和 PRIVACY.md。%n%n程序读取本机 Codex 登录状态、用量与会话记录。标题可能显示在提醒中。请先退出正在运行的 StellaQuota。
en.WelcomeLabel2=Myerscode1 · Character design by ZipZipPipe%n%nPersonal noncommercial code license. Commercial use requires written permission. Artwork is separate. See LICENSE, ARTWORK.md, NOTICE.txt and PRIVACY.md in the app folder.%n%nReads local Codex login, usage and activity records. Alerts may show chat titles. Exit StellaQuota first.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\.build\payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "QuotaPulse.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\StellaQuota"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\type_b\pet.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\QuotaPulse.ico"; AppUserModelID: "Myerscode1.QuotaPulse"
Name: "{group}\{cm:UninstallProgram,StellaQuota}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\StellaQuota"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\type_b\pet.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\QuotaPulse.ico"; AppUserModelID: "Myerscode1.QuotaPulse"; Tasks: desktopicon

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-B ""{app}\type_b\pet.pyw"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,StellaQuota}"; Flags: postinstall nowait skipifsilent

[Code]
// Only retire links whose targets belong to the installation being upgraded.
procedure RetireShortcut(const Link, Target: String);
var
  Shell, Shortcut: Variant;
  Destination: String;
begin
  if not FileExists(Link) then Exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Shortcut := Shell.CreateShortcut(Link);
    Destination := Shortcut.TargetPath;
    if CompareText(Destination, Target) = 0 then
      if not DeleteFile(Link) then Log('Could not retire old shortcut: ' + Link);
  except
    Log('Leaving unreadable shortcut untouched: ' + Link);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Folder, Runner: String;
begin
  if CurStep <> ssPostInstall then Exit;
  Folder := ExpandConstant('{userprograms}\Quota Pulse');
  Runner := ExpandConstant('{app}\runtime\pythonw.exe');
  RetireShortcut(ExpandConstant('{userdesktop}\Quota Pulse.lnk'), Runner);
  RetireShortcut(Folder + '\Quota Pulse.lnk', Runner);
  RetireShortcut(Folder + '\' + ExpandConstant('{cm:UninstallProgram,Quota Pulse}') + '.lnk',
                 ExpandConstant('{uninstallexe}'));

end;
