; Unicode Inno Setup 6. Supply /DDistDir=... /DOutputDir=... [/DChineseFile=...].
#define AppTitle "Inkwing · 墨翎"
#define AppVersion "1.3.5"
#define AppExe "CrowOverlay.exe"

#ifdef ChineseFile
  #if FileExists(ChineseFile)
    #define UseChinese
  #endif
#endif

#ifdef TraditionalFile
  #if FileExists(TraditionalFile)
    #define UseTraditional
  #endif
#endif

[Setup]
AppId={{FB5324CE-9B64-4B27-AE5C-25BD4FAF4968}
AppName={#AppTitle}
AppVersion={#AppVersion}
AppPublisher=Gary-KU
AppPublisherURL=https://github.com/Gary-KU/Inkwing
VersionInfoVersion={#AppVersion}.0
VersionInfoDescription={#AppTitle}
DefaultDirName={localappdata}\Programs\Inkwing
DefaultGroupName={#AppTitle}
UsePreviousGroup=no
PrivilegesRequired=lowest
#if VER >= EncodeVer(6, 3, 0)
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#else
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
#endif
WizardStyle=modern
WizardImageFile=wizard.bmp
WizardSmallImageFile=mark.bmp
DisableWelcomePage=no
DisableDirPage=no
AllowNetworkDrive=no
AllowRootDirectory=no
UsePreviousAppDir=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
SetupIconFile=crow.ico
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=no
RestartApplications=no
Compression=lzma2
SolidCompression=yes
OutputDir={#OutputDir}
OutputBaseFilename=Inkwing-Setup-{#AppVersion}-x64

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
#ifdef UseChinese
Name: "zhcn"; MessagesFile: "{#ChineseFile}"
#endif

#ifdef UseTraditional
Name: "zhtw"; MessagesFile: "{#TraditionalFile}"
#endif
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"

[CustomMessages]
english.Translate=Inkwing - Translate
english.ReadCode=Inkwing - Code Reader
english.Launch=Start Inkwing
english.FolderHint=Choose a folder for Inkwing. Keep the current location to update in place, or select Browse to change it.
english.EmptyFolder=Choose an empty, writable local folder for Inkwing. Avoid drive roots and folders inside the previous installation.
english.PackFirst=Uninstall the English–Chinese offline pack in Windows Settings before changing drives or folders. After installing Inkwing, reinstall the pack. Keep the current folder to update both in place.
english.UpgradeFolder=To change folders, run setup interactively or uninstall Inkwing first. No files have been moved.
english.ConfirmMove=Change the installation folder?%n%nFrom   %1%nTo       %2%n%nSetup will uninstall the old copy first, then install Inkwing in the new folder. Your preferences will be kept. If installation fails, run setup again.
english.RemoveFailed=Setup could not safely remove the old copy. Check Installed apps in Windows Settings before retrying.
english.Running=Inkwing or Crow Overlay is running. Exit translation and close the code reader before upgrading.%n%nSetup will not close your windows.
#ifdef UseChinese
zhcn.Translate=墨翎翻译
zhcn.ReadCode=墨翎代码解读
zhcn.Launch=启动墨翎翻译
zhcn.FolderHint=选择墨翎的安装位置。保留当前目录可原地升级，点击「浏览」可以更换目录。
zhcn.EmptyFolder=请为墨翎选择一个空的、可写的本地文件夹。不能选择磁盘根目录或旧安装目录下的子文件夹。
zhcn.PackFirst=更换目录前，请先在 Windows「已安装的应用」中卸载中英离线包。装好墨翎后再重新安装离线包。保留原目录升级无需卸载。
zhcn.UpgradeFolder=请通过安装向导确认更换目录，或先卸载旧版墨翎。尚未移动任何文件。
zhcn.ConfirmMove=更换安装位置吗？%n%n原目录　%1%n新目录　%2%n%n将先卸载旧版主程序，再安装到新目录。已保存的偏好设置会保留。如果安装中断，请重新运行安装包。
zhcn.RemoveFailed=无法安全卸载旧版，请在 Windows「已安装的应用」中检查墨翎后重试。
zhcn.Running=检测到墨翎或旧版小乌鸦正在运行。请退出翻译并关闭代码解读窗口后再升级。%n%n安装程序不会自动关闭你的窗口。
#endif

#ifdef UseTraditional
zhtw.Translate=墨翎翻譯
zhtw.ReadCode=墨翎程式碼解讀
zhtw.Launch=啟動墨翎
zhtw.FolderHint=選擇墨翎的安裝位置。保留目前的資料夾即可直接升級，按「瀏覽」可以變更位置。
zhtw.EmptyFolder=請選擇空白、可寫入的本機資料夾。不能選擇磁碟根目錄或舊安裝目錄下的子資料夾。
zhtw.PackFirst=變更位置前，請先在 Windows「已安裝的應用程式」中解除安裝中英離線套件。安裝墨翎後再重新安裝套件。保留原位置升級則不需要。
zhtw.UpgradeFolder=請使用安裝精靈確認變更位置，或先解除安裝墨翎。尚未移動任何檔案。
zhtw.ConfirmMove=變更安裝位置嗎？%n%n原資料夾　%1%n新資料夾　%2%n%n將先解除安裝舊版主程式，再安裝到新位置。保留已儲存的偏好設定。若安裝中斷，請重新執行安裝程式。
zhtw.RemoveFailed=無法安全解除安裝舊版。請先在 Windows「已安裝的應用程式」中檢查墨翎。
zhtw.Running=墨翎或舊版 Crow Overlay 正在執行。升級前請結束翻譯並關閉程式碼解讀視窗。%n%n安裝程式不會自動關閉視窗。
#endif
ja.Translate=Inkwing 翻訳
ja.ReadCode=Inkwing コード解説
ja.Launch=Inkwing を起動
ja.FolderHint=インストール先を選択します。現在の場所で更新するか、「参照」で別の場所を選べます。
ja.EmptyFolder=空の書き込み可能なローカルフォルダーを選択してください。ドライブのルートや既存のインストール先の下は選べません。
ja.PackFirst=移動する前に Windows の設定で英中オフラインパックを削除し、本体の移動後に再インストールしてください。同じ場所での更新なら削除は不要です。
ja.UpgradeFolder=場所を変更するには対話形式でセットアップを実行するか、先に Inkwing をアンインストールしてください。
ja.ConfirmMove=インストール先を変更しますか？%n%n変更前　%1%n変更後　%2%n%n旧版を削除した後、新しい場所にインストールします。設定は保持されます。中断した場合はセットアップを再実行してください。
ja.RemoveFailed=旧版を安全に削除できませんでした。Windows の設定でインストール済みのアプリを確認してください。
ja.Running=Inkwing または Crow Overlay が実行中です。更新する前に翻訳を終了し、コード解説のウィンドウを閉じてください。%n%nセットアップがウィンドウを自動で閉じることはありません。
ko.Translate=Inkwing 번역
ko.ReadCode=Inkwing 코드 해설
ko.Launch=Inkwing 시작
ko.FolderHint=설치 위치를 선택하세요. 기존 위치에서 업데이트하거나 찾아보기를 눌러 변경할 수 있습니다.
ko.EmptyFolder=비어 있고 쓰기 가능한 로컬 폴더를 선택하세요. 드라이브 루트나 기존 설치 폴더의 하위 폴더는 사용할 수 없습니다.
ko.PackFirst=위치를 변경하려면 Windows 설정에서 영중 오프라인 팩을 먼저 제거하고 Inkwing 설치 후 다시 설치하세요. 기존 위치에서 업데이트할 때는 제거할 필요가 없습니다.
ko.UpgradeFolder=설치 마법사에서 위치 변경을 확인하거나 기존 Inkwing을 먼저 제거하세요. 파일을 이동하지 않았습니다.
ko.ConfirmMove=설치 위치를 변경할까요?%n%n기존 폴더　%1%n새 폴더　%2%n%n이전 버전을 제거한 후 새 위치에 설치합니다. 설정은 유지됩니다. 중단되면 설치 프로그램을 다시 실행하세요.
ko.RemoveFailed=이전 버전을 안전하게 제거할 수 없습니다. Windows 설정의 설치된 앱에서 확인 후 다시 시도하세요.
ko.Running=Inkwing 또는 Crow Overlay가 실행 중입니다. 업데이트하기 전에 번역을 종료하고 코드 해설 창을 닫아 주세요.%n%n설치 프로그램은 창을 자동으로 닫지 않습니다.

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Only the known shortcuts from the previous Chinese and English builds.
Type: files; Name: "{userprograms}\小乌鸦 Crow Overlay\小乌鸦翻译.lnk"
Type: files; Name: "{userprograms}\小乌鸦 Crow Overlay\小乌鸦代码解读.lnk"
Type: files; Name: "{userprograms}\小乌鸦 Crow Overlay\Crow Overlay - Translate.lnk"
Type: files; Name: "{userprograms}\小乌鸦 Crow Overlay\Crow Overlay - Explain code.lnk"
Type: dirifempty; Name: "{userprograms}\小乌鸦 Crow Overlay"

[Icons]
Name: "{group}\{cm:Translate}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\{cm:ReadCode}"; Filename: "{app}\{#AppExe}"; Parameters: "--code"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent

[Code]
function OpenEvent(Access: Cardinal; Inherit: Boolean; Name: String): THandle;
  external 'OpenEventW@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
function CreateProbe(Folder, Prefix: String; Unique: Cardinal; Buffer: String): Cardinal;
  external 'GetTempFileNameW@kernel32.dll stdcall';

const
  AppRecord = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{FB5324CE-9B64-4B27-AE5C-25BD4FAF4968}_is1';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

var
  RestoreStartup: Boolean;

function PreviousFolder: String;
begin
  if not RegQueryStringValue(HKCU, AppRecord, 'InstallLocation', Result) then
    Result := '';
  if Result <> '' then Result := RemoveBackslashUnlessRoot(ExpandFileName(Result));
end;

function StartupCommand(Folder: String): String;
begin
  Result := '"' + AddBackslash(Folder) + '{#AppExe}" --startup';
end;

function EventExists(Name: String): Boolean;
var
  Event: THandle;
begin
  Event := OpenEvent($00100000, False, Name);
  Result := Event <> 0;
  if Result then CloseHandle(Event);
end;

function AppRunning: Boolean;
begin
  Result := EventExists('Local\CrowOverlayAppShow') or EventExists('Local\CrowCodeReaderShow');
end;

function EmptyFolder(Folder: String): Boolean;
var
  Entry: TFindRec;
begin
  Result := not FileExists(Folder);
  if FindFirst(AddBackslash(Folder) + '*', Entry) then
  try
    repeat
      if (Entry.Name <> '.') and (Entry.Name <> '..') then
      begin
        Result := False;
        Exit;
      end;
    until not FindNext(Entry);
  finally
    FindClose(Entry);
  end;
end;

function FolderProblem(Previous, Target: String): String;
begin
  Result := '';
  if (Previous <> '') and (CompareText(Previous, Target) = 0) then Exit;
  if (Previous <> '') and WizardSilent then
    Result := CustomMessage('UpgradeFolder')
  else if (Length(Target) < 4) or (Copy(Target, 2, 2) <> ':\') or
    ((Previous <> '') and (Pos(Uppercase(AddBackslash(Previous)), Uppercase(AddBackslash(Target))) = 1)) or
    not EmptyFolder(Target) then
    Result := CustomMessage('EmptyFolder')
  else if (Previous <> '') and FileExists(AddBackslash(Previous) + 'offline\CrowOffline.exe') then
    Result := CustomMessage('PackFirst');
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Problem: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    Problem := FolderProblem(PreviousFolder, RemoveBackslashUnlessRoot(ExpandFileName(WizardDirValue)));
    Result := Problem = '';
    if not Result then SuppressibleMsgBox(Problem, mbError, MB_OK, IDOK);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Previous, Target, Uninstaller, Command, Probe: String;
  ExitCode: Integer;
begin
  Previous := PreviousFolder;
  Target := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  Result := FolderProblem(Previous, Target);
  if (Result <> '') or (Previous = '') or (CompareText(Previous, Target) = 0) then Exit;

  { The only relocation path is a user-confirmed interactive install. Do not
    run a command read from the registry or delete a directory recursively. }
  Result := CustomMessage('Running');
  if AppRunning then Exit;
  Result := CustomMessage('UpgradeFolder');
  Uninstaller := AddBackslash(Previous) + 'unins000.exe';
  if (Copy(Previous, 2, 2) <> ':\') or not FileExists(Uninstaller) or
    not FileExists(ChangeFileExt(Uninstaller, '.dat')) or
    not FileExists(AddBackslash(Previous) + '{#AppExe}') or
    not RegQueryStringValue(HKCU, AppRecord, 'UninstallString', Command) or
    (CompareText(RemoveQuotes(Command), Uninstaller) <> 0) then Exit;
  if SuppressibleMsgBox(FmtMessage(CustomMessage('ConfirmMove'), [Previous, Target]),
    mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES then Exit;

  { Check destination access before the original uninstaller can run. }
  Result := CustomMessage('EmptyFolder');
  if not ForceDirectories(Target) then Exit;
  SetLength(Probe, 261);
  if CreateProbe(Target, 'ink', 0, Probe) = 0 then Exit;
  if not DeleteFile(Copy(Probe, 1, Pos(#0, Probe) - 1)) then Exit;
  RestoreStartup := RegQueryStringValue(HKCU, RunKey, 'Inkwing', Command) and
    (Command = StartupCommand(Previous));
  if RestoreStartup and (Length(StartupCommand(Target)) > 260) then Exit;

  Result := CustomMessage('RemoveFailed');
  if not ExecAsOriginalUser(Uninstaller, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART',
    Previous, SW_HIDE, ewWaitUntilTerminated, ExitCode) then Exit;
  if (ExitCode <> 0) or (PreviousFolder <> '') then Exit;
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and RestoreStartup and
    not RegValueExists(HKCU, RunKey, 'Inkwing') then
    RegWriteStringValue(HKCU, RunKey, 'Inkwing', StartupCommand(ExpandConstant('{app}')));
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectDir then
    WizardForm.SelectDirLabel.Caption := CustomMessage('FolderHint');
  if (CurPageID = wpReady) and not WizardSilent and AppRunning then
    MsgBox(CustomMessage('Running'), mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Command: String;
begin
  if CurUninstallStep = usUninstall then
    if RegQueryStringValue(HKCU, RunKey, 'Inkwing', Command) then
      if Command = StartupCommand(ExpandConstant('{app}')) then
        RegDeleteValue(HKCU, RunKey, 'Inkwing');
end;
