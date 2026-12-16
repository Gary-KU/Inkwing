; Run stage_offline.py first, then pass /DOfflineDir=... /DOutputDir=... to ISCC.
#define PackVersion "1.2.0"
#define PackName "小乌鸦 Crow Overlay · 中英离线翻译包"
#ifndef ChineseFile
  #define ChineseFile "compiler:Languages\ChineseSimplified.isl"
#endif

[Setup]
AppId={{05B7F584-4BB6-4DDA-A3AB-B0E017A0623C}
AppName={#PackName}
AppVersion={#PackVersion}
AppPublisher=Gary-KU
AppPublisherURL=https://github.com/Gary-KU/crow-overlay
VersionInfoVersion={#PackVersion}.0
VersionInfoDescription={#PackName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={code:OfflinePath}
UsePreviousAppDir=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableReadyPage=no
DisableStartupPrompt=yes
DirExistsWarning=no
UninstallFilesDir={app}\uninstall
UninstallDisplayIcon={app}\CrowOffline.exe
CloseApplications=no
RestartApplications=no
WizardStyle=modern
WizardImageFile=wizard.bmp
WizardSmallImageFile=mark.bmp
SetupIconFile=crow.ico
Compression=lzma2/fast
SolidCompression=yes
OutputDir={#OutputDir}
OutputBaseFilename=Crow-Overlay-Offline-{#PackVersion}-x64

[Languages]
Name: "zhcn"; MessagesFile: "{#ChineseFile}"

[Messages]
WelcomeLabel2=此组件为小乌鸦添加中文与英文双向离线翻译。%n%n请先安装小乌鸦主程序，退出正在运行的小乌鸦后再继续。安装完成后，打开翻译设置，选择「仅本机翻译」。%n%n可在 Windows 的「已安装的应用」中单独卸载此组件。

[Files]
; Only staged payload files are registered for removal. Never recursively delete a directory.
Source: "{#OfflineDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Code]
function OfflinePath(Param: String): String;
var
  Base: String;
begin
  if not RegQueryStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{FB5324CE-9B64-4B27-AE5C-25BD4FAF4968}_is1',
    'InstallLocation', Base) or (Base = '') then
    Base := ExpandConstant('{localappdata}\Programs\Crow Overlay');
  Result := AddBackslash(Base) + 'offline';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Target: String;
begin
  Target := OfflinePath('');
  if (CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{app}')), Target) <> 0)
     or not FileExists(AddBackslash(ExtractFileDir(Target)) + 'CrowOverlay.exe') then
    Result := '请先为当前用户安装小乌鸦 Crow Overlay 主程序，再运行离线翻译包。'
  else
    Result := '';
end;
