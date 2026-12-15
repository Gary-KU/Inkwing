; Unicode Inno Setup 6. Supply /DDistDir=... /DOutputDir=... [/DChineseFile=...].
#define AppTitle "小乌鸦 Crow Overlay"
#define AppVersion "1.1.6"
#define AppExe "CrowOverlay.exe"

#ifdef ChineseFile
  #if FileExists(ChineseFile)
    #define UseChinese
  #endif
#endif

[Setup]
AppId={{FB5324CE-9B64-4B27-AE5C-25BD4FAF4968}
AppName={#AppTitle}
AppVersion={#AppVersion}
AppPublisher=Gary-KU
AppPublisherURL=https://github.com/Gary-KU/crow-overlay
VersionInfoVersion={#AppVersion}.0
VersionInfoDescription={#AppTitle}
DefaultDirName={localappdata}\Programs\Crow Overlay
DefaultGroupName={#AppTitle}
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
OutputBaseFilename=Crow-Overlay-Setup-{#AppVersion}-x64

[Languages]
#ifdef UseChinese
Name: "zhcn"; MessagesFile: "{#ChineseFile}"
#else
Name: "english"; MessagesFile: "compiler:Default.isl"
#endif

[CustomMessages]
#ifdef UseChinese
Translate=小乌鸦翻译
ReadCode=小乌鸦代码解读
Launch=启动小乌鸦翻译
Running=小乌鸦翻译已在运行。请先从浮条的「···」菜单退出旧版，释放 Alt + X 和 Alt + Shift + X。%n%n安装程序不会关闭正在运行的应用。
#else
Translate=Crow Overlay - Translate
ReadCode=Crow Overlay - Explain code
Launch=Start Crow Overlay translation
Running=Crow Overlay is already running. Please exit the previous version from its toolbar menu to release Alt + X and Alt + Shift + X.%n%nSetup will not close running applications.
#endif

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{cm:Translate}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\{cm:ReadCode}"; Filename: "{app}\{#AppExe}"; Parameters: "--code"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent unchecked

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
