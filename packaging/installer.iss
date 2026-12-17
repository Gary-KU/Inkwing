; Unicode Inno Setup 6. Supply /DDistDir=... /DOutputDir=... [/DChineseFile=...].
#define AppTitle "Inkwing · 墨翎"
#define AppVersion "1.3.3"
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
DefaultDirName={localappdata}\Programs\Crow Overlay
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
DisableDirPage=yes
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
english.Running=Inkwing or Crow Overlay is running. Exit translation and close the code reader before upgrading.%n%nSetup will not close your windows.
#ifdef UseChinese
zhcn.Translate=墨翎翻译
zhcn.ReadCode=墨翎代码解读
zhcn.Launch=启动墨翎翻译
zhcn.Running=检测到墨翎或旧版小乌鸦正在运行。请退出翻译并关闭代码解读窗口后再升级。%n%n安装程序不会自动关闭你的窗口。
#endif

#ifdef UseTraditional
zhtw.Translate=墨翎翻譯
zhtw.ReadCode=墨翎程式碼解讀
zhtw.Launch=啟動墨翎
zhtw.Running=墨翎或舊版 Crow Overlay 正在執行。升級前請結束翻譯並關閉程式碼解讀視窗。%n%n安裝程式不會自動關閉視窗。
#endif
ja.Translate=Inkwing 翻訳
ja.ReadCode=Inkwing コード解説
ja.Launch=Inkwing を起動
ja.Running=Inkwing または Crow Overlay が実行中です。更新する前に翻訳を終了し、コード解説のウィンドウを閉じてください。%n%nセットアップがウィンドウを自動で閉じることはありません。
ko.Translate=Inkwing 번역
ko.ReadCode=Inkwing 코드 해설
ko.Launch=Inkwing 시작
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

procedure CurPageChanged(CurPageID: Integer);
var
  Event: THandle;
begin
  if (CurPageID = wpReady) and not WizardSilent then
  begin
    { Open only. Signalling this event would move the existing toolbar. }
    Event := OpenEvent($00100000, False, 'Local\CrowOverlayAppShow');
    if Event <> 0 then
    begin
      CloseHandle(Event);
      MsgBox(CustomMessage('Running'), mbInformation, MB_OK);
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Command: String;
  RunKey: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    RunKey := 'Software\Microsoft\Windows\CurrentVersion\Run';
    if RegQueryStringValue(HKCU, RunKey, 'Inkwing', Command) then
      if Command = ExpandConstant('"{app}\{#AppExe}" --startup') then
        RegDeleteValue(HKCU, RunKey, 'Inkwing');
  end;
end;
