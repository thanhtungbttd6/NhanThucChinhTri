; Tạo bộ cài gửi khách. Chạy qua dong-goi.bat, không cần mở tệp này bằng tay.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppName "Phần mềm kiểm tra nhận thức chính trị"
#define ExeName "KiemTraNhanThuc"

[Setup]
AppId={{6E0B8C6A-3E0C-4C0B-9B53-0D6C3B7E5A21}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\{#ExeName}
DisableProgramGroupPage=yes
; Cài cho người dùng đang đăng nhập nên không cần quyền quản trị.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=dist
OutputBaseFilename=CaiDat-{#ExeName}-{#AppVersion}
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\{#ExeName}.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "vi"; MessagesFile: "tools\inno\Vietnamese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Bản mới thay hẳn bản cũ. Dữ liệu của người dùng nằm ở thư mục khác, không bị đụng tới.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\{#ExeName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#ExeName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
