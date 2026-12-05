; Inno Setup – tạo ToolBid_Setup.exe từ thư mục dist\ToolBid do PyInstaller sinh ra
#define AppVer GetEnv("TOOLBID_VERSION")
#if AppVer == ""
  #define AppVer "1.0.0"
#endif

[Setup]
AppName=Tool Bid
AppVersion={#AppVer}
AppPublisher=Tool Bid
DefaultDirName={localappdata}\Programs\ToolBid
DefaultGroupName=Tool Bid
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ToolBid_Setup_{#AppVer}
SetupIconFile=..\app\toolbid.ico
UninstallDisplayIcon={app}\ToolBid.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng ngoài màn hình"; GroupDescription: "Lối tắt:"

[Files]
Source: "..\dist\ToolBid\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Tool Bid"; Filename: "{app}\ToolBid.exe"
Name: "{group}\Tool Bid - chạy thử (trang giả lập)"; Filename: "{app}\ToolBid.exe"; Parameters: "--chay-thu"
Name: "{group}\Gỡ bỏ Tool Bid"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Tool Bid"; Filename: "{app}\ToolBid.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ToolBid.exe"; Description: "Mở Tool Bid"; Flags: nowait postinstall skipifsilent
