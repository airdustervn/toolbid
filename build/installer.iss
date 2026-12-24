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
CloseApplications=force
RestartApplications=no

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

[Code]
// Tool Bid vẫn chạy ngầm sau khi đóng cửa sổ giao diện, kèm node.exe của Playwright (Windows hiện tên
// "Node.js JavaScript Runtime"). Hai tiến trình này khóa file nên phải đóng trước khi chép đè hoặc gỡ bỏ.
// Chỉ đụng tới tiến trình nằm trong thư mục cài Tool Bid, không đụng Node.js khác trên máy.
function TienTrinhToolBid(const Ten: String; Dong: Boolean): Integer;
var
  Wmi, Ds, Tt, V: Variant;
  I: Integer;
  Goc, DuongDan: String;
begin
  Result := 0;
  Goc := Lowercase(AddBackslash(ExpandConstant('{app}')));
  try
    Wmi := CreateOleObject('WbemScripting.SWbemLocator');
    Wmi := Wmi.ConnectServer('.', 'root\CIMV2');
    Ds := Wmi.ExecQuery('SELECT * FROM Win32_Process WHERE Name = "' + Ten + '"');
    for I := 0 to Ds.Count - 1 do
    begin
      Tt := Ds.ItemIndex(I);
      V := Tt.ExecutablePath;
      if VarIsNull(V) then
        DuongDan := ''
      else
        DuongDan := V;
      if Pos(Goc, Lowercase(DuongDan)) = 1 then
      begin
        Result := Result + 1;
        if Dong then
          Tt.Terminate();
      end;
    end;
  except
    Log('Khong kiem tra duoc tien trinh ' + Ten + ': ' + GetExceptionMessage);
  end;
end;

function DongToolBid(): Boolean;
var
  I: Integer;
begin
  Result := True;
  if TienTrinhToolBid('ToolBid.exe', False) > 0 then
    if SuppressibleMsgBox('Tool Bid đang chạy và cần đóng lại để tiếp tục.' + #13#10#13#10 +
        'Nếu bot đang chạy trong một phiên chào giá, bot sẽ DỪNG. Đóng Tool Bid bây giờ?',
        mbConfirmation, MB_YESNO, IDYES) <> IDYES then
    begin
      Result := False;
      Exit;
    end;
  for I := 1 to 20 do
  begin
    if TienTrinhToolBid('ToolBid.exe', True) + TienTrinhToolBid('node.exe', True) = 0 then
      Exit;
    Sleep(500);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not DongToolBid() then
    Result := 'Tool Bid vẫn đang chạy. Hãy chạy lại bộ cài khi không còn phiên chào giá nào.';
end;

function InitializeUninstall(): Boolean;
begin
  Result := DongToolBid();
end;
