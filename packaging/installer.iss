; Compile offline.iss /DRelocatePack first, then pass /DRestoreExe=... (docs/build.md).
#define AppTitle "Inkwing · 墨翎"
#define AppVersion "1.3.13"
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
english.PackMove=Setup will also verify, remove and reinstall your English–Chinese offline pack locally. No download is required.
english.PackInvalid=Setup could not verify the registered offline pack or stage its files. Check free space or repair the pack, then retry. You can still update in place.
english.PackRestoring=Restoring and verifying your offline pack…
english.PackFailed=Inkwing was installed, but the offline pack could not be moved. Retry now or reinstall the official pack separately.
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
zhcn.PackMove=安装程序会一并校验、卸载并在新位置装回中英离线包，无需重新下载。
zhcn.PackInvalid=无法验证或暂存已安装的中英离线包。请检查可用空间或修复离线包后重试。仍可在原目录升级。
zhcn.PackRestoring=正在装回并校验中英离线包…
zhcn.PackFailed=墨翎已安装，但中英离线包迁移未完成。请重试，或单独重装官方离线包。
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
zhtw.PackMove=安裝程式會一併驗證、移除並在新位置重新安裝中英離線套件，無需重新下載。
zhtw.PackInvalid=無法驗證或暫存已安裝的離線套件。請檢查可用空間或修復套件後重試。仍可在原位置升級。
zhtw.PackRestoring=正在重新安裝並驗證中英離線套件…
zhtw.PackFailed=墨翎已安裝，但離線套件尚未移轉。請重試或另行重新安裝官方離線套件。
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
ja.PackMove=英中オフラインパックも検証し、削除後に新しい場所に再インストールします。ダウンロードは不要です。
ja.PackInvalid=オフラインパックを確認または一時保存できません。空き容量を確認するかパックを修復してください。元の場所では更新できます。
ja.PackRestoring=オフラインパックを復元し、検証しています…
ja.PackFailed=Inkwing をインストールしましたが、オフラインパックの移動に失敗しました。再試行するか公式パックを再インストールしてください。
ja.UpgradeFolder=場所を変更するには対話形式でセットアップを実行するか、先に Inkwing をアンインストールしてください。
ja.ConfirmMove=インストール先を変更しますか？%n%n変更前　%1%n変更後　%2%n%n旧版を削除した後、新しい場所にインストールします。設定は保持されます。中断した場合はセットアップを再実行してください。
ja.RemoveFailed=旧版を安全に削除できませんでした。Windows の設定でインストール済みのアプリを確認してください。
ja.Running=Inkwing または Crow Overlay が実行中です。更新する前に翻訳を終了し、コード解説のウィンドウを閉じてください。%n%nセットアップがウィンドウを自動で閉じることはありません。
ko.Translate=Inkwing 번역
ko.ReadCode=Inkwing 코드 해설
ko.Launch=Inkwing 시작
ko.FolderHint=설치 위치를 선택하세요. 기존 위치에서 업데이트하거나 찾아보기를 눌러 변경할 수 있습니다.
ko.EmptyFolder=비어 있고 쓰기 가능한 로컬 폴더를 선택하세요. 드라이브 루트나 기존 설치 폴더의 하위 폴더는 사용할 수 없습니다.
ko.PackMove=영중 오프라인 팩도 확인 후 제거하고 새 위치에 다시 설치합니다. 다시 다운로드할 필요가 없습니다.
ko.PackInvalid=오프라인 팩을 확인하거나 임시 저장할 수 없습니다. 디스크 공간을 확인하거나 팩을 복구하세요. 기존 위치에서는 업데이트할 수 있습니다.
ko.PackRestoring=오프라인 팩을 복원하고 확인하는 중…
ko.PackFailed=Inkwing 설치는 완료되었지만 오프라인 팩을 옮기지 못했습니다. 다시 시도하거나 공식 팩을 별도로 다시 설치하세요.
ko.UpgradeFolder=설치 마법사에서 위치 변경을 확인하거나 기존 Inkwing을 먼저 제거하세요. 파일을 이동하지 않았습니다.
ko.ConfirmMove=설치 위치를 변경할까요?%n%n기존 폴더　%1%n새 폴더　%2%n%n이전 버전을 제거한 후 새 위치에 설치합니다. 설정은 유지됩니다. 중단되면 설치 프로그램을 다시 실행하세요.
ko.RemoveFailed=이전 버전을 안전하게 제거할 수 없습니다. Windows 설정의 설치된 앱에서 확인 후 다시 시도하세요.
ko.Running=Inkwing 또는 Crow Overlay가 실행 중입니다. 업데이트하기 전에 번역을 종료하고 코드 해설 창을 닫아 주세요.%n%n설치 프로그램은 창을 자동으로 닫지 않습니다.

