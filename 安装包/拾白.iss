; 拾白 电商批量抠图 1.5 —— 安装包脚本（Inno Setup 6）
#define AppName "拾白 电商批量抠图"
#define AppVer "1.5"

[Setup]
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
OutputBaseFilename=拾白-1.5-安装包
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
VersionInfoVersion=1.5.0.0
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
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-X utf8 ""{app}\app.py"""; WorkingDir: "{app}"; Description: "立即启动 拾白"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\.jit"
Type: dirifempty; Name: "{app}"
