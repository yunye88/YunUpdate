; 雲更新 安装包脚本
; 编译：ISCC.exe installer.iss

#define AppName "雲更新"
#define AppVer "2.0.0"
#define AppExe "YunUpdate.exe"
#define SrcDir "dist\YunUpdate"

[Setup]
AppId={{9C4E7B21-6A3D-4F58-8E92-3B71D5A0C64F}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher={#AppName}
AppComments=开源软件目录浏览与一键更新（GetFoss 目录 + GitHub Release + winget/Windows 更新）
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
AppPublisherURL=https://github.com/yunye88/YunUpdate
AppSupportURL=https://github.com/yunye88/YunUpdate/issues
AppUpdatesURL=https://github.com/yunye88/YunUpdate/releases
DisableProgramGroupPage=yes
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=dist
OutputBaseFilename=YunUpdate-{#AppVer}-setup
SetupIconFile=assets\app.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
PrivilegesRequired=lowest
MinVersion=10.0
CloseApplications=no
RestartApplications=no
AllowNoIcons=yes

[Languages]
Name: "cn"; MessagesFile: "installer-lang\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "立即运行 {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 目录缓存与图标缓存都在 data 下，卸载时一并清掉
Type: filesandordirs; Name: "{app}\data"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  { 旧实例占着 exe 会导致覆盖失败，先结束掉 }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}',
       '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;