[Files]
Source: "{#RestoreExe}"; DestDir: "{tmp}"; DestName: "Inkwing-Restore-Pack.exe"; Flags: dontcopy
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
#include "pack_payload.iss"

function OpenEvent(Access: Cardinal; Inherit: Boolean; Name: String): THandle;
  external 'OpenEventW@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
function CreateProbe(Folder, Prefix: String; Unique: Cardinal; Buffer: String): Cardinal;
  external 'GetTempFileNameW@kernel32.dll stdcall';

const
  AppRecord = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{FB5324CE-9B64-4B27-AE5C-25BD4FAF4968}_is1';
  PackRecord = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{05B7F584-4BB6-4DDA-A3AB-B0E017A0623C}_is1';
  RestoreExeName = 'Inkwing-Restore-Pack.exe';
  SilentArgs = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

var
  RestoreStartup, PackFailed: Boolean;
  OldPack: String;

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

function IsInstaller(Entry: TFindRec): Boolean;
begin
  Result := ((Entry.Attributes and (FILE_ATTRIBUTE_DIRECTORY or $400)) = 0) and
    (Pos('inkwing-setup-', Lowercase(Entry.Name)) = 1) and
    (CompareText(Copy(Entry.Name, Length(Entry.Name) - 7, 8), '-x64.exe') = 0);
end;

function EmptyFolder(Folder: String): Boolean;
var
  Entry: TFindRec;
begin
  Result := not FileExists(Folder);
  if FindFirst(AddBackslash(Folder) + '*', Entry) then
  try
    repeat
      if (Entry.Name <> '.') and (Entry.Name <> '..') and not IsInstaller(Entry) then
      begin
        Result := False;
        Exit;
      end;
    until not FindNext(Entry);
  finally
    FindClose(Entry);
  end;
end;

