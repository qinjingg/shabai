; 拾白 电商批量抠图 —— 安装包脚本（Inno Setup 6）
; 版本号不在这里写：由 tools\bump.py 生成 安装包\版本.inc，真源是 Shibai\version.py
#include "版本.inc"

#define AppName "拾白 电商批量抠图"

[Setup]
; AppId 是升级识别的唯一身份，定版后永不修改，改了就会装出两个软件
AppId={{7C1F3A2E-5B64-4A0D-9E3F-2B8C6D4A1F70}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher=视觉部
AppPublisherURL=
DefaultDirName={localappdata}\Programs\Shibai
DisableDirPage=no
DefaultGroupName=拾白
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=.
OutputBaseFilename=拾白-{#AppVer}-安装包
SetupIconFile=拾白.ico
UninstallDisplayIcon={app}\拾白.ico
UninstallDisplayName={#AppName}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DiskSpanning=no
; 覆盖升级：自动关掉还开着的拾白；装完由更新器的小助手重新打开，所以不设 RestartApplications
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
VersionInfoVersion={#AppVer4}
VersionInfoCompany=视觉部
VersionInfoDescription=拾白 电商批量抠图 安装程序
VersionInfoProductName=拾白

[Languages]
Name: "zh"; MessagesFile: "C:\Users\Administrator\InnoSetup6\Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[Files]
Source: "..\Shibai\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__\*,.jit\*,*.pyc"

[Icons]
Name: "{group}\拾白"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-X utf8 ""{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\拾白.ico"; Comment: "电商批量抠图"
Name: "{group}\拾白（带日志窗口）"; Filename: "{app}\Start.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\拾白.ico"; Comment: "出问题时用这个启动，能看到提示"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.txt"
Name: "{group}\卸载 拾白"; Filename: "{uninstallexe}"
Name: "{autodesktop}\拾白"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-X utf8 ""{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\拾白.ico"; Tasks: desktopicon

[Run]
; 交互安装走这里；静默升级（/SILENT）由更新的小助手负责重新打开，所以带 skipifsilent
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-X utf8 ""{app}\app.py"""; WorkingDir: "{app}"; Description: "立即启动 拾白"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\.jit"
Type: dirifempty; Name: "{app}"

; 注意：授权、试用记录、输出目录偏好都在 %LOCALAPPDATA%\Shibai，卸载与覆盖升级都不动，
; 客户升级后不需要重新激活。真要彻底重置才手动删那个目录。