function ExplicitMove(Previous, Target: String): Boolean;
begin
  { A stale deployment command must never redirect an unrelated installation. }
  Result := WizardSilent and (Previous <> '') and
    (CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{param:MOVEFROM|}')), Previous) = 0) and
    (CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{param:DIR|}')), Target) = 0);
end;

function PackUninstaller(Folder: String): String;
begin
  Result := AddBackslash(Folder) + 'uninstall\unins000.exe';
end;

function RegisteredPack(Folder: String): Boolean;
var
  Location, Command, Version: String;
begin
  Result := RegQueryStringValue(HKCU, PackRecord, 'InstallLocation', Location) and
    (CompareText(RemoveBackslashUnlessRoot(Location), Folder) = 0) and
    RegQueryStringValue(HKCU, PackRecord, 'DisplayVersion', Version) and (Version = '1.3.0') and
    RegQueryStringValue(HKCU, PackRecord, 'UninstallString', Command) and
    (CompareText(RemoveQuotes(Command), PackUninstaller(Folder)) = 0) and
    FileExists(PackUninstaller(Folder)) and FileExists(ChangeFileExt(PackUninstaller(Folder), '.dat')) and
    FileExists(AddBackslash(Folder) + 'CrowOffline.exe');
end;

function HasPack(Previous: String): Boolean;
begin
  Result := RegKeyExists(HKCU, PackRecord) or
    FileExists(AddBackslash(Previous) + 'offline\CrowOffline.exe') or
    DirExists(AddBackslash(Previous) + 'offline\models');
end;

function FolderProblem(Previous, Target: String): String;
begin
  Result := '';
  if WizardSilent and (ExpandConstant('{param:MOVEFROM|}') <> '') and
    not ExplicitMove(Previous, Target) then
  begin
    Result := CustomMessage('UpgradeFolder');
    Exit;
  end;
  if (Previous <> '') and (CompareText(Previous, Target) = 0) then Exit;
  if (Previous <> '') and WizardSilent and not ExplicitMove(Previous, Target) then
    Result := CustomMessage('UpgradeFolder')
  else if (Length(Target) < 4) or (Copy(Target, 2, 2) <> ':\') or
    ((Previous <> '') and (Pos(Uppercase(AddBackslash(Previous)), Uppercase(AddBackslash(Target))) = 1)) or
    not EmptyFolder(Target) then
    Result := CustomMessage('EmptyFolder')
  else if (Previous <> '') and HasPack(Previous) and
    not RegisteredPack(AddBackslash(Previous) + 'offline') then
    Result := CustomMessage('PackInvalid');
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
  Previous, Target, Uninstaller, Command, Probe, Question, Pack: String;
  ExitCode: Integer;
  FreeBytes, TotalBytes: Int64;
begin
  OldPack := '';
  RestoreStartup := False;
  Previous := PreviousFolder;
  Target := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  Result := FolderProblem(Previous, Target);
  if (Result <> '') or (Previous = '') or (CompareText(Previous, Target) = 0) then Exit;

  { Confirm both paths. Never run a command taken from the registry. }
  Result := CustomMessage('Running');
  if AppRunning then Exit;
  Result := CustomMessage('UpgradeFolder');
  Uninstaller := AddBackslash(Previous) + 'unins000.exe';
  if (Copy(Previous, 2, 2) <> ':\') or not FileExists(Uninstaller) or
    not FileExists(ChangeFileExt(Uninstaller, '.dat')) or
    not FileExists(AddBackslash(Previous) + '{#AppExe}') or
    not RegQueryStringValue(HKCU, AppRecord, 'UninstallString', Command) or
    (CompareText(RemoveQuotes(Command), Uninstaller) <> 0) then Exit;
  Question := FmtMessage(CustomMessage('ConfirmMove'), [Previous, Target]);
  Pack := '';
  if HasPack(Previous) then
  begin
    Pack := AddBackslash(Previous) + 'offline';
    Question := Question + #13#10#13#10 + CustomMessage('PackMove');
  end;
  if not ExplicitMove(Previous, Target) then
    if SuppressibleMsgBox(Question, mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES then Exit;

  { Check destination access before the original uninstaller can run. }
  Result := CustomMessage('EmptyFolder');
  if not ForceDirectories(Target) then Exit;
  SetLength(Probe, 261);
  if CreateProbe(Target, 'ink', 0, Probe) = 0 then Exit;
  if not DeleteFile(Copy(Probe, 1, Pos(#0, Probe) - 1)) then Exit;
  RestoreStartup := RegQueryStringValue(HKCU, RunKey, 'Inkwing', Command) and
    (Command = StartupCommand(Previous));
  if RestoreStartup and (Length(StartupCommand(Target)) > 260) then Exit;

  if Pack <> '' then
  begin
    { Longest published worker path is 78 characters below "offline\". }
    if Length(AddBackslash(Target) + 'offline\') + 78 >= 260 then Exit;
    Result := CustomMessage('PackInvalid');
    ExtractTemporaryFile(RestoreExeName);
    if not CheckedPayload(Pack, ExpandConstant('{tmp}\payload')) then Exit;
    { The app and pack must both fit after staging, including on same-drive moves. }
    if not GetSpaceOnDisk64(Target, FreeBytes, TotalBytes) or
      (FreeBytes < 600000000) then Exit;
    if not RegisteredPack(Pack) then Exit;
  end;
  Result := CustomMessage('Running');
  if AppRunning then Exit;
  Result := CustomMessage('RemoveFailed');
  if not ExecAsOriginalUser(Uninstaller, SilentArgs, ExpandConstant('{tmp}'),
    SW_HIDE, ewWaitUntilTerminated, ExitCode) then Exit;
  if (ExitCode <> 0) or (PreviousFolder <> '') then Exit;
  OldPack := Pack;
  Result := '';
end;

function RestorePack: Boolean;
var
  Target, Temp: String;
  ExitCode: Integer;
begin
  Result := False;
  Target := ExpandConstant('{app}\offline');
  Temp := ExpandConstant('{tmp}');
  if CompareText(PreviousFolder, ExpandConstant('{app}')) <> 0 then Exit;
  { Leave the old pack installed until the new main program is registered. }
  if RegisteredPack(OldPack) then
  begin
    if not ExecAsOriginalUser(PackUninstaller(OldPack), SilentArgs, Temp,
      SW_HIDE, ewWaitUntilTerminated, ExitCode) then Exit;
    if (ExitCode <> 0) or RegKeyExists(HKCU, PackRecord) then Exit;
  end;
  if RegKeyExists(HKCU, PackRecord) and not RegisteredPack(Target) then Exit;
  if not ExecAsOriginalUser(AddBackslash(Temp) + RestoreExeName, SilentArgs, Temp,
    SW_HIDE, ewWaitUntilTerminated, ExitCode) then Exit;
  Result := (ExitCode = 0) and RegisteredPack(Target) and CheckedPayload(Target, Target);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and RestoreStartup and
    not RegValueExists(HKCU, RunKey, 'Inkwing') then
    RegWriteStringValue(HKCU, RunKey, 'Inkwing', StartupCommand(ExpandConstant('{app}')));
  if (CurStep = ssPostInstall) and (OldPack <> '') then
  begin
    WizardForm.StatusLabel.Caption := CustomMessage('PackRestoring');
    WizardForm.FilenameLabel.Caption := ExpandConstant('{app}\offline');
    WizardForm.Update;
    repeat
      PackFailed := not RestorePack;
      if not PackFailed then Break;
      Log(CustomMessage('PackFailed'));
    until SuppressibleMsgBox(CustomMessage('PackFailed'), mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY;
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if PackFailed then Result := 10;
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
